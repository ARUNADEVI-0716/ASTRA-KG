"""Migrate between verified local graph snapshots in one reversible transaction."""

import argparse
from collections import defaultdict
from pathlib import Path
import shutil

from pipeline.collectors._common import ROOT, atomic_output, write_json
from pipeline.integration.graph_builder import build
from pipeline.integration.graph_exporter import IMPORT_ORDER, export
from .config import ENV_FILE
from .connection import Neo4jConnection
from .graph_evaluation import content_digest, schema_digest
from .import_validator import compare, database_rows, load_snapshot
from .schema_manager import LABEL, inventory, local_config, token


def require_match(snapshot, rows):
    result = compare(snapshot, rows)
    if result["status"] != "passed":
        raise ValueError("Database does not exactly match the expected manifest snapshot")
    return result


def replace_snapshot(tx, before, after, expected_schema):
    require_match(before, database_rows(tx))
    if schema_digest(inventory(tx)) != expected_schema:
        raise ValueError("Database schema changed after backup")
    old, new = before.graph, after.graph
    deleted_edges = sorted(old.edges.keys() - new.edges.keys())
    deleted_nodes = sorted(old.nodes.keys() - new.nodes.keys())
    tx.run("MATCH ()-[r]->() WHERE r.edge_id IN $ids DELETE r", ids=deleted_edges).consume()
    tx.run(f"MATCH (n:{LABEL}) WHERE n.node_id IN $ids DELETE n", ids=deleted_nodes).consume()

    groups = defaultdict(list)
    for row in new.nodes.values():
        groups[row["node_label"]].append(after.stored(row))
    schema = new.schema
    for label, rows in groups.items():
        label = token(label, schema["node_labels"])
        tx.run(f"UNWIND $rows AS row MERGE (n:{LABEL}:{label} {{node_id: row.node_id}}) "
               "SET n = row", rows=rows).consume()

    groups.clear()
    for row in new.edges.values():
        groups[row["relationship_type"]].append(after.stored(row))
    for kind, rows in groups.items():
        kind = token(kind, schema["relationships"])
        tx.run(f"UNWIND $rows AS row MATCH (a:{LABEL} {{node_id: row.source_node_id}}), "
               f"(b:{LABEL} {{node_id: row.target_node_id}}) "
               f"MERGE (a)-[r:{kind} {{edge_id: row.edge_id}}]->(b) SET r = row", rows=rows).consume()
    return require_match(after, database_rows(tx))


def publish(snapshot_dir, destination):
    for name in (*IMPORT_ORDER, "import_manifest.json"):
        with (snapshot_dir / name).open("rb") as source, atomic_output(destination / name, binary=True) as output:
            shutil.copyfileobj(source, output)
    load_snapshot(destination)


def migrate(connection, graph_dir, run, *, rollback=False, processed=None, review=None):
    if rollback:
        original, target = run / "after", run / "before"
    else:
        run.mkdir(parents=True)
        original, target = run / "before", run / "after"
        shutil.copytree(graph_dir, original)
        export(build(processed, review), target)
    before, after = load_snapshot(original), load_snapshot(target)
    if load_snapshot(graph_dir).run_id != before.run_id:
        raise ValueError("Current export differs from the expected source snapshot")
    rows = connection.execute_read(database_rows)
    old = require_match(before, rows)
    schema = connection.execute_read(inventory)
    schema_hash = schema_digest(schema)
    if not rollback:
        write_json(run / "database_backup.json", {"rows": rows, "schema": schema,
                   "content_sha256": content_digest(rows), "schema_sha256": schema_hash,
                   "run_id": before.run_id})

    result = connection.execute_write(replace_snapshot, before, after, schema_hash)
    try:
        publish(target, graph_dir)
        result = require_match(after, connection.execute_read(database_rows))
        if schema_digest(connection.execute_read(inventory)) != schema_hash:
            raise ValueError("Schema fingerprint differs after migration")
    except Exception:
        connection.execute_write(replace_snapshot, after, before, schema_hash)
        publish(original, graph_dir)
        raise
    write_json(run / ("rollback_result.json" if rollback else "migration_result.json"), {
        "before": old, "after": result, "schema_sha256": schema_hash,
        "new_nodes": sorted(after.graph.nodes.keys() - before.graph.nodes.keys()),
        "new_edges": sorted(after.graph.edges.keys() - before.graph.edges.keys()),
    })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    args = parser.parse_args()
    data = ROOT / "data"
    with Neo4jConnection(local_config(args.env_file)) as connection:
        result = migrate(connection, data / "processed/graph", args.run, rollback=args.rollback,
                         processed=data / "processed", review=data / "evaluation")
    print(f"Verified {result['node_count']} nodes and {result['relationship_count']} relationships.")


if __name__ == "__main__":
    main()
