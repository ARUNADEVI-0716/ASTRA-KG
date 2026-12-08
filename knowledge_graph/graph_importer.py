"""Import a manifest-verified snapshot into an empty or matching local database."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
from time import perf_counter

from pipeline.collectors._common import ROOT, write_json
from .config import ConfigError, ENV_FILE
from .connection import DatabaseError, Neo4jConnection
from .health_check import failure
from .import_validator import DEFAULT_INPUT, DEFAULT_VALIDATION, compare, database_rows, load_snapshot
from .schema_manager import LABEL, initialize, inventory, local_config, token

DEFAULT_REPORT = ROOT / "data/evaluation/neo4j_import_report.json"


def node_query(label, schema):
    label = token(label, schema["node_labels"])
    return (f"UNWIND $rows AS row MERGE (n:{LABEL}:{label} {{node_id: row.node_id}}) "
            "ON CREATE SET n = row RETURN count(n) AS processed")


def edge_query(kind, schema):
    kind = token(kind, schema["relationships"])
    return (f"UNWIND $rows AS row MATCH (a:{LABEL} {{node_id: row.source_node_id}}) "
            f"MATCH (b:{LABEL} {{node_id: row.target_node_id}}) "
            f"MERGE (a)-[r:{kind} {{edge_id: row.edge_id}}]->(b) "
            "ON CREATE SET r = row RETURN count(r) AS processed")


def write_batch(tx, query, batch, nodes):
    result = tx.run(query, rows=batch)
    if result.single(strict=True)["processed"] != len(batch):
        # Raising inside the transaction rolls back the entire batch.
        raise DatabaseError("operation_failed", "Import batch did not resolve every record; batch rolled back.")
    counters = result.consume().counters
    return counters.nodes_created if nodes else counters.relationships_created


def stages(snapshot):
    schema = snapshot.graph.schema
    yield "nodes", snapshot.graph.nodes.values(), "node_label", lambda label: node_query(label, schema)
    for partition in ("factual", "derived", "candidate"):
        rows = (edge for edge in snapshot.graph.edges.values() if edge["partition"] == partition)
        yield partition, rows, "relationship_type", lambda kind: edge_query(kind, schema)


def import_graph(connection, snapshot, batch_size, report):
    if not 1 <= batch_size <= 250:
        raise ValueError("Batch size must be between 1 and 250")
    started = perf_counter()
    before = compare(snapshot, connection.execute_read(database_rows), required=())
    report.update(run_id=snapshot.run_id, batch_size=batch_size, stages={}, preflight=before)
    if before["status"] != "passed":
        raise ValueError("Unexpected database content; import stopped before schema or graph changes")
    report["schema_before"] = connection.execute_read(inventory)
    report["schema_after"] = initialize(connection, snapshot.graph.schema)
    completed = []
    for stage, rows, group_key, query_for in stages(snapshot):
        metrics = dict(processed=0, created=0, matched=0, batches=0, failed_records=0)
        report["stages"][stage] = metrics
        groups = defaultdict(list)
        for row in rows:
            groups[row[group_key]].append(snapshot.stored(row))
        for key, entries in sorted(groups.items()):
            query = query_for(key)
            for start in range(0, len(entries), batch_size):
                batch = entries[start:start + batch_size]
                try:
                    created = connection.execute_write(write_batch, query, batch, stage == "nodes")
                except DatabaseError:
                    metrics["failed_records"] += len(batch)
                    raise
                metrics["processed"] += len(batch)
                metrics["created"] += created
                metrics["matched"] += len(batch) - created
                metrics["batches"] += 1
        completed.append(stage)
        checkpoint = compare(snapshot, connection.execute_read(database_rows), required=completed)
        metrics["verified"] = checkpoint["status"] == "passed"
        if not metrics["verified"]:
            report["failed_checkpoint"] = checkpoint
            raise ValueError(f"Database contents did not match the snapshot after stage {stage}")
    report["duration_seconds"] = round(perf_counter() - started, 3)
    report["status"] = "passed"
    return checkpoint


def persist(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--report", type=Path,
                        help="Write the import report; dry runs write only when a path is supplied")
    parser.add_argument("--validation-report", type=Path, default=DEFAULT_VALIDATION)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--dry-run", action="store_true", help="Validate files without opening a database connection")
    parser.add_argument("--repeat", action="store_true", help="Import twice and require the second pass to create nothing")
    args = parser.parse_args()
    report = {"status": "failed", "validation_errors": []}
    exit_code = 1
    try:
        snapshot = load_snapshot(args.input_dir)
        if args.dry_run:
            report.update(status="passed", dry_run=True, run_id=snapshot.run_id,
                          nodes=len(snapshot.graph.nodes), relationships=len(snapshot.graph.edges))
        else:
            with Neo4jConnection(local_config(args.env_file)) as connection:
                first = import_graph(connection, snapshot, args.batch_size, report)
                if args.repeat:
                    second = {}
                    report["repeat"] = second
                    verified = import_graph(connection, snapshot, args.batch_size, second)
                    if (first != verified or any(stage["created"] for stage in second["stages"].values())
                            or second["schema_after"]["created_indexes"] or second["schema_after"]["created_constraints"]):
                        raise ValueError("Idempotency verification failed")
                    report["idempotency_verified"] = True
                persist(args.validation_report, first)
        exit_code = 0
    except (ConfigError, DatabaseError) as exc:
        error, exit_code = failure(exc)
        report["validation_errors"].append(error["message"])
    except (ValueError, OSError, KeyError, csv.Error) as exc:
        report["validation_errors"].append(str(exc))
    if exit_code:
        report["status"] = "failed"
    if args.report is not None or not args.dry_run:
        persist(args.report or DEFAULT_REPORT, report)
    summary = {k: v for k, v in report.items() if k not in {"schema_before", "schema_after", "repeat"}}
    if report.get("repeat", {}).get("stages"):
        summary["repeat_stages"] = report["repeat"]["stages"]
    print(json.dumps(summary, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
