# Fictional deployment demo graph

## Source and rights decision

This export is built exclusively from original fictional examples in
`pipeline/integration/demo_graph.py`. It reads no collectors, private
datasets, document extracts or historical graph exports. All source URLs
in the demo use `example.org` as synthetic citation identifiers. The
short excerpts are stored in the synthetic source records. These URLs
are placeholders and do not host the cited text.

| Existing source | Treatment for this demo |
| --- | --- |
| NASA LLIS | Excluded. The catalog lists no license. Public visibility alone does not clear lesson excerpts or derivative datasets for provider processing. [NASA LLIS catalog](https://data.nasa.gov/dataset/nasa-engineering-network-lessons-learned) |
| NASA NTRS | Excluded. The STI API terms document conditions for the service and data. Validate attribution and copyright or distribution markings for each document before copying content. [NASA STI API terms](https://sti.nasa.gov/docs/STI_Open_API_Documentation_20210426.pdf) |
| ESA | Excluded. Review the applicable asset and document terms before redistribution or provider processing. [ESA terms](https://www.esa.int/terms-and-conditions/) |
| ISRO | Excluded from this fixture. Its policy allows accurate, acknowledged reproduction of qualifying ISRO material and excludes third-party copyrights. Confirm the specific item and intended provider use before expanding. [ISRO website policy](https://www.isro.gov.in/Website_Policy.html) |
| Wikidata | Excluded to keep the fixture fully fictional. Wikidata's structured data is CC0. Any linked material needs its own rights check. [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) |
| Curated seed, normalized observations, reviewer decisions, PDFs and raw archives | Excluded. Mixed provenance and repository access do not establish authority to publish or send them to Gemini. |

Approval remains required before hosting the fixture or enabling live
Gemini traffic. Confirm project publication ownership, the intended demo
audience, cloud processing terms, and any attribution obligations arising
from future additions. Only fictional fixture inputs and questions may be
used in the restricted demo provider workflow. Keep Gemini disabled when
users might submit confidential or third-party content.

## Offline export and checks

From the repository root:

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pipeline.integration.demo_graph
& $python -m pipeline.integration.import_demo
& $python -m knowledge_graph.graph_importer --input-dir data/demo_graph --dry-run
```

The generator writes to a new directory and refuses to overwrite an
existing export. The output includes nodes, three separate edge partitions,
and the checksummed import manifest. Normal graph validation, manifest
verification, and the common import pipeline are reused. The opt-in demo
importer additionally compares the complete snapshot to the current fixture
before it can open a connection. The generated export is Git-ignored.

## AuraDB instructions for a future approved deployment

1. Provision a separate empty AuraDB demo instance only after approval.
   Copy its secure `neo4j+s://<instance>.databases.neo4j.io` URI, database
   name, and authorized import credentials to an ignored `.env.aura-demo`
   file. Use keys `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and
   `NEO4J_DATABASE`. The importer reads only that file for the destination.
   Keep the development `.env` and local graph separate.
   [Aura application connections](https://neo4j.com/docs/aura/connecting-applications/overview/)
2. After reviewing the export manifest and obtaining explicit upload
   authorization, run the demo importer with its opt-in flag:

   ```powershell
   & $python -m pipeline.integration.import_demo --apply-aura --env-file .env.aura-demo
   ```

   The driver-based import preserves the exact node and relationship
   properties, checks for unexpected existing graph content, and validates
   the result. Use an account authorized to create the schema and write the
   graph. If the tier or account rejects the required permissions, stop and
   resolve that before exposing the demo. The URI and driver TLS support
   match Aura's documented connection method.
   [Neo4j driver TLS](https://neo4j.com/docs/python-manual/current/connect-advanced/)
3. Configure the hosted backend with credentials for the demo graph only.
   Build the frontend with `VITE_ASTRA_FICTIONAL_DEMO=true` for a visible
   disclaimer on every workspace, and start with Gemini disabled. Check
   authenticated readiness and count/partition agreement, review what
   viewers can access, and test backup and restore before enabling access.
   Neo4j 5.27 Aura reports constraint types using property-uniqueness names.
   The schema verifier accepts those names and their older Neo4j equivalents.

## Scenario coverage

| Feature | Fictional scenario |
| --- | --- |
| Failure patterns | A shared guidance subsystem on Survey Arc and Relay Arc groups two separate exercise events. |
| Risk and lesson advisor | Survey Arc retrieves its case and the related Relay Arc case, with source-linked, derived advice. |
| Verification checklist | A simulated telemetry interruption and handover supply two draft checks with attributed source references. |
| Temporal contradiction | Survey Arc has compatible year/day launch precision and competing closing dates in distinct fictional documents. |
| Technology evolution | Compare use of Arc Lifter in ordered launch intervals across the two missions. The graph supplies no lineage or upgrade claim. |
| What-if impact | Guidance unavailability maps to two historical-trace-shaped exercise paths with separate hypothetical conclusions. |
| Coverage and uncertainty | Inspect direct excerpts on an event and unresolved closure observations on Survey Arc. The separate claim remains pending. |

The factual partition means documented **within the fictional exercise**.
It makes no real-world claim. Derived checks, candidate claims and
hypotheses are separately labelled by the existing services.
