"""Assemble a graph from the local integration, curated and evidence datasets."""

from collections import defaultdict
from dataclasses import dataclass, field
import json

from ..intelligence.evidence_validator import load_validation
from ..intelligence.lesson_review import read_log, review_rows
from .entity_resolver import read
from .graph_schema import load_schema, stable_id


@dataclass
class Graph:
    schema: dict = field(default_factory=load_schema)
    nodes: dict = field(default_factory=dict)
    edges: dict = field(default_factory=dict)
    source_records: set = field(default_factory=set)
    expected_claims: dict = field(default_factory=dict)
    expected_conflicts: set = field(default_factory=set)
    expected_canonical_ids: set = field(default_factory=set)
    input_counts: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)

    def node(self, key, label, name, status, *, canonical_id="", description="",
             source_ids=(), provenance=(), **properties):
        if key in self.nodes:
            raise ValueError(f"Duplicate node ID: {key}")
        self.nodes[key] = dict(node_id=key, node_label=label, name=name, description=description,
                               canonical_entity_id=canonical_id, verification_status=status,
                               source_ids=sorted(set(source_ids)), provenance_reference=list(provenance),
                               properties=properties, schema_version=self.schema["schema_version"])
        return key

    def edge(self, source, kind, target, status, partition, method, rationale, *,
             evidence=(), records=(), provenance=()):
        key = stable_id("edge", source, kind, target, partition, status)
        if key not in self.edges:
            self.edges[key] = dict(edge_id=key, source_node_id=source, target_node_id=target,
                                  relationship_type=kind, partition=partition, verification_status=status,
                                  evidence_ids=[], source_record_ids=[], provenance_reference=[],
                                  derivation_method=[], decision_rationale=[],
                                  schema_version=self.schema["schema_version"])
        edge = self.edges[key]
        for field_name, values in (("evidence_ids", evidence), ("source_record_ids", records),
                                   ("provenance_reference", provenance), ("derivation_method", [method]),
                                   ("decision_rationale", [rationale])):
            unique = {json.dumps(item, sort_keys=True): item for item in [*edge[field_name], *values]}
            edge[field_name] = [unique[item] for item in sorted(unique)]
        return key


def keyed(rows, field_name):
    indexed = {}
    for row in rows:
        key = row[field_name]
        if not key or key in indexed:
            raise ValueError(f"Missing or duplicate {field_name}: {key!r}")
        indexed[key] = row
    return dict(sorted(indexed.items()))


def document(graph, key, kind, title, url, **metadata):
    graph.source_records.add(key)
    return graph.node(key, "SourceDocument", title or key, "source_attributed",
                      provenance=[{"url": url}] if url else [], document_type=kind, **metadata)


def add_canonical(graph, fetch):
    canonical = keyed(fetch("canonical_entities.csv"), "canonical_entity_id")
    mapping = keyed(fetch("entity_source_mapping.csv"), "source_record_id")
    observations = keyed(fetch("entity_observations.jsonl"), "observation_id")
    graph.expected_canonical_ids.update(canonical)
    observations_by_entity = defaultdict(list)
    for row in observations.values():
        observations_by_entity[row["canonical_entity_id"]].append(row["observation_id"])
    known_source_ids = {row["source_record_id"] for row in observations.values()}
    expected_mapping = {}
    for row in canonical.values():
        key = row["canonical_entity_id"]
        records = json.loads(row["source_record_ids"])
        if not records or int(row["source_count"]) != len(set(records)):
            raise ValueError(f"Invalid source membership for {key}")
        if not set(records) <= known_source_ids:
            raise ValueError(f"Canonical entity {key} references an unknown source record")
        primary = row["resolution_status"] != "Source-supported"
        for record in records if primary else ():
            if record in expected_mapping:
                raise ValueError(f"Multiple primary canonical entities for {record}")
            expected_mapping[record] = key
        graph.node(key, graph.schema["canonical_labels"][row["entity_type"]], row["canonical_name"],
                   "source_attributed", canonical_id=key, source_ids=records,
                   provenance=[{"observation_id": obs} for obs in observations_by_entity[key]]
                   or [{"source_record_id": record} for record in sorted(records)],
                   aliases=json.loads(row["aliases"]), resolution_status=row["resolution_status"],
                   resolution_method=json.loads(row["resolution_method"]))
    if expected_mapping != {key: row["canonical_entity_id"] for key, row in mapping.items()}:
        raise ValueError("Source mapping differs from canonical memberships")
    for key, row in observations.items():
        source = row["source_record_id"]
        entity = row["canonical_entity_id"]
        if source not in mapping or mapping[source]["canonical_entity_id"] != entity:
            raise ValueError(f"Observation {key} differs from the source mapping")
        graph.source_records.add(source)
        graph.node(key, "SourceObservation", key, "source_observed", source_ids=[source],
                   provenance=[{k: row.get(k, "") for k in ("url", "source_urls", "retrieved_at")}],
                   observation=row)
        graph.edge(entity, "HAS_OBSERVATION", key, "source_attributed", "factual",
                   "source_mapping", "Source record maps to this canonical entity", records=[source],
                   evidence=[key])
    return {key: row["canonical_entity_id"] for key, row in mapping.items()}


