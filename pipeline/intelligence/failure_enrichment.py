"""Apply an explicitly reviewed, additive failure enrichment to a graph snapshot."""

import json

from pipeline.integration.graph_schema import stable_id


def apply_review(graph, plan):
    claims = {row["candidate_id"]: row for row in plan["decisions"]}
    if len(claims) != len(plan["decisions"]):
        raise ValueError("Duplicate review decisions")
    used = set()
    for key, row in claims.items():
        claim = graph.nodes[key]
        span = graph.nodes[claim["properties"]["evidence_span_id"]]
        locator = span["provenance_reference"][0]
        matches = (claim["node_label"] == "EngineeringClaim"
                   and claim["verification_status"] == row["current_status"]
                   and span["verification_status"] == "source_observed"
                   and span["source_ids"] == [row["source_id"]]
                   and span["description"] == row["exact_evidence"]
                   and [locator.get(field) for field in ("start", "end", "source_field", "page_number")]
                   == row["locator"])
        if not matches:
            raise ValueError(f"Review evidence has drifted: {key}")

    for item in plan["entities"]:
        key, label, name, doc = (item[field] for field in ("id", "label", "name", "source_id"))
        reference = {"source_record_id": doc, "review_id": plan["review_id"]}
        graph.node(key, label, name, "source_attributed",
                   canonical_id=key if item.get("canonical") else "",
                   source_ids=[doc], provenance=[reference], description=item.get("description", ""),
                   **item.get("properties", {}))
        if item.get("canonical"):
            graph.expected_canonical_ids.add(key)

    for item in plan["relationships"]:
        source, kind, target = (item[field] for field in ("source", "kind", "target"))
        status = item.get("status", "source_attributed")
        identifier = stable_id("edge", source, kind, target, "factual", status)
        if bool(item.get("existing")) != (identifier in graph.edges):
            raise ValueError("Reviewed relationship existence differs from the plan")
        spans, records, refs = set(), set(item.get("source_ids", [])), []
        for key in item.get("candidate_ids", []):
            row = claims[key]
            if row["decision"] != "approve_scoped_assertion":
                raise ValueError("Unapproved claim in factual enrichment")
            used.add(key)
            doc = row["source_id"]
            span = graph.nodes[key]["properties"]["evidence_span_id"]
            spans.add(span)
            records.add(doc)
            refs.append({"review_id": plan["review_id"], "candidate_id": key,
                         "source_record_id": doc, "evidence_span_id": span,
                         "scope": item["rationale"]})
        refs.extend({"review_id": plan["review_id"], "source_record_id": doc,
                     "scope": item["rationale"]} for doc in item.get("source_ids", []))
        if not records or any(graph.nodes[doc]["node_label"] != "SourceDocument" for doc in records):
            raise ValueError("Reviewed relationship needs an available source document")
        graph.edge(source, kind, target, status, "factual", "scoped_human_review",
                   item["rationale"], evidence=spans, records=records, provenance=refs)
        # Direct node citations are scoped to factual assertion nodes, not mission-wide.
        cited = source if kind == "CAUSED_BY" else target
        node = graph.nodes[cited]
        if node["node_label"] == "FailureEvent" and kind == "EXPERIENCED_FAILURE" and spans:
            symptoms = item.get("observed_symptoms")
            if symptoms:
                node["properties"]["observed_symptoms"] = symptoms
            node["source_ids"] = sorted(set(node["source_ids"]) | records)
            node["provenance_reference"] = list({
                json.dumps(ref, sort_keys=True): ref for ref in [*node["provenance_reference"], *refs]
            }.values())
    if used != {key for key, row in claims.items() if row["decision"] == "approve_scoped_assertion"}:
        raise ValueError("Approved review rows and applied assertions differ")
    return graph
