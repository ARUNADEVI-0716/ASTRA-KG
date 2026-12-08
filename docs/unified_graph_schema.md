# Unified graph schema 1.0.0

The [versioned schema](../knowledge_graph/schema/graph_schema.json) defines node labels, required common fields, optional and required per-label metadata, relationship directions, verification partitions, and identity constraints. Canonical nodes retain their original IDs. Additional IDs are namespaced source identifiers or stable hashes. An edge is unique by source, relationship type, target, partition, and verification status. Repeated observations of the same relationship contribute provenance to one edge.

| Relationship | Direction and meaning |
| --- | --- |
| PART_OF | Component to programme or mission. Represents a documented membership. |
| FOLLOWS_ON_FROM | Mission or spacecraft mission to its documented predecessor. |
| PARTICIPATED_IN | Agency to entity. Individual observations record the role where supplied. |
| LAUNCHED_BY | Mission, spacecraft mission, or launch event to the reported launch vehicle. Unresolved contradictory vehicle observations go to the candidate partition. |
| ASSOCIATED_WITH_LAUNCH | Mission or spacecraft to launch event. Preserves launch-event and payload identity. |
| HAS_SPACECRAFT_OBSERVATION | Mission, programme, or spacecraft to a reported spacecraft association. |
| CARRIES | Mission, spacecraft, or launch event to a payload or instrument when explicitly supported. Reserved in this export. |
| EXPERIENCED_FAILURE | Mission or spacecraft mission to a recorded failure. |
| AFFECTS_SUBSYSTEM | Failure or mission to an explicitly attributed subsystem. |
| CAUSED_BY | Failure to a mechanism explicitly classified as a confirmed cause by a curated source record. |
| DOCUMENTS | Document to a cited failure or validated evidence span. |
| MENTIONS_ENTITY | Document or engineering claim to a canonical entity. Literal reference evidence establishes the mention only. |
| DERIVED_FROM | Derived lesson, recommendation, or verification activity to a cited source. |
| SUPPORTED_BY | Engineering claim to its validated or flagged evidence span. Claim edges remain in the candidate partition. |
| HAS_OBSERVATION | Canonical entity to a mapped original source observation. |
| HAS_CONFLICT | Source observation to the unresolved conflict finding that references it. Candidate partition. |
| HAS_LESSON | Failure or subsystem to a derived engineering lesson. |
| RECOMMENDS | Lesson to an explicitly supplied recommendation. Reserved in this export. |
| REQUIRES_VERIFICATION | Lesson to a recorded verification activity. |

All relationships prohibit self-loops. Programme membership and predecessor edges also prohibit directed cycles. Source and review status describe how a statement entered the graph. They do not constitute an independent verification of aerospace claims.

## Query paths

Available in this dataset are mission to failure to curated cause, mission to launch vehicle to other missions via reverse traversal, and canonical entity to its observations. The derived partition adds failure to engineering lesson and lesson to verification activity. The audit partition adds claim to evidence span, with the documenting source reached through reverse DOCUMENTS, and observation to conflict finding.

Lesson to recommendation, instrument payload paths, and direct mission to subsystem to historical lesson are schema capabilities. Currently a mission can reach a subsystem through a recorded failure. The graph contains no general risk, recommendation, temporal-resolution, or subsystem impact inference.
