# Neo4j graph import

This milestone uses the authenticated loopback database described in the [setup guide](neo4j_setup.md). It imports the local [graph-ready export](graph_dataset.md) into Neo4j Community 5.26.34. It preserves the 1.0.0 schema, canonical IDs, relationship directions, evidence references, and review status.

## Commands

Run from the repository root with the project Python virtual environment. The public checkout includes synthetic tests. Build a graph export from local data you have permission to use before running the import commands.

```powershell
# Offline manifest, CSV and graph-integrity validation
& .\.venv\Scripts\python.exe -m knowledge_graph.graph_importer --dry-run

# Optional explicit schema initialization
& .\.venv\Scripts\python.exe -m knowledge_graph.schema_manager

# First import or resume of the exact same snapshot
& .\.venv\Scripts\python.exe -m knowledge_graph.graph_importer

# Import and repeat, requiring zero new records and schema objects on the repeat
& .\.venv\Scripts\python.exe -m knowledge_graph.graph_importer --repeat

# Independent read-only verification
& .\.venv\Scripts\python.exe -m knowledge_graph.import_validator

# Offline tests
& .\.venv\Scripts\python.exe -m unittest discover -s tests
```

Import and verification accept `--input-dir`, `--env-file`, and `--report`. The importer also accepts `--validation-report` and `--batch-size` from 1 to 250, with a default of 100. A dry run writes a report only if explicitly requested. Live import and verification are opt-in commands. Unit tests use synthetic exports and mocked database calls.

## Schema and storage

Every node has `:AstraKG` plus its domain label. `AstraKG.node_id` is globally unique. Each schema relationship type has a Community-compatible `edge_id` uniqueness constraint. The snapshot validator also checks IDs across relationship types and rejects invalid endpoint direction or label combinations. All constraints are verified against their named, online backing indexes. Range indexes on canonical ID, name, and verification status support common node lookups. Source documents are addressed through the indexed node ID. Source and evidence ID lists are preserved for membership checks. Partition is a low-cardinality filter used after a typed traversal, so the importer does not create a separate partition index for every relationship type. Existing lookup indexes are retained. [Neo4j constraint syntax](https://neo4j.com/docs/cypher-manual/5/constraints/syntax/)

The importer uses parameterized `UNWIND` batches and a schema-checked identifier allowlist. It uses `MERGE` with `ON CREATE SET` for stable identities and never updates an existing record's properties on repeat. String arrays are stored as native lists. Nested metadata and provenance arrays are serialized as canonical JSON strings, with their original fields and structure preserved. Blank optional scalars are omitted. The read-only verifier compares every stored property, identity, domain label, relationship type, endpoint, and direction with the export, including serialized evidence and conflict properties.

## Recovery and changed exports

Before any schema or graph writes, the importer compares every existing database record against the requested snapshot. Extra, mismatched, or duplicate records stop the import. The run identifier is a hash of the manifest and schema and is stored on every imported record. A failed batch rolls back as a unit. Earlier committed batches can be retained and the exact same export can be rerun after fixing the failure. Inspect the ignored import report for the failed stage and any existing mismatches.

Run changed exports against a separately prepared empty database or through a separately reviewed migration. The importer does not synchronize, overwrite, or delete existing content. Use a dedicated database and avoid concurrent writers during import. The importer is sized for the current local snapshot and holds the CSVs and snapshot comparison in memory.

## Neo4j Browser

The named mission filters below use fictional names. Substitute names from your own dataset, or leave the filters as written to use them with matching synthetic records.

Open [the local Neo4j Browser](http://127.0.0.1:7474/browser/) and select the configured database. Copy one semicolon-delimited statement at a time into the command bar and run it. Use the Graph tab for paths and the Table tab for counts.

- [Import verification queries](../knowledge_graph/queries/import_verification.cypher) cover counts, type and label distributions, partitions, mission launches, distinct fictional numbered missions, Example Solar Probe, documented failure causes, claim status, conflicts, and derived paths.
- [Browser visualization queries](../knowledge_graph/queries/browser_examples.cypher) show a small factual mission overview, fictional numbered mission connections, an example fictional failure path, an explicitly derived lesson and verification path, and candidate claim evidence with source provenance. Each graph query has a result limit.

The default traversal requires every relationship to have `partition = 'factual'` and excludes `:EngineeringClaim` nodes. The candidate and derived visualization examples explicitly select their respective partitions. An unrestricted Browser query can display any partition. A factual provenance link to an evidence span does not verify the underlying engineering claim.

## Publication manifest

Eligible after rights review are the four modules `knowledge_graph/{schema_manager,graph_importer,import_validator,query_policy}.py`, both `.cypher` files under `knowledge_graph/queries/`, four synthetic test modules, this guide, and the README and ignore-rule additions. The source datasets, graph exports, Neo4j store, logs, dumps, ignored credentials, and the detailed `neo4j_import_report.json` and `neo4j_import_validation.json` remain local. Those reports may contain private IDs or diagnostics.
