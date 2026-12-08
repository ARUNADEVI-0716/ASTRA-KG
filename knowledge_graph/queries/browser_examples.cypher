// 1. Small factual mission overview
MATCH p=(m:AstraKG:Mission)-[]-(n:AstraKG)
WHERE all(r IN relationships(p) WHERE r.partition = 'factual')
  AND all(x IN nodes(p) WHERE x:AstraKG AND NOT x:EngineeringClaim)
RETURN p LIMIT 18;

// 2. Fictional numbered mission connections
MATCH p=(m:AstraKG:Mission)-[]-(n:AstraKG)
WHERE m.name IN ['Example Orbiter 2','Example Orbiter 3']
  AND all(r IN relationships(p) WHERE r.partition = 'factual')
  AND all(x IN nodes(p) WHERE x:AstraKG AND NOT x:EngineeringClaim)
RETURN p LIMIT 18;

// 3. Example Orbiter 2 factual failure and cause
MATCH p=(m:AstraKG:Mission)-[:EXPERIENCED_FAILURE]->(:AstraKG:FailureEvent)-[:CAUSED_BY]->(:AstraKG:FailureCause)
WHERE m.name = 'Example Orbiter 2'
  AND all(r IN relationships(p) WHERE r.partition = 'factual')
  AND all(x IN nodes(p) WHERE x:AstraKG AND NOT x:EngineeringClaim)
RETURN p LIMIT 8;

// 4. Explicit DERIVED review view
MATCH p=(:AstraKG:FailureEvent)-[:HAS_LESSON]->(:AstraKG:EngineeringLesson)-[:REQUIRES_VERIFICATION]->(:AstraKG:VerificationActivity)
WHERE all(r IN relationships(p) WHERE r.partition = 'derived')
RETURN p LIMIT 8;

// 5. Explicit CANDIDATE evidence and factual document provenance
MATCH p=(c:AstraKG:EngineeringClaim)-[claim:SUPPORTED_BY]->(:AstraKG:EvidenceSpan)<-[source:DOCUMENTS]-(:AstraKG:SourceDocument)
WHERE claim.partition = 'candidate' AND source.partition = 'factual'
RETURN p LIMIT 8;
