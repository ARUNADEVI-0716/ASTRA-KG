# Deployment readiness

## Scope

Run the full development graph locally when any source material lacks
permission for external hosting. For a hosted demo, create a separate
graph from cleared or fictional inputs. A private repository or a
viewer token does not grant permission to upload third-party material.
Review individually which records, excerpts, derivatives and metadata
may be stored with a hosting provider and returned by the evidence,
provenance, intelligence and chat endpoints. Keep raw archives, private
review data, PDFs, backups and the development graph off the hosting
platform. Preserve the applicable source attribution.

See the [fictional demo graph guide](demo_graph.md) for rights review, offline generation and the opt-in AuraDB importer.

## Recommended small-demo architecture

Host the React build and FastAPI on one Render Python Web Service.
The browser talks to the API on the same HTTPS origin. AuraDB remains a
separate service and must contain only the approved fictional graph.
Render Free has ephemeral storage and may sleep after inactivity.
[Render Free tier](https://render.com/docs/free) · [AuraDB limits](https://neo4j.com/docs/aura/quotas-and-limits/)

## Backend configuration

Use the server variables in `deploy/backend.env.example`. Generate a
random viewer token privately with Python's `secrets.token_urlsafe(32)`
and store it in the backend secret manager. Use the database provider's
verified TLS URI, separate admin and read-only runtime credentials where
supported, and the exact frontend HTTPS origin and API host names.
Where the database plan cannot restrict a runtime credential to read
access, keep all admin-only data in a different graph and review the
credential risk before enabling shared access.

The repository-root [Render Blueprint](../render.yaml) configures one Free
Python Web Service with Python 3.11.14 and Node 24.22.1 selected. The
Python native environment includes npm. Auto-deploy is off. Use the
repository root for these commands. [Render runtimes](https://render.com/docs/native-runtimes)

```sh
# Build command
python -m pip install -r requirements.txt && cd frontend && npm ci --include=dev && npm run build
# Start command
python -m uvicorn backend.app:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1 --limit-concurrency 12 --no-access-log
```

Render supplies `PORT`. Enter `ASTRA_API_ACCESS_TOKEN`,
`ASTRA_API_ALLOWED_HOSTS` (include the actual Render hostname), and
`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE`
in the service environment. Keep the existing Aura demo database
configuration. The Blueprint enables production and frontend serving,
sets the hosted limits, leaves CORS empty for same-origin use, and keeps
Gemini disabled. Existing opt-in Gemini settings remain server-side,
including the configurable timeout. The Blueprint supplies 25 seconds.

Configure the platform probe for `/api/v1/health/live`. After publishing
an approved graph, test authenticated `/api/v1/health/ready` separately.
Do not expose Bolt from the local development machine. Put HTTP behind
the platform TLS edge. Configure edge request-size, connection and
anonymous rate controls appropriate to the host.

Production mode requires the explicit host allowlist and bearer token,
disables interactive API documentation, caps POST bodies at 16 KiB, and
accepts only the configured HTTPS cross-origins. All API routes except the
minimal liveness check require authentication. Hosted API replies are
marked non-cacheable. The default admission caps are 120 authenticated
requests and eight chat requests per minute per process. These are shared
quotas across viewers, reset on restart, and do not rely on client IP or
forwarded headers. This is a small trusted demo access scheme. Use a
managed identity gate and shared rate limiting before admitting public
users or scaling beyond one process. Rotate the shared token after
disclosure or when audience membership changes.

## Frontend configuration

The Blueprint builds React with `VITE_API_BASE_URL=/api/v1` and
`VITE_ASTRA_FICTIONAL_DEMO=true`. FastAPI serves only the built shell and
assets publicly, with HTML fallback for SPA navigation. The API keeps
its production token, host allowlist and request limits. A missing asset
or API route never receives the SPA shell. No viewer token or credentials
belong in a Vite variable. Enter the viewer token in **Workspace access**
after loading the site. Its value stays in page memory.


## Validation and manual approval

- The local GraphRAG benchmark inputs and expected answers remain in the
  ignored development directory. Run it with the existing benchmark CLI.
- To validate the configured provider with fictional data only, run
  `python -m retrieval.gemini_smoke`. It checks the same transport and
  local citation-plan validation used by chat. Configure `GEMINI_TIMEOUT_SECONDS` from 1 to 30. Local default is 10 seconds and the hosted example uses 25 seconds. This setting controls Gemini HTTP socket operations and is independent of Neo4j query timeouts. Run live provider tests on
  graph-derived summaries only after reviewing their processing rights.
- Before hosting, approve publication ownership and the complete demo
  graph, choose a budget, provision accounts, set secrets and domain
  origins, import only the approved graph, and verify backup/restore and
  authenticated readiness. Real platform TLS, cold-start behavior, and
  database resource headroom need checks after authorization.

## Validation summary

- Local production-mode checks covered all six workspaces, seven
  intelligence features, and 20 API routes. The Python suite passed
  170 tests and the frontend build and lint passed.
- The unchanged GraphRAG benchmark passed 16/16 retrieval, 15/16
  answer-grounding and 12/12 cited-answer validity checks. The remaining
  path answer disclosed that bounded traversal was incomplete.
- Live validation with fictional content accepted a constrained Gemini answer plan
  and checked its exact citation bindings. A 25-second timeout was validated.
- Locally injected malformed output, an unlisted citation, extra prose,
  and a transport outage each returned the same local answer and
  citations. No live graph data was sent for this provider validation.

## Public-safe publication manifest

Eligible for later review:

- `backend/security.py` and the M9 portions of `backend/app.py` and
  `backend/services.py`.
- The M9 portions of `frontend/src/api.ts` and `frontend/src/main.tsx`.
- `retrieval/gemini_smoke.py`, the configurable timeout in `retrieval/gemini_provider.py`, and the named-endpoint change in
  `retrieval/graph_rag.py`.
- `tests/test_hosted_api.py` and the fictional endpoint regression in
  `tests/test_graph_rag.py`.
- `deploy/backend.env.example`, the placeholder additions to
  `.env.example`, this guide and related README and GraphRAG guide updates.

Exclude credentials, actual environment files, model and hosting account
identifiers, private benchmark inputs, live payloads or logs, screenshots,
database exports, private data and source excerpts. Transfer M9 changes
only and preserve existing licensing and attribution. Deployment and
publication approvals remain separate.
