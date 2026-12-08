"""Trusted graph pattern policy for read-only queries."""

# Use after a MATCH that binds p to a path over AstraKG nodes.
TRUSTED_PATH_PREDICATE = (
    "all(r IN relationships(p) WHERE r.partition = 'factual') "
    "AND all(n IN nodes(p) WHERE n:AstraKG AND NOT n:EngineeringClaim)"
)
