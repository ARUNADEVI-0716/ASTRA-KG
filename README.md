# ASTRA-KG

**Space Mission Knowledge Graph and Intelligent Decision Support System**

ASTRA-KG aims to connect space missions, historical failures, engineering lessons, and official source documents so researchers and engineers can trace findings back to evidence. The system is intended to support exploration and engineering review.

This standalone release candidate preserves the ASTRA-KG milestones from the original development repository in a sanitized history. It contains the collectors, validation tools, and evidence-review workflows developed during those milestones.

## Local data and quick start

This checkout includes a synthetic seed fixture and a Wikidata snapshot. NASA, ESA, ISRO and original curated data are acquired or supplied locally under applicable terms. Historical milestone counts below describe prior development runs. See [data sources and reuse](DATA_SOURCES.md) and [local regeneration](docs/local_data.md).

## Development status

Milestone 2 adds structural validation for the five prototype CSV schemas. The historical seed dataset passed with one warning for an unreferenced source. Graph construction, analytics, retrieval, the API, and the interface are planned.

Milestone 3.1 adds a Wikidata mission metadata collector with response archiving and quality reporting. Milestone 3.1.1 audits the property mappings and compares two live runs of the same 20 Wikidata items. The public quick start validates a synthetic fixture using the same schemas.

Milestone 3.1.2 expands the resumable Wikidata dataset to 100 unique IDs and adds per-ID retrieval history and a consolidated quality report.

Milestone 3.2.1 adds a separate NASA Technical Reports Server citation catalog with public distribution metadata, source links, and collection history.

Milestone 3.2.2 adds rights-checked PDF downloads, page-level evidence, and unverified engineering candidates for five NASA reports. See the [PDF processing guide](docs/nasa_pdf_processing.md).

Milestone 3.3.1 adds a bounded pilot of ten public NASA Lessons Learned Information System records. See the [LLIS inspection and collection guide](docs/nasa_llis_collection.md).

