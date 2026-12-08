"""Run the read-only mission intelligence service and print structured JSON."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path

from knowledge_graph.config import ConfigError, ENV_FILE
from knowledge_graph.connection import DatabaseError, Neo4jConnection
from knowledge_graph.health_check import failure
from knowledge_graph.query_service import QueryService
from knowledge_graph.schema_manager import local_config

from .mission_intelligence import MissionIntelligence


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=ENV_FILE, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("advise", "checklist", "temporal"):
        child = commands.add_parser(command)
        child.add_argument("entity")
        if command != "temporal":
            child.add_argument("--limit", default=8, type=int)
    commands.add_parser("technology").add_argument("entities", nargs="+")
    impact = commands.add_parser("impact")
    impact.add_argument("subsystem")
    impact.add_argument("--scenario", choices=("degradation", "unavailability"), default="degradation")
    uncertainty = commands.add_parser("uncertainty")
    uncertainty.add_argument("identifier")
    uncertainty.add_argument("--kind", choices=("node", "relationship", "claim"), default="node")
    args = vars(parser.parse_args(argv))
    command, env_file = args.pop("command"), args.pop("env_file")
    try:
        with Neo4jConnection(local_config(env_file)) as connection:
            result = getattr(MissionIntelligence(QueryService(connection)), command)(**args)
        output, code = asdict(result), 0
    except (ConfigError, DatabaseError) as error:
        output, code = failure(error)
    except ValueError as error:
        output, code = {"status": "invalid_request", "message": str(error)}, 2
    print(json.dumps(output, ensure_ascii=True, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
