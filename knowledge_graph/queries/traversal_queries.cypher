// Set :param entity_id => 'astra-fixture'
MATCH p=(a:AstraKG {canonical_entity_id:$entity_id})-[r]-(b:AstraKG)
WHERE r.partition = 'factual' AND NOT a:EngineeringClaim AND NOT b:EngineeringClaim
RETURN p ORDER BY r.edge_id LIMIT 15;

// Set :param target_id => 'astra-fixture-other'
// Fixed two-hop visualization of individually filtered edges. The service performs bounded path discovery.
MATCH p=(a:AstraKG {canonical_entity_id:$entity_id})-[r]-(b:AstraKG)-[s]-(c:AstraKG {canonical_entity_id:$target_id})
WHERE r.partition = 'factual' AND s.partition = 'factual'
  AND all(n IN nodes(p) WHERE n:AstraKG AND NOT n:EngineeringClaim)
  AND a <> b AND b <> c AND a <> c
RETURN p ORDER BY r.edge_id, s.edge_id LIMIT 15;
