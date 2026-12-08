"""Command-line access to the read-only graph query service."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path

from .config import ConfigError, ENV_FILE, load_config
from .connection import DatabaseError, Neo4jConnection
from .health_check import failure
from .query_service import QueryService, SEARCH_MODES
from .entity_queries import DIRECTIONS


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=ENV_FILE, type=Path)
    parser.add_argument("--timeout", default=5, type=int)
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("search")
    search.add_argument("term")
    search.add_argument("--mode", choices=SEARCH_MODES, default="partial")
    search.add_argument("--entity-type")
    search.add_argument("--limit", type=int, default=20)
    sub.add_parser("profile").add_argument("entity")
    for command in ("neighbours", "path"):
        child = sub.add_parser(command)
        if command == "path":
            child.add_argument("start")
            child.add_argument("target")
            child.add_argument("--include-coverage", action="store_true")
        else:
            child.add_argument("entity")
            child.add_argument("--node-label", dest="node_labels", action="append", default=[])
        child.add_argument("--depth", type=int, default=3 if command == "path" else 1)
        child.add_argument("--limit", type=int, default=3 if command == "path" else 20)
        child.add_argument("--direction", choices=DIRECTIONS, default="both")
        child.add_argument("--relationship-type", dest="relationship_types", action="append", default=[])
    sub.add_parser("compare").add_argument("entities", nargs="+")
    failures = sub.add_parser("failures")
    failures.add_argument("entity", nargs="?")
    failures.add_argument("--subsystem")
    failures.add_argument("--limit", type=int, default=20)
    failures.add_argument("--include-derived", action="store_true")
    for command in ("evidence", "provenance", "conflicts"):
        child = sub.add_parser(command)
        child.add_argument("identifier")
        child.add_argument("--kind", choices=("node", "relationship", "claim"), default="node")
        child.add_argument("--limit", type=int, default=20)
    arguments = vars(parser.parse_args(argv))
    command, env_file, timeout = (arguments.pop(key) for key in ("command", "env_file", "timeout"))
    try:
        with Neo4jConnection(load_config(env_file)) as connection:
            result = getattr(QueryService(connection, timeout=timeout), command)(**arguments)
        print(json.dumps(asdict(result), ensure_ascii=True, indent=2))
        return 0
    except (DatabaseError, ConfigError) as error:
        report, code = failure(error)
    except ValueError as error:
        report, code = {"status": "invalid_request", "message": str(error)}, 2
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
