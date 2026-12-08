# Graph-ready dataset

Run from the repository root with Python 3.11. The synthetic graph tests include fictional inputs for factual, derived, and candidate edges, with temporary export directories.

```powershell
python -m unittest discover -s tests -p "test_graph_*.py"
```

For local data, first generate the Milestone 3.5 integration outputs from catalogs you have permission to use. Then run `python -m pipeline.integration.graph_exporter` against those outputs. The public checkout includes the schema and fixtures. See [data sources and reuse](../DATA_SOURCES.md) for terms that apply to locally acquired material.

Use `--input-dir` for processed catalogs and integration artifacts, `--review-dir` for conflict findings and the LLIS review log, `--output-dir` for import files, and `--report-dir` for validation and statistics. The exporter reads local files only. The test suite builds fictional fixtures in temporary directories independently of real datasets.

## Export and import order

| File | Use |
| --- | --- |
| `data/processed/graph/nodes.csv` | Import first. Includes unresolved identities and inspection nodes for derived and review material. |
| `data/processed/graph/factual_edges.csv` | Import after nodes for default trusted traversal. Contains source-backed and source-provenance edges. |
| `data/processed/graph/derived_edges.csv` | Optional, explicitly derived relationships. |
| `data/processed/graph/candidate_edges.csv` | Optional review layer. Includes unverified claims, ambiguous references, and competing observations. |
| `data/processed/graph/import_manifest.json` | Schema version, CSV field types, order, per-file counts, distributions, SHA-256 hashes, and the default trusted file set. |
| `data/evaluation/graph_validation_report.json` | Integrity findings and manifest verification status. |
| `data/evaluation/graph_statistics.json` | Aggregate counts, verification status, provenance coverage, and weakly connected components. |

CSV files use UTF-8, commas, quoted multiline cells, and one header row. Neo4j loader headers identify node IDs, labels, relationship endpoints, and relationship types. IDs share the ASTRA namespace. Scalar nulls are blank cells. Lists and nested metadata are JSON strings deliberately loaded as string properties. Decode them during downstream processing when structured values are needed. A future import must support quoted multiline fields and choose its ID and storage settings. No Neo4j service or importer was run here.

The validator checks unique identities, semantic edge keys, endpoint and reference integrity, directions, partitions, prohibited cycles, claim status, canonical IDs, and conflict observations. A failed validation produces a report with a nonzero CLI exit and does not export new CSVs. Existing exports may remain from an earlier run. Use the current validation report before consuming an artifact. The export verifier re-reads the CSVs to validate shape, types, order, and manifest checksums.

NTRS evidence is checked against the recorded text and offsets of the parent page. LLIS evidence uses the existing validator and review-log fingerprint logic. Document-to-mission mentions are separate from engineering claims. Even a recorded verified claim remains outside the default factual traversal in this milestone. Topology and provenance coverage measure graph structure and traceability.

## Public-release manifest

Eligible for separate transfer after rights review are `pipeline/integration/graph_{schema,builder,validator,exporter}.py`, `knowledge_graph/schema/graph_schema.json`, `tests/test_graph_{schema,builder,validator,exporter}.py`, these two graph guides, and the README and ignore-rule additions.

All generated graph files remain local and are ignored at their default paths. Nodes and edges contain original evidence and observations. The import manifest describes the private snapshot. The statistics report contains aggregate counts only and can be reviewed separately before disclosure. The validation report can contain source identifiers in diagnostics. Existing upstream data-rights rules still apply.
