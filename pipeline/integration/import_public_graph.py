"""Validate the release graph offline, or stage it explicitly in a separate AuraDB."""

import argparse
from pathlib import Path
import re
from urllib.parse import urlsplit

from knowledge_graph.connection import Neo4jConnection
from knowledge_graph.graph_importer import import_graph
from knowledge_graph.import_validator import database_rows, load_snapshot, verify

from .import_demo import aura_config

OUTPUT = Path("data/public_graph")
RELEASE_ID = "883510c90b20d36edc1ed5d7fca9e18ff34e9dfdf0f35198b6ab8b553c3a0763"


def verified_release(directory):
    snapshot = load_snapshot(directory)
    if snapshot.run_id != RELEASE_ID:
        raise ValueError("Snapshot differs from the reviewed M10 release.")
    return snapshot


def staging_config(env_file, expected_host):
    if not re.fullmatch(r"[a-z0-9-]+\.databases\.neo4j\.io", expected_host or ""):
        raise ValueError("Supply the exact hostname from the separate AuraDB instance.")
    if env_file.name != ".env.aura-m10":
        raise ValueError("Use a dedicated ignored .env.aura-m10 file.")
    config = aura_config(env_file)
    if urlsplit(config.uri).hostname != expected_host:
        raise ValueError("Configuration does not match the approved AuraDB hostname.")
    return config


def stage(connection, snapshot):
    if any(connection.execute_read(database_rows)):
        if verify(connection, snapshot)["status"] != "passed":
            raise ValueError("Staging requires an empty database or the exact existing M10 release.")
        return "Already staged; no writes performed."
    import_graph(connection, snapshot, 100, {})
    return "M10 imported and verified."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=OUTPUT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply-aura", action="store_true")
    mode.add_argument("--verify-aura", action="store_true")
    parser.add_argument("--env-file", type=Path, default=Path(".env.aura-m10"))
    parser.add_argument("--expected-host")
    args = parser.parse_args()
    try:
        snapshot = verified_release(args.input_dir)
        if args.apply_aura or args.verify_aura:
            with Neo4jConnection(staging_config(args.env_file, args.expected_host)) as connection:
                if args.apply_aura:
                    print(stage(connection, snapshot))
                elif verify(connection, snapshot)["status"] == "passed":
                    print("Read-only verification matched the exact M10 release.")
                else:
                    parser.error("Database contents do not match the M10 release.")
        print(f"{len(snapshot.graph.nodes)} nodes, {len(snapshot.graph.edges)} relationships.")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
