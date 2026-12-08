# Evidence and provenance retrieval

The evidence service reads the imported AstraKG snapshot through the same managed read transactions and timeout used by the query service. It accepts exact graph node or edge IDs. Claim lookup also accepts a stored original evidence ID and checks the existing LLIS and NTRS claim namespaces.

## PowerShell quick start

Run from the repository root with the existing local Neo4j setup. Replace the fictional IDs and names with values returned by your graph.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m knowledge_graph.query_cli evidence 'astra-fixture'
& $python -m knowledge_graph.query_cli provenance 'edge-fixture' --kind relationship
& $python -m knowledge_graph.query_cli evidence 'fixture-claim' --kind claim
& $python -m knowledge_graph.query_cli conflicts 'astra-fixture'
& $python -m knowledge_graph.query_cli path 'Example Orbiter' 'Example Survey' --include-coverage --limit 1
& $python -m unittest discover -s tests
```

Global options such as `--env-file` and `--timeout` precede the subcommand. The Python service also exposes `coverage(path)` for a bounded path returned by the existing traversal API. The path's endpoints, edges, and factual partition are checked before coverage is reported.

## What is returned

| Operation | Result |
| --- | --- |
| `evidence` | The inspected node or relationship, coverage classification, available citations, and unresolved reference IDs. |
| `provenance` | Evidence results plus typed graph links, source observations, source nodes, and explicit record or document URL matches. |
| `conflicts` | Associated unresolved findings, including both stored competing values and any observations that can still be resolved. |
| `path --include-coverage` | Per-node and per-edge evidence coverage plus classification counts for each returned trusted path. |

Citation records include available document and evidence IDs, title, source and document URLs, page, section, excerpt, source field, and start/end offsets. Offsets are zero-based and end-exclusive. NTRS offsets refer to extracted page text, while LLIS offsets refer to the named lesson field. Citation fields without stored values are null and listed in `unavailable_fields`. A document-level citation can exist without a page, quote, or exact evidence span.

Coverage is **direct evidence** when an explicitly linked or referenced evidence span is available, **indirect provenance** when only documents, URLs, or source observations are available, and **missing** when no citation source resolves. These categories describe traceability. Coverage counts apply to the bounded result, so check `metadata.truncated` before interpreting absence. Path coverage counts each element separately. Evidence on one edge does not establish evidence for adjacent edges.

The audit follows stored references and typed `HAS_OBSERVATION`, `DOCUMENTS`, `DERIVED_FROM`, `SUPPORTED_BY`, and `HAS_CONFLICT` relationships. Source-record matches and exact unique document-URL joins are listed separately from graph relationships. Audit responses may show derived or candidate links with their original statuses. Claim status and evidence-span status are separate. Trusted traversal continues to exclude derived and candidate edges and engineering claim nodes. Conflict inspection preserves both sides without choosing a winner.

## Validation and publication manifest

Eligible after rights review: `knowledge_graph/evidence.py`, the evidence additions to `query_service.py` and `query_cli.py`, the shared policy update in `query_policy.py`, `tests/test_evidence_retrieval.py` with fictional fixtures, this guide, and the README and ignore-rule additions. No raw text is needed for the offline tests.

Keep the ignored local `data/evaluation/evidence_retrieval_validation.json`, private source datasets, evidence excerpts, actual query output, credentials, and database storage out of a publication transfer. The live checks use the existing graph and compare its full content fingerprint before and after. Representative NTRS and LLIS excerpts are checked against their original local source text at the stored offsets. Full citation retrieval depends on the metadata already present in the graph.
