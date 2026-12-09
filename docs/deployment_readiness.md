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

Follow the [M10 staging, cutover and rollback runbook](m10_cutover.md) for the real-mission release. The [fictional demo graph guide](demo_graph.md) describes the existing fallback deployment.

## Recommended small-demo architecture

Host the React build and FastAPI on one Render Python Web Service.
The browser talks to the API on the same HTTPS origin. AuraDB remains a
separate service and must contain only the graph approved for that environment.
Render Free has ephemeral storage and may sleep after inactivity.
[Render Free tier](https://render.com/docs/free) · [AuraDB limits](https://neo4j.com/docs/aura/quotas-and-limits/)

## Backend configuration

Use `deploy/backend.env.example` and the server environment. Point
the public service exclusively at the separately approved staging or production
AuraDB database with a verified TLS URI. Use a separate runtime account
with read-only database privileges where the Aura tier supports it.
Never point a public deployment at the development graph.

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

Render supplies `PORT`. In the service environment, enter
`ASTRA_API_ALLOWED_HOSTS` (include the actual Render hostname) and
`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE`
for the corresponding M10 or fictional Aura instance. Keep credentials server-side.
The Blueprint sets `ASTRA_API_MODE=public-demo`,
`ASTRA_API_SERVE_FRONTEND=true`, `ASTRA_API_ENABLE_GEMINI=false`, and
empty `ASTRA_API_CORS_ORIGINS`. Do not set `ASTRA_API_ACCESS_TOKEN` in
this mode. Incompatible public settings fail at startup. Use the
platform liveness probe `/api/v1/health/live` and check
`/api/v1/health/ready` separately.

Public-demo mode exposes the read-only API anonymously. It requires a
host allowlist and rejects foreign browser origins. API documentation
stays disabled and POST bodies are capped at 16 KiB. One worker admits
up to 60 API requests per minute, including at most four chat requests,
with a server concurrency limit of 12. These are shared process-wide
limits, independent of IP or forwarded headers. They reset on restart
and protect capacity, without guaranteeing each viewer a quota. The
cheap liveness probe and static assets bypass API admission. Configure
platform edge limits if traffic grows. Chat uses deterministic GraphRAG.

For private access, set `ASTRA_API_MODE=production`, create a random
URL-safe `ASTRA_API_ACCESS_TOKEN` server-side and rebuild with
`VITE_ASTRA_PUBLIC_DEMO=false`. Enter the token via **Workspace access**.
Private mode retains the token check and can use configured HTTPS CORS
origins and optional Gemini. Keep secrets out of frontend variables.

## Frontend configuration

The public Blueprint sets `VITE_API_BASE_URL=/api/v1`,
`VITE_ASTRA_REAL_GRAPH=true`, `VITE_ASTRA_FICTIONAL_DEMO=false`, and
`VITE_ASTRA_PUBLIC_DEMO=true`. All six workspaces share the same origin and
display the corresponding dataset notice. No viewer-token entry is required. The app serves the built
shell and assets, with HTML fallback for workspace navigation. Missing
assets and API routes keep their normal error responses.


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