def add_seed(graph, fetch, mapping):
    for key, row in keyed(fetch("sources.csv"), "source_id").items():
        document(graph, "seed-source:" + key, "curated_reference", row["title"], row["url"],
                 publisher=row["publisher"])
    subsystems = {}
    for key, row in keyed(fetch("failures.csv"), "failure_id").items():
        failure = "seed-failure:" + key
        source = ["seed-source:" + row["source_id"]] if row["source_id"] else []
        graph.source_records.add(failure)
        graph.node(failure, "FailureEvent", key, "source_attributed", source_ids=source,
                   description=row["mechanism"], provenance=[{"source_record_id": failure}],
                   assertion_status=row["certainty"])
        status, partition = ("source_attributed", "factual") if source else ("unverified", "candidate")
        if row["subsystem"]:
            label = row["subsystem"]
            if label not in subsystems:
                subsystems[label] = graph.node(stable_id("subsystem", label), "Subsystem", label,
                                               "source_attributed")
            target = subsystems[label]
            graph.nodes[target]["source_ids"] = sorted(set(graph.nodes[target]["source_ids"] + source))
            graph.edge(failure, "AFFECTS_SUBSYSTEM", target, status, partition, "curated_field",
                       "Subsystem recorded for the failure", records=[failure,*source])
        if row["certainty"] == "confirmed root cause" and row["mechanism"]:
            cause = graph.node(stable_id("cause", failure), "FailureCause", "Recorded cause of " + key,
                               "source_attributed", description=row["mechanism"], source_ids=source,
                               provenance=[{"source_record_id": failure}])
            graph.edge(failure, "CAUSED_BY", cause, status, partition, "curated_certainty",
                       "Curated record explicitly classifies the mechanism as a confirmed cause",
                       records=[failure,*source])
        for doc in source:
            graph.edge(doc, "DOCUMENTS", failure, "source_attributed", "factual", "curated_reference",
                       "Curated failure cites this document", records=[failure, doc])
    for key, row in keyed(fetch("lessons.csv"), "lesson_id").items():
        lesson = "seed-lesson:" + key
        source = ["seed-source:" + row["source_id"]] if row["source_id"] else []
        graph.source_records.add(lesson)
        graph.node(lesson, "EngineeringLesson", row["lesson"] or key, row["review_status"],
                   source_ids=source, provenance=[{"source_record_id": lesson}])
        for doc in source:
            graph.edge(lesson, "DERIVED_FROM", doc, "derived", "derived", "curated_reference",
                       "Curated lesson cites the source", records=[lesson,doc])
        if row["verification_task"]:
            activity = graph.node(stable_id("verification", lesson), "VerificationActivity",
                                  row["verification_task"], row["review_status"], source_ids=source,
                                  provenance=[{"source_record_id": lesson}])
            graph.edge(lesson, "REQUIRES_VERIFICATION", activity, "derived", "derived", "curated_field",
                       "Curated lesson records a proposed verification task", records=[lesson,*source])
    relation = {"FOLLOWS_ON_FROM": "FOLLOWS_ON_FROM", "EXPERIENCED": "EXPERIENCED_FAILURE",
                "SUGGESTS_LESSON": "HAS_LESSON"}
    endpoints = dict(mapping)
    endpoints.update({"seed:" + key.split(":")[-1]: key for key in graph.source_records
                      if key.startswith(("seed-failure:", "seed-lesson:"))})
    for row in fetch("relationships.csv"):
        source = ["seed-source:" + row["source_id"]] if row["source_id"] else []
        status = row["review_status"]
        partition = "derived" if status == "derived" else "factual" if status == "source supported" and source else "candidate"
        graph.edge(endpoints["seed:"+row["subject_id"]], relation[row["predicate"]],
                   endpoints["seed:"+row["object_id"]], status if partition != "candidate" else "unverified",
                   partition, "curated_relationship", "Curated relationship with retained review classification",
                   records=source, provenance=[row])


