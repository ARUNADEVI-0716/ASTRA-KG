"""Bounded provenance inspection over explicit graph links and source references."""

from collections import Counter
from dataclasses import dataclass
import json

from .query_models import GraphEdge, GraphNode
from .query_policy import TRUSTED_PARTITION, trusted_edge

NODES = """
MATCH (n:AstraKG)
WHERE n.node_id IN $ids
RETURN properties(n) AS node ORDER BY n.node_id
"""
EDGE = """
MATCH (:AstraKG)-[r]->(:AstraKG)
WHERE r.edge_id = $id
RETURN properties(r) AS edge LIMIT 2
"""
LINKS = f"""
MATCH (a:AstraKG {{node_id:$id}})-[r]-(b:AstraKG)
WHERE ({trusted_edge('r')} AND (
       (a = startNode(r) AND type(r) = 'HAS_OBSERVATION' AND b:SourceObservation)
    OR (a = endNode(r) AND type(r) = 'DOCUMENTS' AND b:SourceDocument)
    OR (a:SourceDocument AND a = startNode(r) AND type(r) = 'DOCUMENTS' AND b:EvidenceSpan)))
   OR (a = startNode(r) AND type(r) = 'DERIVED_FROM' AND r.partition = 'derived' AND b:SourceDocument)
   OR (a:EngineeringClaim AND a = startNode(r) AND type(r) = 'SUPPORTED_BY'
       AND r.partition = 'candidate' AND b:EvidenceSpan)
RETURN properties(r) AS edge, properties(b) AS node ORDER BY r.edge_id LIMIT $cap
"""
SOURCE_RECORDS = """
MATCH (o:AstraKG:SourceObservation)
WHERE any(id IN o.source_ids WHERE id IN $ids)
RETURN properties(o) AS node ORDER BY o.node_id LIMIT $cap
"""
OBSERVATION_DOCUMENTS = """
MATCH (d:AstraKG:SourceDocument)
WHERE d.provenance_reference IN $url_refs
RETURN properties(d) AS node ORDER BY d.node_id LIMIT $cap
"""
CONFLICTS = """
MATCH (f:AstraKG:ConflictFinding)
WHERE f.verification_status = 'unresolved'
AND (f.node_id = $id OR EXISTS {
    MATCH (o:AstraKG:SourceObservation)-[r:HAS_CONFLICT]->(f)
    WHERE r.partition = 'candidate' AND o.node_id IN $observations
})
RETURN properties(f) AS node ORDER BY f.node_id LIMIT $cap
"""


@dataclass(frozen=True)
class Citation:
    evidence_span_id: str | None
    original_evidence_id: str | None
    observation_id: str | None
    source_record_id: str | None
    document_id: str | None
    title: str | None
    url: str | None
    document_url: str | None
    page_number: int | None
    section_heading: str | None
    excerpt: str | None
    start_offset: int | None
    end_offset: int | None
    offset_basis: str | None
    source_field: str | None
    extraction_method: str | None
    verification_status: str | None
    evidence_status: str | None
    unavailable_fields: tuple


def _citation(*, status, span=None, document=None, observation=None, url=None):
    span, document, observation = span or {}, document or {}, observation or {}
    ref = _refs(span)[0] if _refs(span) else {}
    page, field = ref.get("page_number"), ref.get("source_field") or None
    title = document.get("name")
    document_url = next((r["url"] for r in _refs(document) if r.get("url")), None)
    values = dict(evidence_span_id=span.get("node_id"), original_evidence_id=ref.get("original_evidence_id"),
                  observation_id=observation.get("observation_id"), source_record_id=observation.get("source_record_id"),
                  document_id=document.get("node_id"), title=title if title != document.get("node_id") else None,
                  url=ref.get("source_document_url") or ref.get("source_url") or url or document_url,
                  document_url=document_url,
                  page_number=page, section_heading=ref.get("section_heading") or None,
                  excerpt=span.get("description"), start_offset=ref.get("start"), end_offset=ref.get("end"),
                  offset_basis="page_text" if page is not None else "source_field" if field else None,
                  source_field=field, extraction_method=ref.get("extraction_method"),
                  verification_status=status, evidence_status=span.get("verification_status"))
    return Citation(**values, unavailable_fields=tuple(key for key, value in values.items()
                                                      if value is None or value == ""))


def _refs(row):
    return json.loads(row.get("provenance_reference", "[]"))


def _properties(row):
    return json.loads(row.get("properties", "{}"))


def _observation(node):
    obs = _properties(node)["observation"]
    return {key: obs[key] for key in ("observation_id", "source_record_id", "url", "source_urls",
                                      "retrieved_at", "source_date_text", "values") if key in obs}


