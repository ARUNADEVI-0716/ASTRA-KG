# ASTRA-KG

**Space Mission Knowledge Graph and Intelligent Decision Support System**

ASTRA-KG aims to connect space missions, historical failures, engineering lessons, and official source documents so researchers and engineers can trace findings back to evidence. The system is intended to support exploration and engineering review.

## Development status

Milestone 2 adds structural validation for the five prototype CSVs in [data/processed](data/processed/). The current dataset passes with one warning for an unreferenced source. Graph construction, analytics, retrieval, the API, and the interface are planned.

Milestone 3.1 adds a Wikidata mission metadata collector with response archiving and quality reporting. Milestone 3.1.1 audits the property mappings and compares two live runs of the same 20 Wikidata items. The prototype CSVs remain the inputs to seed validation.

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
10. Review collected metadata and expand the graph as additional evidence is acquired.

## Architecture and proposed stack

| Area | Planned responsibility | Technology |
| --- | --- | --- |
| Data and pipeline | Validate seed CSVs and collect separate Wikidata metadata snapshots | CSV, Python 3.11, and SPARQL |
| Knowledge graph | Store missions, failures, lessons, sources, and their relationships | Neo4j and Cypher |
| Intelligence | Analyze patterns, surface uncertainties, and derive reviewable recommendations | Python 3.11 and graph queries |
| Retrieval | Retrieve supporting graph records and source excerpts for cited answers | GraphRAG and Gemini API |
| Backend and frontend | Expose query workflows and present an interactive graph with evidence details | FastAPI and a browser-based interface |
| Evaluation | Assess evidence traceability, retrieval quality, and handling of insufficient evidence | Python-based evaluation |

## Run seed validation and tests

Run these commands from the repository root with Python 3.11. The validator and tests use the standard library.

```sh
python -m pipeline.validate_data
python -m unittest discover -s tests -v
```

The validator writes [validation_report.json](data/evaluation/validation_report.json) and exits with code 1 when it finds critical errors. Warnings alone allow exit code 0. Use `--data-dir` and `--report` to validate another dataset or choose a different JSON output. Relative CLI paths resolve from the repository root.

See the [data dictionary](docs/data_dictionary.md) for the CSV schema and the [validation report](docs/data_validation_report.md) for findings. The [configuration template](.env.example) reserves settings for future Neo4j and Gemini integration.

## Collect Wikidata mission metadata

Run a live pilot from the repository root with Python 3.11.

```sh
python -m pipeline.collectors.wikidata_collector --limit 20 --page-size 10
```

Inspect the [audit pilot report](data/evaluation/wikidata_query_audit_report.json) and the extracted CSV path it lists. The [first pilot report](data/evaluation/wikidata_collection_report.json) is kept separately. See the [collection guide](docs/wikidata_collection.md) for execution and the [property audit](docs/wikidata_property_mapping.md) for the coverage comparison.

The [project scope](docs/project_scope.md) defines planned behavior, evidence handling, and limitations.
