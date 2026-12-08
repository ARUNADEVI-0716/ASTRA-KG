// Set parameters in Neo4j Browser first: :param term => 'Example Survey'
MATCH (n:AstraKG)
WHERE n.canonical_entity_id IS NOT NULL AND NOT n:EngineeringClaim
  AND toLower(n.name) CONTAINS toLower($term)
RETURN n.canonical_entity_id AS id, n.name AS name, n.node_label AS entity_type
ORDER BY CASE WHEN toLower(n.name) = toLower($term) THEN 0 ELSE 1 END, toLower(n.name), id
LIMIT 15;

// Set :param entity_id => 'astra-fixture'
MATCH (n:AstraKG {canonical_entity_id: $entity_id})-[r:HAS_OBSERVATION]->(o:AstraKG:SourceObservation)
WHERE r.partition = 'factual' AND NOT n:EngineeringClaim
RETURN n.name, o.node_id, o.source_ids
ORDER BY o.node_id LIMIT 15;
