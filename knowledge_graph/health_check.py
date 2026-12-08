"""Read-only Neo4j health check and optional local JSON report."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from pipeline.collectors._common import write_json
from .config import ConfigError, ENV_FILE, load_config
from .connection import DatabaseError, Neo4jConnection

ROOT = ENV_FILE.parent
DEFAULT_REPORT = ROOT / "data/evaluation/neo4j_connectivity_report.json"
EXIT_CODES = {"configuration": 2, "driver_missing": 3, "authentication": 4,
              "unavailable": 5, "timeout": 6, "database_not_found": 7, "operation_failed": 8}


def _probe(tx):
    result = tx.run("RETURN $expected AS health_check", expected=1)
    record = result.single(strict=True)
    if record["health_check"] != 1:
        raise DatabaseError("operation_failed", "Neo4j returned an unexpected health-check result.")
    summary = result.consume()
    return {"server_agent": summary.server.agent, "database": summary.database}


def check_connection(connection):
    started = perf_counter()
    connection.verify_connectivity()
    connect_ms = round((perf_counter() - started) * 1000, 2)
    started = perf_counter()
    details = connection.execute_read(_probe)
    if details["database"] != connection.config.database.lower():
        raise DatabaseError("database_not_found", "The query ran against an unexpected database. Check NEO4J_DATABASE.")
    product, _, version = details["server_agent"].partition("/")
    if product != "Neo4j" or not version:
        raise DatabaseError("operation_failed", "The server did not report a Neo4j version.")
    return {"status": "passed", **details, "server_version": version,
            "connectivity_latency_ms": connect_ms, "query_latency_ms": round((perf_counter() - started) * 1000, 2)}


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--env-file", type=Path, default=ENV_FILE)
    parser.add_argument("--report", nargs="?", const=DEFAULT_REPORT, type=Path,
                        help="Write a local JSON report, optionally to a custom path")
    return parser


def failure(error):
    category = "configuration" if isinstance(error, ConfigError) else error.category
    return {"status": "failed", "category": category, "message": str(error)}, EXIT_CODES[category]


def output(report, path, code):
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, report)
        except OSError:
            print("Could not write the Neo4j report to the requested path.")
            return 8
    print(json.dumps(report, indent=2))
    return code


def main(argv=None):
    args = arguments(__doc__).parse_args(argv)
    code = 0
    try:
        with Neo4jConnection(load_config(args.env_file)) as connection:
            health = check_connection(connection)
    except (ConfigError, DatabaseError) as error:
        health, code = failure(error)
    return output({"health_check": health, "smoke_test": {"status": "not_run"}}, args.report, code)


if __name__ == "__main__":
    raise SystemExit(main())
