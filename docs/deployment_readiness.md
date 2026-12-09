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

## Recommended small-demo architecture

| Component | Option | Limits and cost |
| --- | --- | --- |
| React | Cloudflare Pages, build in `frontend` | Free tier. 500 builds/month, one simultaneous build per account. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) |
| FastAPI | Render web service | Free tier has 512 MB RAM and 0.1 CPU. It sleeps after 15 minutes without traffic and its filesystem is ephemeral. Starter starts at USD 7/month for 512 MB and 0.5 CPU. [Free tier](https://render.com/docs/free) · [Compute plans](https://render.com/docs/compute-plans) · [Starter price](https://render.com/hosting/docker) |
| Neo4j | AuraDB Free for the separate cleared graph | Persistent managed storage up to 1 GB, 200,000 nodes and 400,000 relationships, no uptime SLA, on-demand backup with one retained backup. Inactivity pauses can disrupt demos. Retain a separate approved export. [Quotas and backups](https://neo4j.com/docs/aura/quotas-and-limits/) · [Inactivity pauses](https://neo4j.com/free-graph-database/) |
| Gemini | Optional Gemini 3.5 Flash-Lite, configurable | Free tier is subject to availability and quota. Paid standard pricing is USD 0.30 per million input tokens and USD 2.50 per million output tokens, including thinking tokens. Review processing terms and keep Gemini off for uncleared inputs. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) |

The freemium combination can cost USD 0/month within quotas with Gemini
disabled. An always-on Render API starts at USD 7/month while Pages and
Aura remain on free tiers. That removes the API sleep only. Usage charges,
tax, a custom domain, paid database uptime and backups are separate.
A single existing private machine avoids third-party dataset transfer and
remains the recommended option for the complete development data. If
hosting on a VM instead, budget for storage, backups, OS and database
patching, and JVM overhead. Do not put a Neo4j database on ephemeral
application storage.

## Backend configuration

Use the server variables in `deploy/backend.env.example`. Generate a
random viewer token privately with Python's `secrets.token_urlsafe(32)`
and store it in the backend secret manager. Use the database provider's
verified TLS URI, separate admin and read-only runtime credentials where
supported, and the exact frontend HTTPS origin and API host names.
Where the database plan cannot restrict a runtime credential to read
access, keep all admin-only data in a different graph and review the
credential risk before enabling shared access.

Build with `python -m pip install -r requirements.txt` on Python 3.11.
For Render or another POSIX managed host with a TLS proxy, use one worker:

```sh
python -m uvicorn backend.app:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --limit-concurrency 12 --no-access-log
```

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

In the static-site build set `VITE_API_BASE_URL` to the full HTTPS browser
API base, such as `https://api.example.org/api/v1`. Build from `frontend`
with `npm ci && npm run build` and publish only `dist`. No Vite variable
should contain a secret. Provide the viewer token separately to approved
testers. They enter it from **Workspace access**. It remains in page
memory and can be cleared without signing into any external service.
The initial API challenge reveals no graph data. Do not share a browser
session between viewers.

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
