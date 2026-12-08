# Graph evaluation and reproducibility

The offline tests use the bundled fictional benchmark fixture. To run live evaluation, prepare your own case file and permitted local import, start Neo4j, and configure the ignored `.env`. The evaluator uses the same authenticated read-only connection as the query service. It compares the live graph with the manifest-verified export before running benchmarks.

```powershell
& .\.venv\Scripts\python.exe -m knowledge_graph.graph_evaluation
& .\.venv\Scripts\python.exe -m unittest discover -s tests
```

`--cases` selects a manually labelled case file. `--input-dir`, `--data-root`, `--env-file`, and `--report` select the snapshot, source datasets, configuration, and output. `--runs` sets the number of measured repetitions per timed case. The default is five after one warm-up. Benchmark query timings use the query service's elapsed time on one established connection. The health check records its connection timing separately. The evaluator reports medians and ranges.

## Reference cases and metrics

Write expected answers against independent data before running the benchmark. Keep real snapshot-specific cases local. The development case file contains positive, ambiguous, and negative cases based on the existing export. The [synthetic fixture](../tests/fixtures/m4_benchmark_synthetic.json) illustrates the portable format. Cases name a supported query-service operation and supply positional and keyword arguments. Assertions use dotted fields, zero-based list indexes, and list wildcards. Each evaluation records the expected value, actual projection, and any failed assertion. Full response hashes compare the two passes with elapsed time excluded.

Graph integrity reuses the import validator. Structural metrics reuse the graph validator and add numerators, denominators, and percentages for attribution, isolation, explicit evidence references, unresolved identity status, and absent mission observations. A relationship without an explicit evidence ID may still have document-level or observation-level provenance. The citation audit checks document IDs and compares stored excerpts with the original local text at their offsets. Missing local source text is reported as unavailable. It is distinct from a mismatched excerpt.

The evaluator checks the shared factual path predicate against the live graph and checks explicit opt-ins, pending claims, conflicts, and unsupported requests in the benchmark. It compares complete database content, constraint and index inventory, the benchmark fixture hash, and pre-existing dataset hashes before and after evaluation. The report is excluded from its own file fingerprint comparison.

## Publication manifest

Eligible for transfer after rights review are `knowledge_graph/evaluation_benchmark.py`, `knowledge_graph/graph_evaluation.py`, `tests/test_graph_evaluation.py`, `tests/fixtures/m4_benchmark_synthetic.json`, this guide, and the README and ignore-rule additions. The fixture and tests use fictional inputs and run offline.

The development `data/evaluation/m4_benchmark_cases.json` and `data/evaluation/m4_graph_evaluation.json` remain local and Git-ignored, along with private datasets, exports, and credentials. Readiness is an engineering handoff for this snapshot. Benchmark success and citation traceability do not establish engineering factual accuracy or performance at larger scale.