class EvidenceReader:
    """All expansion is bounded and scoped to evidence-bearing relations."""

    def __init__(self, tx, limit):
        self.tx = tx
        self.limit = limit
        self._nodes = {}
        self._coverage = {}

    def nodes(self, identifiers):
        ids = sorted(set(identifiers))
        unknown = [key for key in ids if key not in self._nodes]
        if unknown:
            self._nodes.update(dict.fromkeys(unknown))
            for row in self.tx.run(NODES, ids=unknown).data():
                self._nodes[row["node"]["node_id"]] = row["node"]
        return {key: self._nodes[key] for key in ids if self._nodes[key] is not None}

    def target(self, identifier, kind):
        if kind == "relationship":
            rows = self.tx.run(EDGE, id=identifier).data()
            return [row["edge"] for row in rows]
        ids = [identifier]
        if kind == "claim" and ":" not in identifier:
            ids += ["llis_claim:" + identifier, "ntrs_evidence:" + identifier]
        return [node for node in self.nodes(ids).values()
                if kind != "claim" or node["node_label"] == "EngineeringClaim"]

    def bundle(self, target, kind):
        is_edge = kind == "relationship"
        identifier = target["edge_id" if is_edge else "node_id"]
        status = target["verification_status"]
        links, cited_nodes, missing, inferred_matches = {}, {}, set(), {}
        clipped = False
        # Evidence IDs may name spans or observations. Source IDs may name documents
        # or opaque source records represented by an observation.
        refs = _refs(target)
        direct = set(target.get("evidence_ids", ())) | {ref["observation_id"] for ref in refs
                                                     if ref.get("observation_id")}
        direct.update(ref["evidence_span_id"] for ref in refs if ref.get("evidence_span_id"))
        source_ids = set(target.get("source_ids", ())) | set(target.get("source_record_ids", ()))
        if target.get("node_label") == "EngineeringClaim":
            span_id = _properties(target).get("evidence_span_id")
            if span_id:
                direct.add(span_id)
        if target.get("node_label") in {"EvidenceSpan", "SourceObservation", "SourceDocument"}:
            cited_nodes[identifier] = target
            if target["node_label"] == "EvidenceSpan":
                direct.add(identifier)

        def resolve(ids, group):
            nonlocal clipped
            wanted = sorted(ids)
            clipped |= len(wanted) > self.limit
            wanted = wanted[:self.limit]
            resolved = self.nodes(wanted)
            unresolved = set(wanted) - resolved.keys()
            for key, row in resolved.items():
                if group == "evidence" and row["node_label"] not in {"EvidenceSpan", "SourceObservation"}:
                    missing.add((key, "invalid_evidence_label"))
                else:
                    cited_nodes[key] = row
            if group == "evidence":
                missing.update((key, "missing_evidence") for key in unresolved)
            return unresolved

        def linked(key, allowed=None):
            nonlocal clipped
            rows = self.tx.run(LINKS, id=key, cap=self.limit + 1).data()
            clipped |= len(rows) > self.limit
            for entry in rows[:self.limit]:
                node = entry["node"]
                edge = GraphEdge.from_props(entry["edge"])
                if allowed is not None and node["node_label"] not in allowed:
                    continue
                links[edge.edge_id] = edge
                cited_nodes[node["node_id"]] = node
                if node["node_label"] == "EvidenceSpan" and key == identifier:
                    direct.add(node["node_id"])

        resolve(direct, "evidence")
        unresolved = resolve(source_ids, "source")
        if not is_edge:
            linked(identifier)
        # Resolve opaque source IDs through matching observation records. Those
        # are indirect context and do not count as a direct excerpt.
        represented = {source for row in cited_nodes.values() if row["node_label"] == "SourceObservation"
                       for source in row.get("source_ids", ())}
        unresolved -= represented
        if unresolved:
            rows = self.tx.run(SOURCE_RECORDS, ids=sorted(unresolved), cap=self.limit + 1).data()
            source_clipped = len(rows) > self.limit
            clipped |= source_clipped
            for entry in rows[:self.limit]:
                obs = entry["node"]
                cited_nodes[obs["node_id"]] = obs
                for ref in set(obs.get("source_ids", ())) & unresolved:
                    inferred_matches.setdefault(ref, set()).add(obs["node_id"])
            if not source_clipped and not clipped:
                missing.update((key, "unresolved_source_record") for key in unresolved - inferred_matches.keys())
        spans = sorted(key for key, row in cited_nodes.items() if row["node_label"] == "EvidenceSpan")
        clipped |= len(spans) > self.limit
        for key in spans[:self.limit]:
            linked(key, {"SourceDocument"})
            absent = resolve(set(cited_nodes[key].get("source_ids", ())), "source")
            missing.update((doc, "missing_span_document") for doc in absent)
        documents = {key: row for key, row in cited_nodes.items() if row["node_label"] == "SourceDocument"}
        observations = [_observation(row) for key, row in sorted(cited_nodes.items())
                        if row["node_label"] == "SourceObservation"]
        observation_urls = sorted({url for obs in observations
                                   for url in [obs.get("url"), *obs.get("source_urls", [])] if url})
        clipped |= len(observation_urls) > self.limit
        by_url = {}
        if observation_urls:
            url_refs = [json.dumps([{"url": url}], ensure_ascii=False, separators=(",", ":"))
                        for url in observation_urls[:self.limit]]
            rows = self.tx.run(OBSERVATION_DOCUMENTS, url_refs=url_refs, cap=self.limit + 1).data()
            if len(rows) > self.limit:
                clipped = True
            else:
                for item in rows:
                    document = item["node"]
                    for ref in _refs(document):
                        if ref.get("url"):
                            by_url.setdefault(ref["url"], []).append(document)
        citation_rows = []
        observation_document_matches = {}
        paired_documents = set()
        for key in spans[:self.limit]:
            span = cited_nodes[key]
            doc_ids = set(span.get("source_ids", ()))
            doc_ids.update(edge.source_node_id for edge in links.values()
                           if edge.relationship_type == "DOCUMENTS" and edge.target_node_id == key)
            associated = sorted(documents.keys() & doc_ids)
            paired_documents.update(associated)
            citation_rows.extend(_citation(status=status, span=span, document=documents.get(doc))
                                 for doc in associated or [None])
        citation_rows.extend(_citation(status=status, document=documents[key])
                             for key in sorted(documents.keys() - paired_documents))
        for obs in observations:
            urls = dict.fromkeys(filter(None, [obs.get("url"), *obs.get("source_urls", [])]))
            for url in urls or [None]:
                candidates = by_url.get(url, [])
                document = candidates[0] if len(candidates) == 1 else None
                if document:
                    observation_document_matches.setdefault(obs["observation_id"], []).append(document["node_id"])
                    documents[document["node_id"]] = document
                citation_rows.append(_citation(status=status, observation=obs, document=document, url=url))
        # URL-only provenance on relationships may name no imported document.
        seen_urls = {citation.url for citation in citation_rows}
        for url in sorted({ref["url"] for ref in refs if ref.get("url")} - seen_urls):
            citation_rows.append(_citation(status=status, url=url))
        direct_count = len(direct.intersection(spans))
        coverage = ("direct_evidence" if direct_count else "indirect_provenance" if citation_rows else "missing")
        clipped |= len(citation_rows) > self.limit
        return {
            "target": GraphEdge.from_props(target) if is_edge else GraphNode.from_props(target),
            "coverage": {"classification": coverage, "direct_span_count": direct_count,
                         "document_count": len(documents), "observation_count": len(observations)},
            "citations": citation_rows[:self.limit],
            "observations": observations, "links": [links[key] for key in sorted(links)],
            "source_nodes": [GraphNode.from_props(row) for key, row in sorted((cited_nodes | documents).items())
                             if key != identifier and row["node_label"] not in {"EvidenceSpan", "SourceObservation"}],
            "observation_document_matches": observation_document_matches,
            "source_record_matches": {key: sorted(value) for key, value in sorted(inferred_matches.items())},
            "missing_references": [{"reference_id": key, "reason": reason} for key, reason in sorted(missing)],
        }, clipped

    def conflicts(self, identifier, observation_ids):
        rows = self.tx.run(CONFLICTS, id=identifier, observations=sorted(observation_ids),
                           cap=self.limit + 1).data()
        findings = []
        for row in rows[:self.limit]:
            node = row["node"]
            finding = _properties(node)["conflict"]
            refs = [finding[key] for key in ("left", "right")]
            observed = self.nodes(ref["observation_id"] for ref in refs)
            sides = []
            for ref in refs:
                observation = observed.get(ref["observation_id"])
                sides.append({"stored_reference": ref, "observation": _observation(observation)
                              if observation and observation["node_label"] == "SourceObservation" else None})
            findings.append({"finding_id": node["node_id"], "field": finding["field"],
                             "category": finding["finding"], "verification_status": node["verification_status"],
                             "sides": sides})
        return findings, len(rows) > self.limit


    def path_coverage(self, path):
        if (not 0 <= path.length <= 3 or len(path.edge_ids) != path.length
                or len(path.node_ids) != path.length + 1 or len(set(path.node_ids)) != len(path.node_ids)):
            raise ValueError("Supply a bounded simple path returned by the traversal service.")
        nodes = self.nodes(path.node_ids)
        if len(nodes) != len(path.node_ids) or any(row["node_label"] == "EngineeringClaim" for row in nodes.values()):
            raise ValueError("Path contains missing or untrusted nodes.")
        edges = []
        for left, right, identifier in zip(path.node_ids, path.node_ids[1:], path.edge_ids):
            matches = self.target(identifier, "relationship")
            if len(matches) != 1:
                raise ValueError("Path relationship is missing or ambiguous.")
            edge = matches[0]
            if (edge["partition"] != TRUSTED_PARTITION
                    or {edge["source_node_id"], edge["target_node_id"]} != {left, right}):
                raise ValueError("Path includes an untrusted or disconnected relationship.")
            edges.append(edge)
        coverage, clipped = [], False
        items = [("node", key, nodes[key]) for key in path.node_ids]
        items.extend(("relationship", edge["edge_id"], edge) for edge in edges)
        for kind, key, row in items:
            if (kind, key) not in self._coverage:
                bundle, limited = self.bundle(row, kind)
                self._coverage[kind, key] = (bundle["coverage"], limited)
            item, limited = self._coverage[kind, key]
            clipped |= limited
            coverage.append({"kind": kind, "identifier": key, **item})
        return {"elements": coverage,
                "counts": dict(sorted(Counter(item["classification"] for item in coverage).items()))}, clipped
