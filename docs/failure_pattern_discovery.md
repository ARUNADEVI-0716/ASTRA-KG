# Evidence-grounded failure pattern discovery

The engine starts with the trusted failure history query. Documented failure, subsystem, and cause relationships retain their factual partition and source references. A pattern is a derived grouping over these relationships. Evidence retrieval attaches available citations, offsets, and unresolved findings. Existing lessons are fetched through the explicit derived view and remain labelled as lessons requiring review.

A recurrence requires at least two distinct canonical `Mission` entities and distinct documented failure events. The engine deduplicates by entity and event ID. If the same event is linked to multiple entities, it cannot provide recurrence support. An event attached to a canonical lander can appear in an entity comparison. It does not become a mission event through a common programme, launch, or label. A shared subsystem uses the same subsystem node. A shared documented cause uses the same cause node through factual and attributed `CAUSED_BY` edges. Lexical mechanism similarity and unverified claim text confer no identity. The system can explain a common subsystem even when the supported comparison fails the recurrence rule.

## Validation scope

Fictional fixtures validate grouping, documented cause matching, deduplication, and cases with insufficient evidence. The bounded development graph evaluation found **zero qualifying recurring cross-mission patterns**. In particular, the recurrence rule counts canonical `Mission` nodes with their own documented failure events. A mission and a lander can share an affected subsystem and still lack sufficient support for recurrence. Live records, evidence and the review shortlist remain private.

## Relevance score

Each rank is the sum of the following positive contributions, on a 0–100 scale. Each component is reported.

| Component | Contribution |
| --- | --- |
| Shared subsystem | 25 points when every supporting event links to at least one common subsystem. |
| Shared documented cause | 25 points when every supporting event links to a common documented cause. |
| Independent mission support | Up to 20 points, scaled linearly up to three canonical missions. |
| Evidence availability | Up to 20 points using the mean of the evidence levels per event. Direct span = 1, indirect provenance = 0.5, missing = 0. |
| Relevant derived lessons | Up to 10 points using the fraction of events with an explicitly derived lesson. |

Missing information earns no positive credit and is listed as missing. Distinct or missing cause records do not establish that causes are equal or incompatible. Unresolved findings are shown and break score ties in favour of fewer known findings before a stable ID tie-break. The score ranks documented support within this snapshot. It does not estimate likelihood, reliability, statistical confidence, or engineering risk.

## PowerShell usage

Use the local project virtual environment and existing loopback configuration. Replace the fictional IDs and names with values from your own imported graph.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pipeline.intelligence.failure_pattern_cli discover
& $python -m pipeline.intelligence.failure_pattern_cli discover --subsystem 'Fixture Guidance'
& $python -m pipeline.intelligence.failure_pattern_cli related 'Fixture Survey'
& $python -m pipeline.intelligence.failure_pattern_cli explain 'fixture-failure-a' 'fixture-failure-b'
& $python -m pipeline.intelligence.failure_pattern_cli pattern 'pattern-example'
& $python -m pipeline.intelligence.failure_pattern_cli evaluate
& $python -m unittest discover -s tests
```

The evaluation requires a local independently specified `failure_pattern_reference.json` in `data/evaluation` or supplied via `--expected`. Specify `documented_failure_ids`, `qualified_patterns`, `multi_failure_subsystem_groups`, `documented_cause_failures`, `distinct_derived_lessons`, `claim_status_counts`, and `preservation`. File paths can be changed through `--output`, `--data-root`, and global `--env-file`. The evaluation compares the full graph and schema fingerprints and all pre-existing data file hashes. The optional `--baseline` accepts a prior capture of database, schema, and file hashes. It checks the source-backed failure set, recurrence rule, unchanged review states, and exclusion of claim nodes from factual edges.

Discovery inspects up to 50 documented event rows. Truncated discovery is explicitly reported. Ambiguous entity selection follows the query service. A missing outcome is returned as unknown, and lack of a recorded failure does not establish reliability. With insufficient canonical support, the evaluation records related entity observations and a review shortlist without exporting new graph edges. The shortlist ranks explicit candidate mission mentions first, possible cause extracts second, and failure descriptions third. The entries carry original review statuses and source identifiers. Only a human can review and approve candidates.

## Publication manifest

Eligible after rights review are `pipeline/intelligence/failure_patterns.py`, `pipeline/intelligence/failure_pattern_cli.py`, `tests/test_failure_patterns.py`, `tests/fixtures/failure_patterns_synthetic.json`, this guide, and the README and ignore changes. The offline fixtures are fictional.

Keep these local and Git-ignored under `data/evaluation`: `failure_pattern_reference.json`, `failure_knowledge_readiness.json`, `failure_patterns.json`, `failure_pattern_evidence.json`, `failure_claim_review_priorities.json`, and `failure_pattern_evaluation.json`. Private data, actual citations and query outputs, credentials, and the database store are outside the publication manifest.
