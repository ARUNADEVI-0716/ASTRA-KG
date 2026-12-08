// Set :param mission_ids => ['astra-fixture','astra-fixture-other']
MATCH (m:AstraKG:Mission)-[r:LAUNCHED_BY]->(v:AstraKG:LaunchVehicle)
WHERE m.canonical_entity_id IN $mission_ids AND r.partition = 'factual'
RETURN DISTINCT m.name AS mission, v.name AS vehicle ORDER BY mission, vehicle LIMIT 20;