Milestone 3.3.2 adds resumable LLIS discovery across eight engineering domains, a consolidated catalog, and keyword-based review labels. See the [expanded collection guide](docs/nasa_llis_collection.md#expanded-collection).

Milestone 3.3.3 maps the 100 LLIS lessons to structured knowledge records and produces an evidence-linked candidate review queue. See the [LLIS knowledge extraction guide](docs/nasa_llis_knowledge_extraction.md).

Milestone 3.3.4 adds evidence validation, a human decision log, and a [review CLI](docs/nasa_llis_human_review.md).

Milestone 3.4.1 adds a separate 25-record ISRO launch and spacecraft catalog. See the [ISRO source inspection and collection guide](docs/isro_collection.md).

Milestone 3.4.2 adds a separate ESA mission catalog. Run `python -m pipeline.collectors.esa_collector` from the repository root. See the [ESA collection guide](docs/esa_collection.md).

Milestone 3.5 adds offline cross-source entity resolution. It groups compatible identities, retains conflicting observations, and links explicit NASA references while preserving engineering review status. The [integration guide](docs/entity_resolution.md) includes a synthetic-data quick start.

Milestone 3.6 adds a versioned unified graph schema and validated CSV exports for a future import. Source-backed, derived, and candidate edges are exported separately. See the [graph dataset guide](docs/graph_dataset.md) for the synthetic tests, local export workflow, and publication boundaries.

Milestone 4.1 adds local Neo4j setup, environment-based connectivity, a read-only health check, and an opt-in synthetic smoke test. The health check and synthetic transaction passed against Neo4j Community 5.26.34 in development. See the [Neo4j setup guide](docs/neo4j_setup.md).

Milestone 4.2 adds Neo4j schema setup, manifest-validated batch import, and post-import identity and property checks. The same-snapshot repeat passed on the development database. See the [graph import guide](docs/neo4j_graph_import.md) for the offline checks, local commands, and bounded Browser examples with fictional mission names.

Milestone 4.3 adds a read-only graph query service and CLI for search, profiles, bounded neighbourhoods and paths, mission comparison, and failure history. Run `python -m knowledge_graph.query_cli --help` in the project environment. The [query service guide](docs/graph_query_service.md) documents trust rules and fictional example commands.

Milestone 4.4 adds read-only evidence, provenance, and unresolved-conflict inspection by graph ID. The query CLI can also annotate bounded trusted paths with evidence coverage. See the [evidence retrieval guide](docs/evidence_retrieval.md) for citation fields, audit semantics, and reproduction commands.

Milestone 4.5 adds read-only graph quality, trust, evidence, query performance, and reproducibility checks. The [evaluation guide](docs/graph_evaluation.md) explains the fictional offline fixture and how to run the evaluator against a local import with your own benchmark cases.

Milestones 5.1 and 5.1.1 add evidence-grounded failure comparisons, scoped review and reversible graph enrichment. Recurrence counts distinct documented events across distinct canonical mission instances, including confirmed component associations. The offline tests use fictional cases. See the [failure pattern guide](docs/failure_pattern_discovery.md) for local setup and validation.

Milestones 5.2–5.7 add a unified read-only service and JSON CLI for mission advice, verification checklists, temporal comparisons, technology comparisons, qualitative subsystem impact, and evidence uncertainty. See the [mission intelligence guide](docs/mission_intelligence.md) for commands and output limits. The offline examples use fictional inputs.

Milestone 6 adds a read-only GraphRAG assistant and JSON CLI with cited answers, follow-ups, clarification and abstention. See the [GraphRAG guide](docs/graph_rag.md) for local usage, optional Gemini configuration and evaluation limits.

Milestone 7 exposes the graph, evidence, engineering intelligence and GraphRAG services through a versioned, read-only FastAPI backend. See the [backend setup guide](docs/backend_setup.md) for local startup, OpenAPI and request examples.

Milestone 8 adds a React and TypeScript workspace for mission exploration, graph visualization, engineering intelligence, cited chat, and evidence review. It consumes the existing versioned API. See the [frontend setup guide](docs/frontend_setup.md) for local startup and API coverage.

Milestone 9 adds opt-in hosted API access controls, rate limits, and a configurable Gemini timeout. See the [deployment readiness guide](docs/deployment_readiness.md) for secrets, hosting trade-offs, and approvals.

The [M10 portfolio snapshot](docs/public_graph.md) contains 490 nodes, 267 relationships, 131 Mission nodes, nine documented failure events and 160 attributed source observations. The UI includes mission search suggestions, real mission examples and sample questions. The proposed [Render configuration](render.yaml) keeps public access anonymous and read-only and uses deterministic GraphRAG. The existing [fictional deployment](docs/demo_graph.md) remains a separate fallback until cutover is approved.

Validate the checked-in snapshot without a database connection:

```sh
python -m pipeline.integration.import_public_graph
```

See the [AuraDB staging, Render cutover and rollback runbook](docs/m10_cutover.md) before making any hosted changes.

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

Run these commands from the repository root with Python 3.11. The seed validator uses the standard library. The full test suite requires the PDF dependency in `requirements.txt`.

```sh
python -m pipeline.validate_data --data-dir tests/fixtures/synthetic_seed
python -m unittest discover -s tests -v
```

The validator writes validation_report.json and exits with code 1 when it finds critical errors. Warnings alone allow exit code 0. Use `--data-dir` and `--report` to validate another dataset or choose a different JSON output. Relative CLI paths resolve from the repository root.

See the [data dictionary](docs/data_dictionary.md) for the CSV schema and the [validation report](docs/data_validation_report.md) for findings. The [configuration template](.env.example) configures local Neo4j and provides optional settings for the Gemini provider.

## Collect Wikidata mission metadata

Run from the repository root with Python 3.11. The limit is the total number of unique Wikidata IDs requested in the consolidated dataset.

```sh
python -m pipeline.collectors.wikidata_dataset --limit 100 --page-size 10 --interval 2
```

Rerun the command to resume, or append `--merge-only` to rebuild the [consolidated CSV](data/processed/wikidata_missions.csv) and quality report from local archives without network access. See the [collection guide](docs/wikidata_collection.md) for the archive layout and merge rules.

## Collect NASA technical report metadata

Run from the repository root with Python 3.11.

```powershell
python -m pipeline.collectors.nasa_ntrs_collector --limit 20 --page-size 2 --interval 2
```

See the [NTRS collection guide](docs/nasa_ntrs_collection.md) for the API mapping, run artifacts, pilot review, and expansion settings.

The [project scope](docs/project_scope.md) defines planned behavior, evidence handling, and limitations.

## License and data rights

MIT is proposed for project-authored code, pending confirmation of ownership and permission to release. Third-party datasets, source material, and dependencies retain their separate terms. [Draft MIT license](LICENSE-MIT-DRAFT.md) · [Data sources and reuse](DATA_SOURCES.md)
