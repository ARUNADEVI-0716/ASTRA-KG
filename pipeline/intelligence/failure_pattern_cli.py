"""Read-only CLI and local evaluation for failure pattern discovery."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, is_dataclass
import json
from pathlib import Path

from knowledge_graph.config import ConfigError, ENV_FILE
from knowledge_graph.connection import DatabaseError, Neo4jConnection
from knowledge_graph.graph_evaluation import content_digest, fingerprints, schema_digest
from knowledge_graph.health_check import failure
from knowledge_graph.import_validator import database_rows
from knowledge_graph.query_service import QueryService
from knowledge_graph.query_policy import TRUSTED_PARTITION
from knowledge_graph.schema_manager import inventory, local_config
from pipeline.collectors._common import ROOT, write_json
from .failure_patterns import FailurePatternService, LIMITATIONS, explain_cases, rank_patterns

OUTPUTS = (
    "failure_knowledge_readiness.json", "failure_patterns.json", "failure_pattern_evidence.json",
    "failure_claim_review_priorities.json", "failure_pattern_evaluation.json",
)

DEFAULT_REFERENCE = ROOT / "data/evaluation/failure_pattern_reference.json"

CLAIM_SHORTLIST_QUERY = """
MATCH (c:AstraKG:EngineeringClaim)
WHERE c.verification_status IN $statuses
OPTIONAL MATCH (c)-[r:MENTIONS_ENTITY]->(m:AstraKG)
WHERE r.partition = 'candidate' AND m.node_id IN $entities
RETURN c.node_id AS id, c.verification_status AS status, c.properties AS details,
       c.source_ids AS source_ids, collect(DISTINCT m.node_id) AS referenced_failure_entities
