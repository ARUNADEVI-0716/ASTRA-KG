# Evidence-grounded failure pattern discovery

The engine starts with the trusted failure history query. Documented failure, subsystem, and cause relationships retain their factual partition and source references. A pattern is a derived grouping over these relationships. Evidence retrieval attaches available citations, offsets, and unresolved findings. Existing lessons are fetched through the explicit derived view and remain labelled as lessons requiring review.

A recurrence requires two distinct documented failure events on two distinct canonical mission instances. An event may count through its canonical mission or through an explicit, source-backed, confirmed factual `PART_OF` relationship from its affected component to a canonical mission instance. The affected component remains visible. The query collapses multiple representations of the same event and holds out events with competing mission identities. Shared programme, launch, or carrier context alone gives no eligibility. A shared subsystem uses the same subsystem node. A shared cause requires factual, attributed `CAUSED_BY` edges to the same cause node.

## Validation scope

The fictional examples validate the counting rule, evidence scope and trusted traversal behavior.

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


## Scoped review and reversible local migration

Use independently acquired source material under its applicable terms. Keep the reviewed plan at
`data/evaluation/failure_enrichment_plan.json`. The plan is local and takes effect when present during graph export.

- Record `review_id`, `decisions`, `entities` and `relationships`. Each decision binds a candidate ID and
  current status to its source ID, exact evidence, and locator `[start, end, source_field, pdf_page]`.
  Use null for an unavailable source field or page number. Offsets are half-open.
- Use `approve_scoped_assertion` only for an explicitly approved assertion. Leave other candidates in
  their existing review states. Record the source ID for each new entity and candidate or source IDs
  for each asserted relationship. Use `existing: true` when extending an existing relationship.
- Preserve the affected component. A confirmed, sourced, outgoing factual `PART_OF` relationship to a
  canonical mission instance can establish recurrence eligibility. A conflicting mission association
  holds the event out of recurrence. An approved assertion reuses its evidence span and leaves the
  original claim and its review status intact.

Start with a verified graph export that matches your authenticated local Neo4j graph. Use a fresh run
directory for each migration. These commands use locally prepared inputs and a loopback database.

```powershell
$python = '.\.venv\Scripts\python.exe'
$run = 'data/evaluation/failure_enrichment_runs/example-run'
& $python -m knowledge_graph.failure_migration $run
& $python -m knowledge_graph.import_validator --report "$run/import_validation.json"
& $python -m pipeline.intelligence.failure_pattern_cli discover
& $python -m unittest discover -s tests
```

The migration saves the previous export and a logical backup of the graph records and schema inventory.
It reconciles the updated graph and manifest and keeps both snapshots in the ignored run directory.
To reverse a completed migration while the graph and exports still match that run, execute
`python -m knowledge_graph.failure_migration <run-directory> --rollback`.
Keep Neo4j system database backups and server configuration under your local backup procedure.

The offline suite validates the counting and evidence behavior with fictional cases. Live coverage and
pattern counts depend on the independently sourced graph. A shared subsystem does not establish a common cause.

Keep review decisions, real evidence, graph exports, backups, run outputs and credentials local.
