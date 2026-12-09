"""Import only this repository's fictional demo into a separately approved Aura instance."""

import argparse
from pathlib import Path
import re
from urllib.parse import urlsplit

from knowledge_graph.config import load_config
from knowledge_graph.connection import Neo4jConnection
from knowledge_graph.graph_importer import import_graph
from knowledge_graph.import_validator import load_snapshot
from .demo_graph import OUTPUT, build_demo


def verified_demo(directory):
    snapshot = load_snapshot(directory)
    demo = build_demo()
    if snapshot.graph.nodes != demo.nodes or snapshot.graph.edges != demo.edges:
        raise ValueError("Export differs from the original fictional demo.")
    return snapshot


def aura_config(path):
    config = load_config(path, environment={})
    parsed = urlsplit(config.uri)
    if (parsed.scheme != "neo4j+s"
            or not re.fullmatch(r"[a-z0-9-]+\.databases\.neo4j\.io", parsed.hostname or "")
            or config.database.casefold() == "system"):
        raise ValueError("Use the secure driver URI for a separately approved AuraDB demo instance.")
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=OUTPUT)
    parser.add_argument("--apply-aura", action="store_true", help="Opt in to uploading only the verified fictional demo.")
    parser.add_argument("--env-file", type=Path, help="Dedicated Aura demo configuration file.")
    args = parser.parse_args()
    snapshot = verified_demo(args.input_dir)
    if args.apply_aura:
        if args.env_file is None or args.env_file.resolve() == Path(".env").resolve():
            parser.error("Supply a separate demo configuration using --env-file.")
        with Neo4jConnection(aura_config(args.env_file)) as connection:
            import_graph(connection,snapshot,100,{})
        print("Fictional demo imported and verified.")
    else:
        print(f"Offline verification passed: {len(snapshot.graph.nodes)} nodes, "
              f"{len(snapshot.graph.edges)} relationships. No connection opened.")


if __name__ == "__main__":
    main()
