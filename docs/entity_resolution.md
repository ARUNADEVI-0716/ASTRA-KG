# Cross-source entity resolution

The integration pipeline reads local Wikidata, ISRO, ESA, and curated mission catalogs. It publishes a canonical registry, source mappings, relationships, and conflicting observations. NASA links identify literal references to registry entities. Engineering assertion and review statuses remain source metadata.

## Reproduce

Run from the repository root with Python 3.11. This example uses only the bundled fictional seed fixture.

```powershell
python -m pipeline.integration.entity_resolver --input-dir tests/fixtures/synthetic_seed
python -m unittest discover -s tests
```

Use `--input-dir`, `--review-dir`, `--output-dir`, and `--report-dir` for a separate workspace. The defaults read and write new files in `data/processed` and `data/evaluation`. Every input catalog may be absent individually. The run reports missing mission catalogs and requires at least one mission record overall. The tests create synthetic inputs in temporary directories.

An optional `--aliases` JSON file contains entries with two `names` and a nonempty `source` evidence reference. Supply reviewed aliases only. Mission numbers and alphanumeric designations remain meaningful after Unicode and spacing normalization.

## Decision policy

- Shared stable identifiers, compatible exact labels, and documented aliases can establish identity. Dates, agency participation, and spacecraft support the comparison. Fuzzy similarity generates candidates only. Scores are string similarities and have no probability interpretation.
- Identity grouping uses complete linkage. Every cross-pair must qualify before clusters can join. Type, stable identifier, and numbered designation disagreements block automatic merges. Grouped records retain their own identity. The registry keeps singleton records even when no candidate exists.
- Launch listings and their explicitly named payload missions remain separate. BepiColombo remains one source mission with ESA and JAXA participation and distinct component orbiters. Schiaparelli and the Trace Gas Orbiter are separate components with a shared ExoMars launch supported by their common official press source. Sentinel variants remain distinct.
- Registry types are conservative. Telescope and spacecraft mission listings generally keep their mission scope. Referenced spacecraft without a shared ID are scoped to their parent mission, so recurrent names such as Vikram are not collapsed across missions. Some true cross-source identities will remain separate.
- IDs are hashes of the entity type and a deterministic source anchor. Reruns and row permutation preserve IDs for an unchanged corpus. Before incremental expansion, persist the issued mapping. Reuse the existing ID when adding members to one existing cluster. When findings require merging or splitting published clusters, retain old IDs in an explicit redirect or supersession table and require review. This version rebuilds the registry and does not implement those redirects.

## Conflicts and links

The observation file preserves top-level rows, original agency sub-observations, archive references when present, raw values, timestamps, and normalized fields. Conflict findings distinguish date precision, possible contradictions, planned dates, retrieval-time differences, agency roles, classification scope, ambiguous date text, and vehicle-family specificity.

NASA title, abstract, programme, and selected evidence fields are searched for literal normalized mentions. Confirmed links require a unique explicit name. Shared labels and weak mentions remain ambiguous. The pipeline cannot use pronouns, implied references, or subject similarity to establish identity. A confirmed mention provides no engineering verification.

The hand-labelled fictional reference fixture has three positive pairs, three negative pairs, and one ambiguous pair. On the six binary labels this implementation had 2 true positives, 0 false positives, 1 false negative, and 3 true negatives. Precision was 100%, recall 66.7%, and F1 80%. The seventh case remained a possible match. These are fixture results.

## Publication manifest

Potentially transferable after rights review are `pipeline/integration/*.py`, `tests/test_entity_resolution.py`, `tests/test_conflict_detection.py`, `tests/test_source_linking.py`, `tests/fixtures/entity_resolution_reference.json`, this guide, the README milestone section, and the integration ignore rules.

| Generated output | Release handling |
| --- | --- |
| `data/processed/canonical_entities.csv` | Local. Contains canonical labels, aliases and source IDs. |
| `data/processed/entity_source_mapping.csv` | Local. Exposes source-derived identity mappings. |
| `data/processed/entity_relationship_candidates.csv` | Local. Contains provenance, normalized source mentions and review status. |
| `data/processed/entity_observations.jsonl` | Local. Contains copies of source records, observations and archive references. |
| `data/evaluation/entity_resolution_candidates.csv` | Local. Contains source IDs and detailed matching evidence. |
| `data/evaluation/entity_conflicts.csv` | Local. Contains source-derived values and provenance. |
| `data/evaluation/entity_resolution_report.json` | Aggregate counts only. Eligible for separate review before export. |

All seven outputs are ignored by Git at their default paths. Source material and locally generated outputs follow the terms in [Data sources and reuse](../DATA_SOURCES.md).
