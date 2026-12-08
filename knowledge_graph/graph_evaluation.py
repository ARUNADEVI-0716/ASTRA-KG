"""Evaluate an imported ASTRA-KG snapshot with read-only queries."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from pipeline.collectors._common import ROOT, write_json
from pipeline.integration.entity_resolver import read
from pipeline.integration.graph_validator import statistics
from .config import ConfigError, ENV_FILE
from .connection import DatabaseError, Neo4jConnection
from .evaluation_benchmark import benchmark, load_cases, performance
from .health_check import check_connection, failure
from .import_validator import DEFAULT_INPUT, canonical_json, compare, database_rows, load_snapshot
from .query_policy import TRUSTED_PARTITION, TRUSTED_PATH_PREDICATE
from .query_service import QueryService
from .schema_manager import inventory, local_config

DEFAULT_CASES = ROOT / "data/evaluation/m4_benchmark_cases.json"
DEFAULT_REPORT = ROOT / "data/evaluation/m4_graph_evaluation.json"


def quantity(count, denominator):
    return {"count": count, "denominator": denominator,
            "percentage": round(100 * count / denominator, 2) if denominator else None}


def fingerprints(directory, report):
    return {str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(directory.rglob("*"))
            if path.is_file() and path.resolve() != report.resolve()}


def digest(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def content_digest(rows):
    return digest([sorted(group, key=canonical_json) for group in rows])


def schema_digest(schema):
    return digest({key: sorted(rows, key=lambda row: row["name"]) for key, rows in schema.items()})


def quality(graph):
    result = statistics(graph)
    nodes, edges = graph.nodes, graph.edges
    all_nodes = list(nodes.values())
    missions = [row for row in all_nodes if row["node_label"] == "Mission"]
    documents = [row for row in all_nodes if row["node_label"] == "SourceDocument"]
    canonical = [row for row in all_nodes if row["canonical_entity_id"]]
    observed = defaultdict(lambda: defaultdict(list))
    for row in all_nodes:
        if row["node_label"] == "SourceObservation":
            observation = row["properties"]["observation"]
            for field, values in observation.get("values", {}).items():
                observed[observation["canonical_entity_id"]][field].extend(values)
    spans = {key for key, row in nodes.items() if row["node_label"] == "EvidenceSpan"}
    explicit = Counter("direct_span" if any(key in spans for key in row["evidence_ids"]) else
                       "observation_reference_only" if row["evidence_ids"] else
                       "no_explicit_evidence_id" for row in edges.values())
    result["edge_evidence_coverage"] = {key: quantity(explicit[key], len(edges)) for key in
        ("direct_span", "observation_reference_only", "no_explicit_evidence_id")}
    result["source_attribution"] = {
        "nodes_with_provenance": quantity(result["coverage"]["nodes_with_provenance"], len(nodes)),
        "edges_with_provenance": quantity(result["coverage"]["edges_with_provenance"], len(edges)),
        "documents_with_url": quantity(sum(any(ref.get("url") for ref in row["provenance_reference"])
                                           for row in documents), len(documents)),
    }
    result["mission_missing_observations"] = {
        field: quantity(sum(not observed[row["node_id"]][field] for row in missions), len(missions))
        for field in ("launch_date", "mission_end_date", "mission_outcome", "classification")
    }
    resolution = Counter(row["properties"].get("resolution_status", "unknown") for row in canonical)
    result["canonical_resolution"] = {status: quantity(count, len(canonical))
                                       for status, count in sorted(resolution.items())}
    result["isolation"] = {
        "all_edges": quantity(result["topology"]["isolated_nodes"], len(nodes)),
        "factual_only": quantity(result["factual_topology"]["isolated_nodes"], len(nodes)),
    }
    return result


def citation_audit(graph, directory):
    nodes = graph.nodes
    pages = {row["evidence_id"]: row for row in read(directory, "nasa_ntrs_pages.jsonl")}
    lessons = {row["lesson_id"]: row for row in read(directory, "nasa_llis_lessons.csv")}
    result = []
    for key, span in sorted(nodes.items()):
        if span["node_label"] != "EvidenceSpan":
            continue
        reference = next(iter(span["provenance_reference"]), {})
        docs = span["source_ids"]
        documents_resolve = bool(docs) and all(nodes.get(doc, {}).get("node_label") == "SourceDocument" for doc in docs)
        page = pages.get(reference.get("page_evidence_id"))
        if page:
            text = page.get("extracted_text")
            location_valid = (page.get("page_number") == reference.get("page_number")
                              and "ntrs:" + str(page.get("source_citation_id")) in docs)
        else:
            lesson = next((lessons[doc.split(":", 1)[1]] for doc in docs
                           if doc.startswith("llis:") and doc.split(":", 1)[1] in lessons), None)
            text = lesson.get(reference.get("source_field")) if lesson else None
            location_valid = bool(lesson and reference.get("source_url") == lesson.get("original_lesson_url"))
        start, end = reference.get("start"), reference.get("end")
        bounds_valid = type(start) is int and type(end) is int and 0 <= start < end
        if not documents_resolve or not bounds_valid:
            status = "invalid"
        elif not isinstance(text, str):
            status = "source_text_unavailable"
        elif location_valid and end <= len(text) and text[start:end] == span["description"]:
            status = "matched"
        else:
            status = "invalid"
        result.append({"span_id": key, "documents_resolve": documents_resolve, "offset_status": status})
    return {"spans": len(result), "document_citations_resolved": quantity(
                sum(item["documents_resolve"] for item in result), len(result)),
            "offset_statuses": dict(Counter(item["offset_status"] for item in result)),
            "issues": [item for item in result if item["offset_status"] != "matched"]}


def trusted_partitions(tx):
    rows = tx.run(
        "MATCH p=(:AstraKG)-[r]->(:AstraKG) WHERE " + TRUSTED_PATH_PREDICATE
        + " RETURN r.partition AS partition, count(r) AS count"
    ).data()
    return {row["partition"]: row["count"] for row in rows}


def trust_checks(snapshot, results, actual_partitions):
    graph = snapshot.graph
    factual = [row for row in graph.edges.values() if row["partition"] == TRUSTED_PARTITION]
    leaks = [row["edge_id"] for row in factual
             if any(graph.nodes[row[key]]["node_label"] == "EngineeringClaim"
                    for key in ("source_node_id", "target_node_id"))]
    status = Counter(graph.expected_claims.values())
    audit = [row for row in results if row["category"] == "trust"]
    expected_partitions = {TRUSTED_PARTITION: len(factual)} if factual else {}
    return {"factual_edges_checked": len(factual), "factual_claim_edges": leaks,
            "live_trusted_partitions": actual_partitions,
            "live_partition_policy_passed": actual_partitions == expected_partitions,
            "claim_statuses": dict(status), "benchmark_trust_cases": quantity(sum(row["passed"] for row in audit), len(audit)),
            "unresolved_conflicts": len(graph.expected_conflicts)}


def run(connection, snapshot_dir, cases_path, data_root, output, *, repetitions=5):
    before_files = fingerprints(data_root, output)
    input_cases_hash = hashlib.sha256(cases_path.read_bytes()).hexdigest()
    cases = load_cases(cases_path)
    health = check_connection(connection)
    snapshot = load_snapshot(snapshot_dir)
    initial_rows = connection.execute_read(database_rows)
    initial_schema = connection.execute_read(inventory)
    integrity = compare(snapshot, initial_rows)
    if integrity["status"] != "passed":
        return {"status": "failed", "stage": "preflight", "database_integrity": integrity}
    service = QueryService(connection)
    first = benchmark(service, cases)
    second = benchmark(service, cases)
    changed_cases = [a["id"] for a, b in zip(first, second) if a != b]
    timing = performance(service, cases, repetitions)
    citations = citation_audit(snapshot.graph, data_root / "processed")
    trust = trust_checks(snapshot, first, connection.execute_read(trusted_partitions))
    end_state = content_digest(connection.execute_read(database_rows))
    start_state = content_digest(initial_rows)
    end_schema = schema_digest(connection.execute_read(inventory))
    start_schema = schema_digest(initial_schema)
    after_files = fingerprints(data_root, output)
    changed_files = sorted(key for key in before_files.keys() | after_files.keys()
                           if before_files.get(key) != after_files.get(key))
    fixture_unchanged = input_cases_hash == hashlib.sha256(cases_path.read_bytes()).hexdigest()
    passed = sum(row["passed"] for row in first)
    reproducibility = dict(cases_matching=len(first) - len(changed_cases), changed_cases=changed_cases,
                           benchmark_fixture_unchanged=fixture_unchanged,
                           database_fingerprint_before=start_state, database_fingerprint_after=end_state,
                           database_unchanged=start_state == end_state,
                           schema_fingerprint_before=start_schema, schema_fingerprint_after=end_schema,
                           schema_unchanged=start_schema == end_schema,
                           pre_existing_files_checked=len(before_files), changed_files=changed_files)
    ready = (passed == len(first) and not changed_cases and fixture_unchanged and not changed_files
             and start_state == end_state and start_schema == end_schema and not trust["factual_claim_edges"]
             and trust["live_partition_policy_passed"] and not citations["issues"])
    return {"status": "passed" if ready else "failed", "health": health,
            "database_integrity": integrity, "schema_inventory_counts": {
                "constraints": len(initial_schema["constraints"]),
                "indexes": len(initial_schema["indexes"]),
                "online_indexes": sum(row["state"] == "ONLINE" for row in initial_schema["indexes"])},
            "quality": quality(snapshot.graph), "citation_audit": citations, "trust": trust,
            "benchmark": {"spec_sha256": input_cases_hash, "pass_rate": quantity(passed, len(first)),
                          "cases": first, "failed_ids": [row["id"] for row in first if not row["passed"]]},
            "performance": timing, "reproducibility": reproducibility,
            "limitations": [
                "Connectivity and evidence coverage describe traceability, not factual correctness.",
                "Counts apply to this imported snapshot; disconnected and incomplete records remain visible.",
                "Hand-labelled local cases and warm timings do not measure general accuracy or scalability.",
            ],
            "m5_readiness": "ready_for_review" if ready else "needs_review"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=5)
    args = parser.parse_args(argv)
    try:
        with Neo4jConnection(local_config(args.env_file)) as connection:
            report = run(connection, args.input_dir, args.cases, args.data_root, args.report, repetitions=args.runs)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.report, report)
    except (DatabaseError, ConfigError) as error:
        details, code = failure(error)
        print(json.dumps(details))
        return code
    except (ValueError, OSError, KeyError) as error:
        print(f"Evaluation could not complete: {error}")
        return 1
    print(json.dumps({key: report.get(key) for key in ("status", "stage", "m5_readiness")},
                     indent=2))
    if "benchmark" in report:
        print(json.dumps({"pass_rate": report["benchmark"]["pass_rate"],
                          "failed_ids": report["benchmark"]["failed_ids"],
                          "reproducibility": report["reproducibility"]}, indent=2))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
