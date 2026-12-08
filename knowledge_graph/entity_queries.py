"""Static Cypher for the graph query service."""

from .query_policy import trusted_edge, trusted_node

BY_ID = f"""
MATCH (n:AstraKG {{canonical_entity_id: $term}})
WHERE {trusted_node('n')} AND ($label IS NULL OR n.node_label = $label)
RETURN properties(n) AS node ORDER BY n.node_id LIMIT $cap
"""
BY_NAME = f"""
MATCH (n:AstraKG)
WHERE {trusted_node('n')} AND n.canonical_entity_id IS NOT NULL
AND ($label IS NULL OR n.node_label = $label)
AND CASE $mode
    WHEN 'exact' THEN n.name = $term
    WHEN 'insensitive' THEN toLower(n.name) = toLower($term)
    ELSE toLower(n.name) CONTAINS toLower($term)
END
RETURN properties(n) AS node
ORDER BY CASE WHEN n.name = $term THEN 0
              WHEN toLower(n.name) = toLower($term) THEN 1
              WHEN toLower(n.name) STARTS WITH toLower($term) THEN 3 ELSE 4 END,
         toLower(n.name), n.node_id LIMIT $cap
"""
WITH_ALIASES = f"""
MATCH (n:AstraKG)
WHERE {trusted_node('n')} AND n.canonical_entity_id IS NOT NULL
AND ($label IS NULL OR n.node_label = $label)
AND n.properties CONTAINS '"aliases":[' AND NOT n.properties CONTAINS '"aliases":[]'
RETURN properties(n) AS node ORDER BY n.node_id LIMIT $cap
"""
DIRECTIONS = {"incoming": "<-[r]-", "outgoing": "-[r]->", "both": "-[r]-"}
ADJACENCY = {direction: f"""
UNWIND $frontier AS id
CALL (id) {{
    MATCH (a:AstraKG {{node_id: id}}){pattern}(b:AstraKG)
    WHERE {trusted_node('a')} AND {trusted_node('b')} AND {trusted_edge('r')}
      AND ($types = [] OR type(r) IN $types)
      AND ($labels = [] OR b.node_label IN $labels)
    RETURN properties(b) AS node, properties(r) AS edge ORDER BY r.edge_id LIMIT $fanout
}}
RETURN id, node, edge ORDER BY id, edge.edge_id LIMIT $cap
""" for direction, pattern in DIRECTIONS.items()}
OBSERVATIONS = f"""
MATCH (n:AstraKG {{node_id:$id}})-[r:HAS_OBSERVATION]->(o:AstraKG:SourceObservation)
WHERE {trusted_node('n')} AND {trusted_node('o')} AND {trusted_edge('r')}
RETURN o.node_id AS id, o.properties AS payload ORDER BY id LIMIT $cap
"""
CONFLICT_COUNT = """
MATCH (f:AstraKG:ConflictFinding)
WHERE f.verification_status = 'unresolved' AND f.properties CONTAINS $marker
RETURN count(f) AS count
"""
FAILURES = f"""
MATCH (m:AstraKG)-[r:EXPERIENCED_FAILURE]->(f:AstraKG:FailureEvent)
WHERE {trusted_node('m')} AND {trusted_node('f')} AND {trusted_edge('r')}
  AND ($mission IS NULL OR m.node_id = $mission)
  AND ($subsystem IS NULL OR EXISTS {{
    MATCH (f)-[a:AFFECTS_SUBSYSTEM]->(s:AstraKG:Subsystem)
    WHERE {trusted_edge('a')} AND s.node_id = $subsystem
  }})
RETURN properties(m) AS mission, properties(f) AS failure, properties(r) AS edge
ORDER BY toLower(m.name), m.node_id, f.node_id, r.edge_id LIMIT $cap
"""
SUBSYSTEM = """
MATCH (s:AstraKG:Subsystem)
WHERE s.node_id = $term OR toLower(s.name) = toLower($term)
RETURN properties(s) AS node ORDER BY s.node_id LIMIT $cap
"""
DERIVED_LESSONS = """
MATCH (f:AstraKG:FailureEvent)-[d:HAS_LESSON]->(l:AstraKG:EngineeringLesson)
WHERE f.node_id IN $ids AND d.partition = 'derived'
RETURN properties(f) AS failure, properties(d) AS edge, properties(l) AS lesson
ORDER BY f.node_id, d.edge_id LIMIT $cap
"""

VERIFICATION_TASKS = """
MATCH (l:AstraKG:EngineeringLesson)-[r:REQUIRES_VERIFICATION]->(v:AstraKG:VerificationActivity)
WHERE l.node_id IN $ids AND r.partition = 'derived'
RETURN l.node_id AS lesson_id, properties(r) AS edge, properties(v) AS task
ORDER BY lesson_id, r.edge_id LIMIT $cap
"""


ENTITY_CATALOG = f"""
MATCH (n:AstraKG)
WHERE {trusted_node('n')} AND (n.canonical_entity_id IS NOT NULL OR n:Subsystem)
RETURN properties(n) AS node ORDER BY n.node_id LIMIT $cap
"""

DASHBOARD_NODES = """
MATCH (n:AstraKG)
RETURN n.node_label AS label,
       CASE WHEN n:EngineeringClaim THEN n.verification_status ELSE null END AS claim_status,
       CASE WHEN n:ConflictFinding THEN n.verification_status ELSE null END AS conflict_status,
       count(*) AS count
ORDER BY label, claim_status, conflict_status
"""
DASHBOARD_EDGES = """
MATCH (:AstraKG)-[r]->(:AstraKG)
RETURN r.partition AS partition, count(*) AS count ORDER BY partition
"""