def add_claim(graph, key, doc, status, text, reference, *, valid, **metadata):
    span = stable_id("span", key)
    graph.source_records.add(key)
    graph.node(span, "EvidenceSpan", key, "source_observed" if valid else "unverified",
               description=text, source_ids=[doc], provenance=[reference], **metadata)
    graph.node(key, "EngineeringClaim", key, status, description=text, source_ids=[doc],
               provenance=[reference], evidence_span_id=span, **metadata)
    graph.expected_claims[key] = status
    graph.edge(key, "SUPPORTED_BY", span, status, "candidate", "literal_evidence_span",
               "Claim retains its recorded review status", evidence=[span], records=[doc, key])
    if valid:
        graph.edge(doc, "DOCUMENTS", span, "source_attributed", "factual", "validated_source_span",
                   "Span matches its source text; this edge records provenance", evidence=[span], records=[doc])


def add_nasa(graph, fetch, processed, review):
    for key, row in keyed(fetch("nasa_ntrs_reports.csv"), "ntrs_id").items():
        document(graph, "ntrs:"+key, "technical_report", row["title"], row["ntrs_record_url"],
                 retrieved_at=row.get("retrieved_at", ""), publication_dates=row.get("publication_dates", ""))
    pages = keyed(fetch("nasa_ntrs_pages.jsonl"), "evidence_id")
    for key, row in keyed(fetch("nasa_ntrs_evidence.jsonl"), "evidence_id").items():
        doc = "ntrs:" + row["source_citation_id"]
        page = pages.get(row["page_evidence_id"], {})
        start, end = row["text_start"], row["text_end"]
        text = row["extracted_text"]
        original = page.get("extracted_text", "")
        valid = (doc in graph.nodes and page.get("source_citation_id") == row["source_citation_id"]
                 and page.get("page_number") == row.get("page_number")
                 and page.get("source_sha256") == row.get("source_sha256")
                 and type(start) is int and type(end) is int and 0 <= start < end <= len(original)
                 and original[start:end] == text)
        if not valid:
            graph.issues.append(f"Invalid NTRS evidence span: {key}")
        reference = {field: row.get(field) for field in ("page_number", "page_evidence_id", "section_heading",
                     "source_document_url", "source_sha256", "retrieval_timestamp", "extraction_method")}
        reference.update(start=start, end=end, original_evidence_id=key)
        add_claim(graph, "ntrs_evidence:"+key, doc, row["claim_status"], text, reference, valid=valid,
                  candidate_types=row.get("candidate_types", []))
    lessons = keyed(fetch("nasa_llis_lessons.csv"), "lesson_id")
    for key, row in lessons.items():
        document(graph, "llis:"+key, "llis_lesson", row["subject"], row["original_lesson_url"],
                 retrieved_at=row.get("retrieved_at", ""), lesson_date=row.get("lesson_date", ""))
    knowledge = processed / "nasa_llis_knowledge.jsonl"
    graph.input_counts[knowledge.name] = len(fetch(knowledge.name))
    decisions = read_log(review / "nasa_llis_review_decisions.csv")
    graph.input_counts["nasa_llis_review_decisions.csv"] = len(decisions)
    if not knowledge.is_file():
        if decisions:
            graph.issues.append("LLIS review events supplied without their source candidates")
        return
    validated = load_validation(knowledge, processed / "nasa_llis_lessons.csv")
    reviewed = keyed(review_rows(validated, decisions), "evidence_id")
    for key, row in reviewed.items():
        ok = not row["validation_issues"]
        if not ok:
            graph.issues.append(f"Invalid LLIS evidence span: {key}: {row['validation_issues']}")
        reference = {field: row[field] for field in ("source_field", "source_url", "start", "end",
                     "extraction_method")}
        reference.update(original_evidence_id=key)
        add_claim(graph, "llis_claim:"+key, "llis:"+row["lesson_id"], row["verification_status"],
                  row["supporting_text"], reference, valid=ok, candidate_type=row["candidate_type"],
                  extraction_status=row["extraction_verification_status"],
                  reviewer_decision=row["reviewer_decision"], review_timestamp=row["review_timestamp"],
                  source_checked=row["source_checked"])
    graph.input_counts["llis_claims"] = len(reviewed)


