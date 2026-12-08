# Read-only graph query service

The query service reuses the local Neo4j connection and versioned graph schema. Named operations accept data parameters and execute in managed read transactions with a configurable server timeout. A caller cannot supply Cypher through the service. Results are structured dataclasses that the CLI serializes as JSON. Stable node IDs, edge IDs, edge directions, review status, and available provenance IDs are included.

## PowerShell quick start

Run from the repository root after configuring and importing a local graph. The commands use fictional example names and IDs. Replace them with names or canonical IDs from your imported graph.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m knowledge_graph.query_cli search 'Example Orbiter' --mode partial --entity-type Mission --limit 8
& $python -m knowledge_graph.query_cli search 'astra-fixture' --mode id
& $python -m knowledge_graph.query_cli profile 'Example Orbiter'
& $python -m knowledge_graph.query_cli neighbours 'Example Orbiter' --depth 2 --direction both --limit 20
& $python -m knowledge_graph.query_cli path 'Example Orbiter' 'Example Survey' --depth 3 --limit 3
& $python -m knowledge_graph.query_cli compare 'Example Orbiter' 'Example Survey'
& $python -m knowledge_graph.query_cli failures 'Example Orbiter'
& $python -m knowledge_graph.query_cli failures --subsystem 'Example Navigation' --include-derived
& $python -m unittest discover -s tests
```

Global options `--env-file` and `--timeout` precede the subcommand. Timeout defaults to five seconds and accepts whole seconds from 1 to 30. Use repeatable `--relationship-type` and `--node-label` filters on neighbourhoods, and `--relationship-type` on paths. Label filters apply at every reached hop. Depth ranges from one to three. Neighbourhood limits count edges, and path limits count paths.

## Search and response semantics

Search supports case-sensitive exact names, case-insensitive exact names, partial names, canonical IDs, and exact recorded aliases. Exact names and exact recorded aliases rank ahead of partial names. Aliases come from the imported registry's explicit alias array. The service applies a bounded scan of candidate alias rows to parse that JSON array without a database plugin. Searches return alternatives and mark ambiguity. Name-based profile, comparison, and path operations require a unique match and return alternatives when ambiguous. Subsystem history also accepts the exact returned subsystem node ID.

Responses distinguish `ok`, `not_found`, `ambiguous`, `no_path`, and `incomplete`. They also expose `metadata.truncated`, elapsed time, and the applied trust policy. A path request that exhausts its work budget with no result returns `incomplete`. A returned shortest path has a `shortest_guaranteed` indicator. Invalid requests and Neo4j failures produce categorized JSON errors and nonzero CLI exits. The service uses the connection layer's credential-redacted errors.

The profile separates source observations and their dated or attributed values from canonical identity and trusted associations. A missing observed field is returned as null. Conflict indicators are a separately labelled count of unresolved findings and do not include candidate edges. The comparison marks differing reported values, shared reported values, and missing information. The related entity and failure lists come from existing factual edges. An empty failure history does not establish mission reliability.

## Traversal and evidence

Factual relationships only are eligible for default traversal, and engineering claim nodes are excluded at each hop. The breadth-first path search filters the permitted edges and nodes before exploring them. Simple paths avoid repeat nodes, preserve underlying edge direction, and are ordered by hop count with deterministic tie handling. A per-node fan-out budget of 64, up to 768 usable rows per adjacency query, and up to 128 path states per level limit expansion. A clipped search marks truncation and qualifies its shortest-path guarantee. Those limits can omit alternatives on dense graphs.

Failure history retrieves recorded failure, subsystem, and cause paths. The explicit `--include-derived` option returns a separately labelled lesson collection. The factual portion still follows the trusted policy. Source attribution and review flags are preserved. These interfaces carry evidence IDs for later evidence retrieval and do not expand full source passages.

For Neo4j Browser, set the parameters in the comments and execute one bounded statement at a time from the [search](../knowledge_graph/queries/entity_queries.cypher), [traversal](../knowledge_graph/queries/traversal_queries.cypher), [comparison](../knowledge_graph/queries/comparison_queries.cypher), or [failure](../knowledge_graph/queries/failure_queries.cypher) examples.

## Evaluation and publication manifest

Local evaluation uses one warm-up and five measured runs per operation in a single established connection. Measure connectivity separately. Report medians and ranges from client transaction timing and inspect read-only EXPLAIN plans for exact identity, partial names, and adjacency. A small local graph and warm sessions do not establish performance at production scale.

Eligible for public transfer after rights review: `knowledge_graph/{query_service,query_models,entity_queries,traversal,query_cli,query_policy}.py`, the four new Cypher example files, `tests/test_query_service.py`, `tests/test_traversal.py`, this guide, and the README and ignore-rule additions. Keep private datasets, query results, credentials, database storage, and the ignored `graph_query_validation.json` and `graph_query_performance.json` reports local.
