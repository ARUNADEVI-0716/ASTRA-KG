"""Convert retrieved graph records into bounded, citation-bearing answer statements."""

from dataclasses import asdict, dataclass, is_dataclass
from urllib.parse import urlsplit
import re

from knowledge_graph.query_models import GraphPath
from knowledge_graph.query_policy import TRUSTED_PARTITION

from .rag_routing import relevance


@dataclass(frozen=True)
class Statement:
    statement_id: str
    text: str
    classification: str
    citation_ids: tuple
    paths: tuple = ()


def brief(value, limit=320):
    value = re.sub(r"[\[\]]", lambda match: "(" if match[0] == "[" else ")", str(value))
    return " ".join(value.split())[:limit]


def citation_from(row):
    row = asdict(row) if is_dataclass(row) else row
    url = row.get("url")
    try:
        parts = urlsplit(url) if isinstance(url, str) else None
        if not parts or parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            url = None
    except ValueError:
        url = None
    identity = {key: row.get(key) for key in ("document_id", "observation_id", "source_record_id", "evidence_span_id")}
    if not url and not any(identity.values()):
        return None
    return {**identity, "url": url, **{key: row.get(key) for key in (
        "title", "page_number", "section_heading", "source_field", "start_offset", "end_offset",
        "offset_basis", "verification_status", "evidence_status", "unavailable_fields")}}


