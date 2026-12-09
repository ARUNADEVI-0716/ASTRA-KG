"""Initialize and verify the ASTRA-KG schema on Neo4j Community."""

import argparse
import json
import re

from pipeline.integration.graph_schema import load_schema
from .config import ConfigError, ENV_FILE, load_config
from .connection import DatabaseError, Neo4jConnection
from .health_check import failure

LABEL = "AstraKG"
LOOKUPS = ("canonical_entity_id", "name", "verification_status")


def token(value, allowed):
    if value not in allowed or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
        raise ValueError("Identifier is outside the ASTRA-KG schema allowlist")
    return value


def definitions(schema):
    yield "astrakg_node_id", ("UNIQUENESS", "NODE", LABEL, "node_id"), (
        f"CREATE CONSTRAINT astrakg_node_id IF NOT EXISTS FOR (n:{LABEL}) REQUIRE n.node_id IS UNIQUE")
    for kind in sorted(schema["relationships"]):
        token(kind, schema["relationships"])
        name = "astrakg_edge_" + kind.lower()
        yield name, ("RELATIONSHIP_UNIQUENESS", "RELATIONSHIP", kind, "edge_id"), (
            f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR ()-[r:{kind}]-() REQUIRE r.edge_id IS UNIQUE")
    for prop in LOOKUPS:
        name = "astrakg_" + prop
        yield name, ("RANGE", "NODE", LABEL, prop), (
            f"CREATE INDEX {name} IF NOT EXISTS FOR (n:{LABEL}) ON (n.{prop})")


def inventory(tx):
    constraints = tx.run("SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties").data()
    indexes = tx.run("SHOW INDEXES YIELD name, type, entityType, labelsOrTypes, properties, state").data()
    return {"constraints": constraints, "indexes": indexes}


def signature(row):
    labels = row.get("labelsOrTypes") or []
    props = row.get("properties") or []
    kind = {
        "NODE_PROPERTY_UNIQUENESS": "UNIQUENESS",
        "RELATIONSHIP_PROPERTY_UNIQUENESS": "RELATIONSHIP_UNIQUENESS",
    }.get(row["type"], row["type"])
    return (kind, row["entityType"], *labels, *props)


def initialize(connection, schema):
    planned = list(definitions(schema))
    before = connection.execute_read(inventory)
    for name, expected, _ in planned:
        for row in before["constraints"] + before["indexes"]:
            if row["name"] == name and signature(row) != expected:
                # A same-named backing index has the RANGE type on Neo4j.
                if not any(item["name"] == name and signature(item) == expected for item in before["constraints"]):
                    raise ValueError(f"Existing unrelated schema object uses reserved name: {name}")
    for _, _, query in planned:
        connection.execute_write(lambda tx, statement: tx.run(statement).consume(), query)
    connection.execute_read(lambda tx: tx.run("CALL db.awaitIndexes($seconds)", seconds=30).consume())
    after = connection.execute_read(inventory)
    for name, expected, _ in planned:
        collection = after["indexes" if expected[0] == "RANGE" else "constraints"]
        if not any(row["name"] == name and signature(row) == expected for row in collection):
            raise ValueError(f"Neo4j did not create the expected schema object: {name}")
        if not any(row["name"] == name and row["state"] == "ONLINE" for row in after["indexes"]):
            raise ValueError(f"Backing index is not online: {name}")
    after["created_constraints"] = sorted(set(row["name"] for row in after["constraints"]) -
                                          set(row["name"] for row in before["constraints"]))
    after["created_indexes"] = sorted(set(row["name"] for row in after["indexes"]) -
                                      set(row["name"] for row in before["indexes"]))
    return after


def local_config(path):
    config = load_config(path)
    if not config.is_local or config.database.lower() == "system":
        raise ConfigError("Use a direct loopback Bolt URI and a user database for graph import.")
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=ENV_FILE, type=type(ENV_FILE))
    args = parser.parse_args()
    try:
        with Neo4jConnection(local_config(args.env_file)) as connection:
            report = initialize(connection, load_schema())
    except (ConfigError, DatabaseError) as exc:
        details, code = failure(exc)
        parser.exit(code, details["message"] + "\n")
    except ValueError as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
