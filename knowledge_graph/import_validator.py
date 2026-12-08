"""Validate graph export inputs and compare imported records to the snapshot."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from pipeline.collectors._common import ROOT, write_json
from pipeline.integration.graph_builder import Graph
from pipeline.integration.graph_exporter import IMPORT_ORDER, headers, verify_manifest
from pipeline.integration.graph_schema import load_schema
from pipeline.integration.graph_validator import validate
from .config import ConfigError, ENV_FILE
from .connection import DatabaseError, Neo4jConnection
from .health_check import failure
from .schema_manager import LABEL, local_config

DEFAULT_INPUT = ROOT / "data/processed/graph"
DEFAULT_VALIDATION = ROOT / "data/evaluation/neo4j_import_validation.json"
STRING_ARRAYS = {"source_ids", "source_record_ids", "evidence_ids", "derivation_method", "decision_rationale"}


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def read_rows(path, fields):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != headers(fields):
            raise ValueError(f"Unexpected header in {path.name}")
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed row {line} in {path.name}")
            record = {}
            for (key, datatype), value in zip(fields.items(), row.values()):
                if datatype.startswith("json_"):
                    value = json.loads(value)
                    expected = dict if datatype == "json_object" else list
                    if not isinstance(value, expected) or (key in STRING_ARRAYS and
                            any(not isinstance(item, str) for item in value)):
                        raise ValueError(f"Invalid {key} at row {line} in {path.name}")
                record[key] = value
            yield record


@dataclass
class Snapshot:
    graph: Graph
    run_id: str

    def stored(self, row):
        properties = {
            key: canonical_json(value) if isinstance(value, (dict, list)) and key not in STRING_ARRAYS
            else value for key, value in row.items() if value != ""
        }
        return {**properties, "import_run_id": self.run_id}


def load_snapshot(directory, schema=None):
    schema = schema if schema is not None else load_schema()
    manifest = verify_manifest(directory, schema)
    graph = Graph(schema)
    for row in read_rows(directory / "nodes.csv", schema["node_properties"]):
        key = row["node_id"]
        if key in graph.nodes:
            raise ValueError(f"Duplicate node: {key}")
        graph.nodes[key] = row
        label = row["node_label"]
        if row["canonical_entity_id"]:
            graph.expected_canonical_ids.add(key)
        if label == "SourceObservation":
            graph.source_records.add(row["properties"]["observation"]["source_record_id"])
        if label in {"FailureEvent", "EngineeringLesson", "EngineeringClaim", "SourceDocument"}:
            graph.source_records.add(key)
        if label == "EngineeringClaim":
            graph.expected_claims[key] = row["verification_status"]
        if label == "ConflictFinding":
            graph.expected_conflicts.add(key)
    for file in IMPORT_ORDER[1:]:
        for row in read_rows(directory / file, schema["edge_properties"]):
            key = row["edge_id"]
            if key in graph.edges:
                raise ValueError(f"Duplicate edge: {key}")
            if row["partition"] != file.removesuffix("_edges.csv"):
                raise ValueError(f"Wrong partition in {file}: {key}")
            graph.edges[key] = row
    report = validate(graph)
    if report["errors"]:
        raise ValueError("Graph validation failed: " + "; ".join(report["errors"]))
    run_id = hashlib.sha256(canonical_json({"manifest": manifest, "schema": schema}).encode()).hexdigest()
    return Snapshot(graph, run_id)


def database_rows(tx):
    nodes = tx.run("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props").data()
    edges = tx.run("MATCH (a)-[r]->(b) RETURN type(r) AS kind, a[$identity] AS source, "
                   "b[$identity] AS target, properties(r) AS props", identity="node_id").data()
    return nodes, edges


def compare(snapshot, actual, *, required=("nodes", "factual", "derived", "candidate")):
    expected_nodes, expected_edges = snapshot.graph.nodes, snapshot.graph.edges
    nodes, edges = actual
    findings = {}
    for name, rows, expected, key in (("nodes", nodes, expected_nodes, "node_id"),
                                       ("relationships", edges, expected_edges, "edge_id")):
        found, duplicates, mismatched, unexpected = set(), [], [], []
        for entry in rows:
            prop = entry["props"]
            identifier = prop.get(key)
            if identifier in found:
                duplicates.append(identifier)
            found.add(identifier)
            if identifier not in expected:
                unexpected.append(identifier)
                continue
            row = expected[identifier]
            shape = (sorted(entry["labels"]) == sorted([LABEL, row["node_label"]]) if name == "nodes" else
                     (entry["kind"], entry["source"], entry["target"]) ==
                     (row["relationship_type"], row["source_node_id"], row["target_node_id"]))
            if not shape or canonical_json(prop) != canonical_json(snapshot.stored(row)):
                mismatched.append(identifier)
        missing = sorted(identifier for identifier, row in expected.items() if identifier not in found
                         and ("nodes" if name == "nodes" else row["partition"]) in required)
        findings[name] = dict(missing=missing, unexpected=unexpected, mismatched=mismatched, duplicates=duplicates)
    node_props = [record["props"] for record in nodes]
    edge_props = [record["props"] for record in edges]
    return {
        "status": "failed" if any(any(group.values()) for group in findings.values()) else "passed",
        "run_id": snapshot.run_id, "node_count": len(nodes), "relationship_count": len(edges),
        "findings": findings,
        "node_labels": dict(Counter(p.get("node_label", "") for p in node_props)),
        "relationship_types": dict(Counter(r["kind"] for r in edges)),
        "partitions": dict(Counter(p.get("partition", "") for p in edge_props)),
        "canonical_entities": sum("canonical_entity_id" in p for p in node_props),
        "claim_statuses": dict(Counter(p.get("verification_status", "") for p in node_props
                                      if p.get("node_label") == "EngineeringClaim")),
        "conflicts": sum(p.get("node_label") == "ConflictFinding" for p in node_props),
        "evidence_references": sum(len(p["evidence_ids"]) for p in edge_props if isinstance(p.get("evidence_ids"), list)),
        "source_record_references": sum(len(p["source_record_ids"]) for p in edge_props
                                        if isinstance(p.get("source_record_ids"), list)),
    }


def verify(connection, snapshot):
    return compare(snapshot, connection.execute_read(database_rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--report", type=Path, default=DEFAULT_VALIDATION)
    args = parser.parse_args()
    try:
        snapshot = load_snapshot(args.input_dir)
        with Neo4jConnection(local_config(args.env_file)) as connection:
            report = verify(connection, snapshot)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.report, report)
    except (ConfigError, DatabaseError) as exc:
        details, code = failure(exc)
        parser.exit(code, details["message"] + "\n")
    except (ValueError, OSError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Validation failed: {exc}\n")
    print(json.dumps(report, indent=2))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