class Grounding:
    def __init__(self, queries):
        self.queries = queries
        self.statements = []
        self.citations = {}
        self.proof = {}
        self.gaps = []
        self.truncated = False

    def read(self, kind, identifier):
        key = (kind, identifier)
        if key not in self.proof:
            result = self.queries.evidence(identifier, kind=kind)
            self.proof[key] = result.data.get("citations", []) if result.status == "ok" else []
            self.truncated |= result.metadata.truncated
        return self.proof[key]

    def add(self, text, classification, sources, paths=()):
        identifiers = []
        for source in sources:
            citation = citation_from(source)
            if citation is not None:
                for key, prior in self.citations.items():
                    if prior == citation:
                        break
                else:
                    key = f"C{len(self.citations) + 1}"
                    self.citations[key] = citation
                if key not in identifiers:
                    identifiers.append(key)
                if len(identifiers) == 8:
                    break
        if identifiers:
            self.statements.append(Statement(f"S{len(self.statements) + 1}", brief(text, 700),
                                             classification, tuple(identifiers), tuple(paths)))
        else:
            self.gaps.append("A retrieved record had no resolvable citation.")

    def profile(self, profile, field):
        node = profile["entity"]
        if field in {"launch_vehicle", "agency"}:
            relation = "LAUNCHED_BY" if field == "launch_vehicle" else "PARTICIPATED_IN"
            for row in profile["related"]:
                edge, other = row["relationship"], row["entity"]
                if (edge.partition != TRUSTED_PARTITION or edge.relationship_type != relation
                        or other.entity_type != ("LaunchVehicle" if field == "launch_vehicle" else "Agency")):
                    continue
                expected = (node.node_id, other.node_id) if field == "launch_vehicle" else (other.node_id, node.node_id)
                if (edge.source_node_id, edge.target_node_id) != expected:
                    continue
                wording = "recorded launch vehicle" if field == "launch_vehicle" else "documented participating agency"
                self.add(f"{node.name}: {wording} {other.name}.", "source_attributed",
                         self.read("relationship", edge.edge_id), [GraphPath(expected, (edge.edge_id,), 1)])
            return
        fields = (field,) if field else ("launch_date", "mission_status", "mission_outcome", "classification")
        emitted = set()
        for key in fields:
            values = {}
            for row in profile["source_observations"]:
                for value in row["values"].get(key, []):
                    urls = list(dict.fromkeys(filter(None, [row.get("url"), *row.get("source_urls", [])])))
                    values.setdefault(value, []).extend({**row, "url": url} for url in urls or [None])
            for value, sources in sorted(values.items()):
                self.add(f"{node.name}: source-reported {key.replace('_',' ')} is {brief(value)}.",
                         "source_observation", sources)
                emitted.add(key)
        if field and field not in emitted:
            self.gaps.append(f"No cited {field.replace('_',' ')} was found for {node.name}.")

    def paths(self, result):
        for path in result["paths"][:4]:
            nodes = {node.node_id: node for node in result["nodes"]}
            edges = {edge.edge_id: edge for edge in result["edges"]}
            if not path.edge_ids or len(path.node_ids) != len(path.edge_ids) + 1:
                continue
            rows = [edges[key] for key in path.edge_ids]
            if (any(edge.partition != TRUSTED_PARTITION for edge in rows)
                    or any(nodes[key].entity_type == "EngineeringClaim" for key in path.node_ids)):
                continue
            support = [self.read("relationship", edge.edge_id) for edge in rows]
            if not all(any(citation_from(citation) for citation in group) for group in support):
                self.gaps.append("A graph path had at least one edge without a resolvable citation.")
                continue
            text = "; ".join(f"{nodes[edge.source_node_id].name} — {edge.relationship_type} → "
                             f"{nodes[edge.target_node_id].name}" for edge in rows)
            # Reserve one citation per traversed edge before adding secondary sources.
            sources = [[citation for citation in group if citation_from(citation)] for group in support]
            self.add(text + ".", "trusted_graph_path", [group[0] for group in sources], [path])

    def failure(self, case, field_cause=False):
        links = [edge for edge in case.support_edges if edge.partition == TRUSTED_PARTITION]
        if field_cause:
            for cause in case.causes:
                for edge in links:
                    if (edge.relationship_type == "CAUSED_BY"
                            and (edge.source_node_id, edge.target_node_id) == (case.failure.node_id, cause.node_id)):
                        self.add(f"{case.mission.name}: the documented cause for {case.failure.name} is "
                                 f"{cause.description or cause.name}.", "source_attributed",
                                 self.read("relationship", edge.edge_id),
                                 [GraphPath((case.failure.node_id, cause.node_id), (edge.edge_id,), 1)])
            return
        self.add(f"{case.mission.name}: documented failure {case.failure.name}"
                 + (f" — {case.failure.description}" if case.failure.description else "") + ".",
                 "source_attributed", (row["citation"] for row in case.citations
                                       if row["support_id"] in {case.failure.node_id, case.relationship.edge_id}),
                 [GraphPath((case.mission.node_id, case.failure.node_id), (case.relationship.edge_id,), 1)])

    def intelligence(self, intent, data):
        self.gaps.extend(data.get("gaps", []))
        for item in data["items"][:12]:
            sources = item.get("citations", [])
            paths = []
            if intent == "advisor":
                event = item["documented_case"]
                reasons = [reason["reason"].replace("_"," ") for reason in item["reasons"]]
                reason_citations = [citation for reason in item["reasons"] for proof in reason.get("evidence", [])
                                    for citation in proof.get("citations", [])]
                observations = [row for reason in item["reasons"] for row in reason.get("source_observations", [])]
                sources = [*reason_citations, *observations, *(row["citation"] for row in sources)]
                lessons = ", ".join(lesson["lesson"].name for lesson in item["derived_lessons"])
                text = (f"Historical case: {event.mission.name} — {event.failure.name}. Relevance "
                        f"{item['relevance_score']} points ({', '.join(reasons)}), without a probability estimate.")
                if lessons:
                    text += " Review-required lessons: " + lessons + "."
                    sources = [*sources, *(citation for lesson in item["derived_lessons"]
                                           for citation in self.read("node", lesson["lesson"].node_id))]
            elif intent == "checklist":
                text = f"Draft check: {item['action']}. Acceptance criteria require mission-specific review."
            elif intent == "temporal":
                values = " versus ".join(brief(row["value"]) for row in item["observations"])
                text = (f"{item['field'].replace('_',' ')}: {values}. Assessment: "
                        f"{item['classification'].replace('_',' ')}.")
            elif intent == "technology":
                # Each use needs its own citation. Do not use a citation for one mission to support another.
                for use in item["observed_uses"]:
                    dates = use["compatible_launch_interval"]
                    time = f" (source launch interval {dates[0]} to {dates[1]})" if dates else ""
                    edge = use["relationship"]
                    launch_evidence = [row for row in use["actual_launch_observations"] if row.get("url")]
                    link_sources = use["evidence"].get("citations", [])
                    if not any(citation_from(citation) for citation in link_sources):
                        self.gaps.append("A technology relationship lacked a resolvable citation.")
                        continue
                    self.add(f"{use['mission'].name}: {edge.relationship_type} {use['technology'].name}{time}.",
                             item["classification"], [*link_sources[:4], *launch_evidence],
                             [GraphPath((edge.source_node_id, edge.target_node_id), (edge.edge_id,), 1)])
                continue
            elif intent == "impact":
                trace = item["documented_trace"]
                case = trace["historical_case"]
                edges = trace["relationships"]
                paths = [GraphPath((case.mission.node_id, case.failure.node_id, trace["affected_subsystem"].node_id),
                                   tuple(edge.edge_id for edge in edges), 2)]
                text = f"Hypothetical only: {item['potential_impact']} Propagation is unestablished."
                sources = [row["citation"] for row in sources]
            else:
                text = (f"Evidence audit: {item['coverage']['classification'].replace('_',' ')}; "
                        f"record status {item['verification_status']}; "
                        f"{len(item['unresolved_findings'])} unresolved findings in the returned audit.")
            self.add(text, item["classification"], sources, paths)

    def rank(self, question, limit=10):
        rows = sorted(self.statements, key=lambda row: (-relevance(question, row.text),
                                                         int(row.statement_id[1:])))
        self.truncated |= len(rows) > limit
        return rows[:limit]