def add_conflicts(graph, rows):
    disputed_vehicles = set()
    for row in rows:
        sides = [json.loads(row[key]) for key in ("left", "right")]
        ordered = sorted(sides, key=lambda side: json.dumps(side, sort_keys=True))
        original = {**row, "left": ordered[0], "right": ordered[1]}
        key = stable_id("conflict", original)
        graph.expected_conflicts.add(key)
        graph.node(key, "ConflictFinding", row["field"], "unresolved",
                   source_ids=[side["source_record_id"] for side in sides], provenance=ordered,
                   conflict=original)
        for side in sides:
            graph.edge(side["observation_id"], "HAS_CONFLICT", key, "conflicting", "candidate",
                       "upstream_conflict", "Preserved finding with no recorded resolution",
                       records=[side["source_record_id"]], evidence=[side["observation_id"]])
        if row["finding"] == "potential_contradiction" and row["field"] == "launch_vehicle":
            disputed_vehicles.add(row["canonical_entity_id"])
    return disputed_vehicles


def add_integration_edges(graph, rows, disputed_vehicles):
    predicates = {"agency_participation": "PARTICIPATED_IN", "launch_vehicle_observed": "LAUNCHED_BY",
                  "launch_association": "ASSOCIATED_WITH_LAUNCH", "has_component": "PART_OF",
                  "has_spacecraft_observation": "HAS_SPACECRAFT_OBSERVATION",
                  "mentions_entity": "MENTIONS_ENTITY"}
    reverse = {"agency_participation", "launch_association", "has_component"}
    for row in rows:
        kind, status = row["relationship_type"], row["link_status"]
        if status not in {"source_supported", "confirmed", "ambiguous", "unverified"}:
            raise ValueError(f"Unknown integration link status: {status}")
        source = row["subject_id"] or row["source_record_id"]
        target = row["canonical_entity_id"]
        evidence = json.loads(row["evidence_reference"])
        refs = evidence if isinstance(evidence, list) else [evidence]
        refs = [*refs, {"upstream_link_status": row["link_status"],
                        "upstream_source_review_status": row.get("source_review_status", "")}]
        evidence_ids = [ref["observation_id"] for ref in refs if ref.get("observation_id")]
        if kind == "launch_vehicle_observed" and source in disputed_vehicles:
            status = "conflicting"
        claim = graph.nodes.get(source, {}).get("node_label") == "EngineeringClaim"
        if claim:
            evidence_ids.append(graph.nodes[source]["properties"]["evidence_span_id"])
        if kind in reverse:
            source, target = target, source
        partition = "factual" if status in {"source_supported", "confirmed"} and not claim else "candidate"
        if claim and status == "confirmed":
            status = graph.nodes[source]["verification_status"]
        graph.edge(source, predicates[kind], target, status, partition, row["matching_method"],
                   row["decision_rationale"], evidence=evidence_ids, records=[row["source_record_id"]],
                   provenance=refs)


def build(processed, review, schema=None):
    graph = Graph(schema if schema is not None else load_schema())

    def fetch(filename, directory=processed):
        rows = read(directory, filename)
        graph.input_counts[filename] = len(rows)
        return rows

    mapping = add_canonical(graph, fetch)
    if not mapping:
        raise ValueError("A canonical entity registry and source mapping are required")
    add_seed(graph, fetch, mapping)
    add_nasa(graph, fetch, processed, review)
    disputed = add_conflicts(graph, fetch("entity_conflicts.csv", review))
    add_integration_edges(graph, fetch("entity_relationship_candidates.csv"), disputed)
    plan = review / "failure_enrichment_plan.json"
    if plan.is_file():
        from ..intelligence.failure_enrichment import apply_review

        apply_review(graph, json.loads(plan.read_text(encoding="utf-8")))
    return graph
