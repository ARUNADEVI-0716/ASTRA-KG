// Overall counts
MATCH (n:AstraKG)
RETURN count(n) AS nodes;
MATCH (:AstraKG)-[r]->(:AstraKG)
RETURN count(r) AS relationships;

// Distributions
MATCH (n:AstraKG)
RETURN n.node_label AS label, count(*) AS count ORDER BY label;
MATCH (:AstraKG)-[r]->(:AstraKG)
RETURN type(r) AS relationship_type, count(*) AS count ORDER BY relationship_type;
MATCH (:AstraKG)-[r]->(:AstraKG)
RETURN r.partition AS partition, count(*) AS count ORDER BY partition;

// Launch paths and distinct numbered missions
MATCH (m:AstraKG:Mission)-[r:LAUNCHED_BY]->(v:AstraKG:LaunchVehicle)
WHERE r.partition = 'factual'
RETURN m.name AS mission, v.name AS vehicle ORDER BY mission, vehicle LIMIT 12;
MATCH (m:AstraKG:Mission)
WHERE m.name IN ['Example Orbiter 2','Example Orbiter 3']
RETURN m.name AS mission, m.node_id AS id ORDER BY mission;
MATCH (m:AstraKG:Mission)-[r:ASSOCIATED_WITH_LAUNCH]->(l:AstraKG:LaunchEvent)
WHERE r.partition = 'factual' AND m.name = 'Example Solar Probe'
RETURN m.name AS mission, l.name AS launch ORDER BY launch LIMIT 10;

// Failure and documented cause
MATCH (m:AstraKG)-[f:EXPERIENCED_FAILURE]->(e:AstraKG:FailureEvent)-[c:CAUSED_BY]->(cause:AstraKG:FailureCause)
WHERE f.partition = 'factual' AND c.partition = 'factual'
RETURN m.name AS mission, e.node_id AS failure, cause.node_id AS cause ORDER BY mission LIMIT 10;

// Explicit review and derived paths
MATCH (c:AstraKG:EngineeringClaim)-[r:SUPPORTED_BY]->(e:AstraKG:EvidenceSpan)
WHERE r.partition = 'candidate'
RETURN c.verification_status AS status, count(e) AS spans ORDER BY status;
MATCH (f:AstraKG:ConflictFinding)
WHERE f.verification_status = 'unresolved'
RETURN count(f) AS unresolved_findings;
MATCH (f:AstraKG:FailureEvent)-[r:HAS_LESSON]->(l:AstraKG:EngineeringLesson)-[v:REQUIRES_VERIFICATION]->(a:AstraKG:VerificationActivity)
WHERE r.partition = 'derived' AND v.partition = 'derived'
RETURN f.node_id AS failure, l.node_id AS lesson, a.node_id AS activity, r.partition AS partition
ORDER BY failure, lesson LIMIT 10;
