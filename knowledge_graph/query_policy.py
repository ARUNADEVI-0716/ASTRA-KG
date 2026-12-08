"""Shared trust policy for read-only graph queries."""


def trusted_node(alias):
    return f"{alias}:AstraKG AND NOT {alias}:EngineeringClaim"


def trusted_edge(alias):
    return f"{alias}.partition = 'factual'"


TRUSTED_PATH_PREDICATE = (
    f"all(r IN relationships(p) WHERE {trusted_edge('r')}) "
    f"AND all(n IN nodes(p) WHERE {trusted_node('n')})"
)