ORDER BY id LIMIT $cap
"""


def triage_candidates(connection, cases, documents):
    entities = sorted({case.mission.node_id for case in cases})
    rows = connection.execute_read(
        lambda tx: tx.run(CLAIM_SHORTLIST_QUERY, statuses=["pending_review", "candidate_unverified"],
                          entities=entities, cap=101).data()
    )
    shortlist = []
    statuses, categories = Counter(), Counter()
    for row in rows[:100]:
        details = json.loads(row["details"])
        tags = details.get("candidate_types") or [details.get("candidate_type")]
        tags = sorted(set(filter(None, tags)))
        statuses[row["status"]] += 1
        categories.update(tags)
        if row["referenced_failure_entities"]:
            priority, reason = 1, "Explicit candidate mention of an entity with a documented failure."
        elif "root_cause" in tags:
            priority, reason = 2, "Extraction marks a possible cause. Confirm context and identity independently."
        elif {"failure_event", "problem_or_failure"}.intersection(tags):
            priority, reason = 3, "Extraction mentions a possible failure. Review event identity and duplicate reports."
        else:
            continue
        sources = []
        for key in sorted(row["source_ids"] or []):
            document = documents.get(key, {})
            refs = json.loads(document.get("provenance_reference", "[]"))
            sources.append({"document_id": key, "title": document.get("name"),
                            "urls": [ref["url"] for ref in refs if ref.get("url")]})
        shortlist.append({"claim_id": row["id"], "verification_status": row["status"],
                          "candidate_types": tags, "priority": priority, "reason": reason,
                          "candidate_failure_entity_ids": sorted(row["referenced_failure_entities"]),
                          "sources": sources, "classification": "human_review_only"})
    return {"scanned": min(len(rows), 100), "truncated": len(rows) > 100,
            "verification_statuses": dict(sorted(statuses.items())),
            "candidate_type_counts": dict(sorted(categories.items())),
            "shortlist": sorted(shortlist, key=lambda row: (row["priority"], row["claim_id"]))[:12]}


def readiness(cases, patterns, *, truncated):
    affected = defaultdict(list)
    for case in cases:
        for node in case.subsystems:
            affected[node.node_id].append(case)
    comparisons = []
    for key, group in sorted(affected.items()):
        if len({case.mission.node_id for case in group}) > 1:
            comparisons.append({"subsystem": next(node for node in group[0].subsystems if node.node_id == key),
                                "failure_ids": [case.failure.node_id for case in group],
                                "entity_ids": sorted({case.mission.node_id for case in group}),
                                "support": explain_cases(group)})
    return {
        "documented_failures": len({case.failure.node_id for case in cases}),
        "canonical_mission_failures": sum(bool(case.canonical_mission_id) for case in cases),
        "failure_entity_types": dict(sorted(Counter(case.mission.entity_type for case in cases).items())),
        "missing_fields": dict(sorted(Counter(field for case in cases for field in case.missing_fields).items())),
        "with_documented_cause": sum(bool(case.causes) for case in cases),
        "with_affected_subsystem": sum(bool(case.subsystems) for case in cases),
        "with_reported_outcome": sum(bool(case.outcome) for case in cases),
        "evidence_coverage": dict(sorted(Counter(case.evidence_coverage for case in cases).items())),
        "unresolved_conflicts": len({finding["finding_id"] for case in cases for finding in case.conflicts}),
        "distinct_derived_lessons": len({item["lesson"].node_id for case in cases for item in case.lessons}),
        "cross_entity_comparisons": comparisons, "qualified_patterns": len(patterns),
        "truncated": truncated, "limitations": LIMITATIONS,
    }


def live_checks(cases, patterns, review, audits_unchanged, expected):
    groups = defaultdict(set)
    for case in cases:
        for subsystem in case.subsystems:
            groups[subsystem.name].add(case.failure.node_id)
    actual = {
        "documented_failure_ids": sorted({case.failure.node_id for case in cases}),
        "qualified_patterns": len(patterns),
        "multi_failure_subsystem_groups": {key: sorted(ids) for key, ids in sorted(groups.items()) if len(ids) > 1},
        "documented_cause_failures": sorted(case.failure.node_id for case in cases if case.causes),
        "distinct_derived_lessons": len({item["lesson"].node_id for case in cases for item in case.lessons}),
        "claim_status_counts": review["verification_statuses"], "preservation": audits_unchanged,
    }
    if set(expected) != set(actual):
        raise ValueError("Live reference must specify each failure evaluation field once.")
    return [{"case": key, "expected": value, "actual": actual[key], "passed": value == actual[key]}
            for key, value in expected.items()]


def evaluate(connection, output, data_root, reference, baseline_path=None):
    baseline = json.loads(baseline_path.read_text(encoding="utf8")) if baseline_path else None
    rows = connection.execute_read(database_rows)
    database = content_digest(rows)
    schema = schema_digest(connection.execute_read(inventory))
    before = fingerprints(data_root, output / OUTPUTS[-1])
    expected = json.loads(reference.read_text(encoding="utf-8-sig"))
    pre_existing = baseline["files"] if baseline else before
    files_to_compare = before.copy()
    if baseline and reference.resolve().is_relative_to(data_root.resolve()):
        reference_key = str(reference.resolve().relative_to(data_root.resolve()))
        if reference_key not in pre_existing:
            files_to_compare.pop(reference_key, None)
    if baseline:
        if database != baseline["database"] or schema != baseline["schema"] or files_to_compare != pre_existing:
            raise ValueError("The local graph, schema, or input files differ from the milestone baseline.")
    queries = QueryService(connection)
    result, cases = FailurePatternService(queries).cases()
    if result.status != "ok" or result.metadata.truncated:
        raise ValueError("The documented failure listing is unavailable or incomplete.")
    patterns = rank_patterns(cases)
    audits = triage_candidates(connection, cases,
                              {row["props"]["node_id"]: row["props"] for row in rows[0]
                               if "SourceDocument" in row["labels"]})
    claim_ids = {row["props"]["node_id"] for row in rows[0] if "EngineeringClaim" in row["labels"]}
    factual_claim_edges = [row["props"]["edge_id"] for row in rows[1]
                           if row["props"]["partition"] == TRUSTED_PARTITION
                           and any(row[key] in claim_ids for key in ("source", "target"))]
    preserved = {
        "database_unchanged": database == content_digest(connection.execute_read(database_rows)),
        "schema_unchanged": schema == schema_digest(connection.execute_read(inventory)),
        "files_unchanged": before == fingerprints(data_root, output / OUTPUTS[-1]),
        "pre_existing_files_checked": len(pre_existing),
        "including_evaluation_reference": len(before),
        "database_sha256": database,
        "schema_sha256": schema,
    }
    immutable = all(preserved[key] for key in ("database_unchanged", "schema_unchanged", "files_unchanged"))
    checks = live_checks(cases, patterns, audits, immutable, expected)
    checks.append({"case":"factual_claim_exclusion","expected":[],"actual":factual_claim_edges,
                   "passed":not factual_claim_edges})
    if not immutable:
        raise ValueError("Preservation checks failed before writing results.")
    ready = readiness(cases, patterns, truncated=any(case.truncated for case in cases))
    report = {"status": "passed" if all(item["passed"] for item in checks) else "failed",
              "checks": checks, "preservation": preserved,
              "node_count":len(rows[0]), "relationship_count":len(rows[1]),
              "m5_2_readiness": "human_review_required" if not patterns else "review_available_support"}
    output.mkdir(parents=True, exist_ok=True)
    entries = (ready, {"patterns": patterns, "limitations": LIMITATIONS},
               {"pattern_evidence": {row["pattern_id"]: [case.citations for case in row["cases"]] for row in patterns},
                "supporting_cases": [asdict(case) for case in cases]}, audits, report)
    def encode(value):
        if is_dataclass(value):
            return asdict(value)
        raise TypeError("Unexpected evaluation result type")

    for name, data in zip(OUTPUTS, entries):
        write_json(output / name, json.loads(json.dumps(data, default=encode)))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("discover").add_argument("--subsystem")
    sub.add_parser("related").add_argument("entity")
    sub.add_parser("pattern").add_argument("pattern_id")
    explain = sub.add_parser("explain")
    explain.add_argument("first")
    explain.add_argument("second")
    evaluation = sub.add_parser("evaluate")
    evaluation.add_argument("--output", type=Path, default=ROOT / "data/evaluation")
    evaluation.add_argument("--data-root", type=Path, default=ROOT / "data")
    evaluation.add_argument("--baseline", type=Path)
    evaluation.add_argument("--expected", type=Path, default=DEFAULT_REFERENCE)
    args = vars(parser.parse_args(argv))
    command, env_file = args.pop("command"), args.pop("env_file")
    try:
        with Neo4jConnection(local_config(env_file)) as connection:
            if command == "evaluate":
                report = evaluate(connection, args["output"], args["data_root"], args["expected"], args["baseline"])
                print(json.dumps(report, indent=2))
                return int(report["status"] != "passed")
            result = getattr(FailurePatternService(QueryService(connection)), command)(**args)
        print(json.dumps(asdict(result), ensure_ascii=True, indent=2))
        return 0
    except (DatabaseError, ConfigError) as error:
        details, code = failure(error)
        print(json.dumps(details))
        return code
    except (OSError, ValueError, KeyError) as error:
        print(f"Failure discovery could not complete: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
