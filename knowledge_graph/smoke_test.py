"""Explicit opt-in, local-only synthetic transaction smoke test."""

from uuid import uuid4

from .config import ConfigError, load_config
from .connection import DatabaseError, Neo4jConnection
from .health_check import arguments, check_connection, failure, output

CREATE = """
CREATE (a:AstraKgConnectivitySmoke {run_id: $run_id, side: $left}),
       (b:AstraKgConnectivitySmoke {run_id: $run_id, side: $right}),
       (a)-[:ASTRA_KG_CONNECTIVITY_SMOKE {run_id: $run_id}]->(b)
RETURN elementId(a) AS a_id, elementId(b) AS b_id
"""
MATCH = """
MATCH (a:AstraKgConnectivitySmoke)-[r:ASTRA_KG_CONNECTIVITY_SMOKE]->(b:AstraKgConnectivitySmoke)
WHERE elementId(a) = $a_id AND elementId(b) = $b_id
  AND a.run_id = $run_id AND b.run_id = $run_id AND r.run_id = $run_id
"""
READ = MATCH + "RETURN a.side AS left, b.side AS right"
DELETE = MATCH + "DELETE r, a, b RETURN count(*) AS removed"
CHECK = """
MATCH (n:AstraKgConnectivitySmoke {run_id: $run_id})
WHERE elementId(n) IN [$a_id, $b_id]
RETURN count(n) AS remaining
"""


def exercise(tx, run_id):
    pair = tx.run(CREATE, run_id=run_id, left="left", right="right").single(strict=True)
    params = {"run_id": run_id, "a_id": pair["a_id"], "b_id": pair["b_id"]}
    observed = tx.run(READ, **params).single(strict=True)
    if (observed["left"], observed["right"]) != ("left", "right"):
        raise DatabaseError("operation_failed", "Synthetic nodes or their relationship could not be read back.")
    deleted = tx.run(DELETE, **params).single(strict=True)
    remaining = tx.run(CHECK, **params).single(strict=True)
    if deleted["removed"] != 1 or remaining["remaining"] != 0:
        raise DatabaseError("operation_failed", "Synthetic cleanup could not be verified. Transaction rolled back.")


def main(argv=None):
    parser = arguments(__doc__)
    parser.add_argument("--run", action="store_true", help="Opt in to a scoped synthetic write on a loopback database")
    args = parser.parse_args(argv)
    if not args.run:
        return output({"health_check": {"status": "not_run"},
                       "smoke_test": {"status": "not_run", "message": "Pass --run to opt in."}}, args.report, 0)
    health = {"status": "not_run"}
    smoke = {"status": "not_run"}
    code = 0
    try:
        config = load_config(args.env_file)
        if not config.is_local or config.database.lower() == "system":
            raise ConfigError("The smoke test requires a direct loopback Bolt URI and a user database.")
        with Neo4jConnection(config) as connection:
            health = check_connection(connection)
            smoke = {"status": "failed"}
            connection.execute_write(exercise, uuid4().hex)
        smoke = {"status": "passed", "created_nodes": 2, "created_relationships": 1,
                 "cleanup_verified": True}
    except (ConfigError, DatabaseError) as error:
        details, code = failure(error)
        if health["status"] == "passed":
            smoke = details
        else:
            health = details
    return output({"health_check": health, "smoke_test": smoke}, args.report, code)


if __name__ == "__main__":
    raise SystemExit(main())
