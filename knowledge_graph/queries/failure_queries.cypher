// Set :param mission_id => 'astra-fixture'
MATCH p=(m:AstraKG:Mission {canonical_entity_id:$mission_id})-[r:EXPERIENCED_FAILURE]->(f:AstraKG:FailureEvent)
WHERE r.partition = 'factual'
RETURN p ORDER BY f.node_id LIMIT 10;

// Explicit opt-in view of derived lesson relationships. Set :param failure_id => 'fixture-failure'
MATCH p=(f:AstraKG:FailureEvent {node_id:$failure_id})-[r:HAS_LESSON]->(l:AstraKG:EngineeringLesson)
WHERE r.partition = 'derived'
RETURN p ORDER BY l.node_id LIMIT 10;
