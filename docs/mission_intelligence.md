# Mission intelligence

M5.2–M5.7 add six read-only operations. Instantiate
`MissionIntelligence(QueryService(connection))` with an open `Neo4jConnection`.
The methods return the existing `QueryResponse` contract. Convert a response
to JSON with `dataclasses.asdict`. This interface is independent of any web
framework or language model.

| CLI command | Result and limits |
| --- | --- |
| `advise <mission>` | Ranks historical cases by documented mission history (45 points), subsystem context or overlap (30), shared launch vehicle (15), and source classification match (10). Vehicle and classification overlap contribute only to cross-case comparisons. Score is relevance, with no probability or severity interpretation. |
| `checklist <mission>` | Follows the explicit derived lesson-to-task links of qualifying cases. Returns the recorded action, citations, historical event, and a draft review field. Mission acceptance criteria stay unset until supplied by a reviewer. |
| `temporal <mission>` | Compares calendar intervals within the same date field and reports planned versus actual launches as different scope. Overlapping intervals can represent different precision. Different values inside one source, ambiguous formats and changed plans have separate classifications. Disjoint exact actual dates from distinct sources on the same resolved identity can be contradictory observations. This does not adjudicate which source is correct. |
| `technology <mission> <mission> [more...]` | Compares source-attributed launch vehicle, instrument and spacecraft observation links and shows compatible actual-launch intervals. An earlier launch only gives a chronological ordering where the intervals are disjoint. Graph links do not establish a technology lineage or an upgrade. |
| `impact <subsystem> [--scenario degradation\|unavailability]` | Returns a factual mission-to-event-to-subsystem trace and a separately labelled qualitative hypothesis. The current schema supports historical context but lacks a dependency model for subsystem propagation or a quantitative simulator. |
| `uncertainty <id> [--kind node\|relationship\|claim]` | Returns direct, indirect or missing evidence, unavailable citation fields, unresolved references and source findings, and the original verification status. Coverage describes retrievable support. |

Every response includes `feature`, `subject`, `items` and `gaps`.
Feature-specific fields carry the factual trace, derived advice or task,
hypothesis, or review audit as applicable. Each factual association retains
graph IDs and source references. Existing citation objects preserve stored
document IDs, URLs, excerpts, and offsets when available. Date comparisons
retain observation IDs, source record IDs, and source URLs. A retrieval
timestamp is acquisition metadata and is never substituted for an event date.

Unresolved identifiers retain the query service's `not_found` or `ambiguous`
status. Sparse evidence can produce `insufficient_evidence`. A clipped result
has `incomplete` status and `metadata.truncated` set. Technology and temporal
comparisons return at most 24 items, and the advisor inspects the existing
bounded M5.1 case set. Missing metadata and missing graph links do not imply
that a subsystem or technology was absent. Candidate and derived links stay
outside the factual traversal. Explicit audit views may display their retained
status and supporting material. Derived advice and checklist actions require
engineering review.

## Local use

Use a locally populated graph and the existing authenticated loopback
configuration. Substitute identifiers from that graph for the fictional
names below.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pipeline.intelligence.mission_intelligence_cli advise 'Fixture Survey'
& $python -m pipeline.intelligence.mission_intelligence_cli checklist 'Fixture Survey'
& $python -m pipeline.intelligence.mission_intelligence_cli temporal 'Fixture Survey'
& $python -m pipeline.intelligence.mission_intelligence_cli technology 'Fixture Survey' 'Fixture Relay'
& $python -m pipeline.intelligence.mission_intelligence_cli impact 'Fixture Guidance' --scenario unavailability
& $python -m pipeline.intelligence.mission_intelligence_cli uncertainty 'fixture-claim' --kind claim
& $python -m unittest discover -s tests
```

## Publication manifest

Eligible after rights review are `pipeline/intelligence/mission_intelligence.py`,
`pipeline/intelligence/mission_dates.py`, `pipeline/intelligence/mission_intelligence_cli.py`,
the opt-in verification activity query in `knowledge_graph/entity_queries.py`
and `knowledge_graph/query_service.py`, `tests/test_mission_intelligence.py`,
this guide and the M5 README update. The examples and test inputs are fictional.

Keep real evidence, source excerpts, private data, live query results,
review decisions, evaluation reports, graph exports and database files
local. Preserve release licensing and attribution documentation.
