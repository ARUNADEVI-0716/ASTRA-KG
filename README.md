# ASTRA-KG

**Space Mission Knowledge Graph and Intelligent Decision Support System**

ASTRA-KG aims to connect space missions, historical failures, engineering lessons, and official source documents so researchers and engineers can trace findings back to evidence. The system is intended to support exploration and engineering review.

## Development status

Milestone 1 establishes the repository structure, configuration template, and project documentation. The existing seed consists of five CSVs in [data/processed](data/processed/) covering missions, failures, lessons, relationships, and sources. It is a small prototype dataset. The pipeline, graph, analytics, retrieval, API, and interface are planned.

## Planned capabilities

1. Explore missions through an interactive knowledge graph.
2. Identify recurring failure patterns across missions.
3. Recommend risks and engineering lessons relevant to a mission.
4. Draft verification checklists linked to supporting evidence.
5. Flag potentially contradictory claims across time.
6. Trace technology evolution and lesson inheritance.
7. Explore how hypothetical subsystem changes might affect related elements.
8. Analyze evidence coverage and uncertainty.
9. Answer questions with evidence-grounded GraphRAG.
10. Collect new evidence and expand the graph through a reviewable workflow.

## Proposed architecture and stack

| Area | Planned responsibility | Technology |
| --- | --- | --- |
| Data and pipeline | Preserve original inputs, curate structured records, and retain source references | CSV and Python 3.11 |
| Knowledge graph | Store missions, failures, lessons, sources, and their relationships | Neo4j and Cypher |
| Intelligence | Analyze patterns, surface uncertainties, and derive reviewable recommendations | Python 3.11 and graph queries |
| Retrieval | Retrieve supporting graph records and source excerpts for cited answers | GraphRAG and Gemini API |
| Backend and frontend | Expose query workflows and present an interactive graph with evidence details | FastAPI and a browser-based interface |
| Evaluation | Assess evidence traceability, retrieval quality, and handling of insufficient evidence | Python-based evaluation |

## Local setup for Milestone 1

Use Python 3.11 for future development. This milestone has no runtime dependencies or services. The [configuration template](.env.example) reserves settings for future Neo4j and Gemini integration. Keep local credentials in an ignored environment file when those integrations are introduced.

The [project scope](docs/project_scope.md) defines planned behavior, evidence handling, and limitations.
