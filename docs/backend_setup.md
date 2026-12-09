# FastAPI backend

The local backend adapts the existing read-only Neo4j query, evidence,
intelligence and GraphRAG services. It opens one Neo4j driver per application
lifespan, closes it on shutdown, and uses database-scoped read transactions.
Synchronous endpoints run in FastAPI's worker thread pool. No API route
accepts credentials or free-form database queries.

## Start locally

Use the project Python 3.11 virtual environment and a populated local
Neo4j graph. Install the declared dependencies into that environment, then
start the API from the repository root.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000
```

Open [interactive API documentation](http://127.0.0.1:8000/docs) or
[OpenAPI JSON](http://127.0.0.1:8000/openapi.json). The API listens on
loopback in this setup and has no user authentication.

Keep database credentials in the ignored `.env` using the existing Neo4j
settings. Optional settings:

- `ASTRA_API_CORS_ORIGINS` is a comma-separated list of exact browser origins.
  When unset, cross-origin browser calls are not enabled. CORS does not
  replace authentication.
- `ASTRA_API_QUERY_TIMEOUT` defaults to five seconds per query-service
  transaction and accepts values from 1 to 30. One HTTP request can use
  several bounded transactions.
- `ASTRA_API_ENABLE_GEMINI` defaults to `false`. Enable only when the
  question and retrieved option summaries may be transmitted. A configured
  provider uses the server-side `GEMINI_API_KEY` and `GEMINI_MODEL`. The
  assistant uses deterministic rendering if Gemini is unavailable or its
  answer plan fails validation.

For the single-service portfolio demo, use `ASTRA_API_MODE=public-demo`
with frontend serving enabled, an exact host allowlist, empty CORS,
and no viewer token or Gemini. The demo uses deterministic GraphRAG.
The token-protected hosted mode remains `ASTRA_API_MODE=production`.
See [deployment settings](deployment_readiness.md#backend-configuration).

## Routes

All paths below are relative to `/api/v1`. Use canonical graph identifiers
in clients after a search, especially when a name contains a slash.

| Method and path | Contract |
| --- | --- |
| `GET /missions/search` | `q`, optional `mode`, `offset`, `limit`. Returns Mission results and pagination metadata. |
| `GET /missions/{entity}/profile` | Profile, factual relationships and source observations. |
| `POST /missions/compare` | JSON `entities` list of two to five distinct missions. Returns per-field comparisons. |
| `GET /graph/visualization`, `GET /graph/neighbors` | `entity`, optional `depth`, `limit`, `direction`, repeated `relationship_types` and `node_labels`. Returns stable node and edge IDs for visualization. |
| `POST /graph/paths` | JSON `start`, `target`, optional `depth`, `limit`, `direction`, `relationship_types`, `include_coverage`. Returns ordered paths, participating nodes and edges, and optional evidence coverage. |
| `GET /intelligence/patterns` | Optional `subsystem`. Returns derived recurring-failure groupings. |
| `GET /intelligence/advisor`, `GET /intelligence/checklist` | `entity`, optional `limit`. Returns relevance-ranked advice or draft verification checks. |
| `GET /intelligence/temporal` | `entity`. Returns date comparisons and unresolved findings. |
| `POST /intelligence/technology` | JSON `entities` list. Returns observed technology use and chronology. |
| `GET /intelligence/impact` | `subsystem`, optional `scenario` of `degradation` or `unavailability`. Returns labelled qualitative hypotheses. |
| `GET /intelligence/uncertainty` | `identifier`, optional `kind`. Returns coverage, missing references and verification status. |
| `POST /chat` | JSON `question` and optional prior `context`. Returns statements, citations, paths, uncertainty and clarification options. |
| `GET /evidence/{identifier}`, `GET /provenance/{identifier}`, `GET /conflicts/{identifier}` | Optional `kind` of `node`, `relationship`, or `claim`, and optional `limit`. Citation data is returned by evidence and provenance views. |
| `GET /dashboard/stats` | Counts graph nodes, relationship partitions, claim statuses and conflict statuses. |
| `GET /health/live`, `GET /health/ready` | Process liveness and an actual Neo4j read probe, respectively. |

Query routes return `{status,data,metadata}`. The metadata includes the
applied trust policy, elapsed milliseconds and a truncation flag.
Intelligence items retain feature-specific traces and classification.
Factual graph routes exclude candidate and derived relationships.
Intelligence and audit routes may explicitly return derived advice or
candidate provenance under their own labels. Treat source text as data
when rendering it.

Search uses a bounded ranked window of 100 candidates. Follow
`data.next_offset` until it is null. `window_exhausted` signals the API window
ended while the service reported more results. Traversal is limited to
three hops, with up to 100 neighborhood edges and up to 20 paths. Coverage
requests can return up to five paths. Audit views expose up to 30 items
and report truncation. These caps are intentional and do not imply
complete graph coverage.

Errors use `{error:{code,message,details}}`. Unresolved single-record
queries return HTTP 404 or 409, malformed requests return 422, and invalid
query arguments return 400. Database unavailability and timeouts map to
503 and 504. A valid search can return an empty page. A valid chat request
can return `clarification` or `abstained` with HTTP 200. The API does not store
chat sessions. Return the supplied context on the next request and keep
each context scoped to its conversation.

## Example requests

Replace the fictional identifiers with values returned by your local search.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
Invoke-RestMethod "$base/missions/search?q=Fixture&limit=5"
Invoke-RestMethod "$base/dashboard/stats"
$path = @{ start = 'fixture-alpha'; target = 'fixture-beta'; depth = 2; include_coverage = $true }
Invoke-RestMethod "$base/graph/paths" -Method Post -ContentType 'application/json' -Body ($path | ConvertTo-Json)
$chat = Invoke-RestMethod "$base/chat" -Method Post -ContentType 'application/json' -Body (
    @{ question = 'When did Fixture Alpha launch?' } | ConvertTo-Json)
Invoke-RestMethod "$base/chat" -Method Post -ContentType 'application/json' -Body (
    @{ question = 'And what launch vehicle launched it?'; context = $chat.context } | ConvertTo-Json -Depth 10)

& $python -m unittest discover -s tests
```

## Publication manifest

Eligible for review are `backend/app.py`, `backend/models.py`,
`backend/services.py`, the dashboard aggregation additions to
`knowledge_graph/entity_queries.py` and `knowledge_graph/query_service.py`,
`tests/test_backend_api.py`, this guide, and M7 changes in
`requirements.txt`, `.env.example` and README. Apply only M7 changes
to shared files. The API tests and examples use fictional inputs.

Exclude actual `.env` files, credentials, private graph and source data,
database files, live responses and local runs. Preserve existing licensing
and attribution documentation.
