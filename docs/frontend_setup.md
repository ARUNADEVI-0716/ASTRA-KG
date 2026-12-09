# Interactive frontend

The M8 workspace uses React, TypeScript, Vite, Tailwind CSS and Cytoscape.js.
Every analysis result and graph counter comes from the existing FastAPI API.

## Local startup

Use Node.js 22.12 or newer and the existing Python 3.11 project environment.
With the local Neo4j graph already online, run the backend from the repository
root in one PowerShell window.

```powershell
& .\.venv\Scripts\python.exe -m uvicorn backend.app:create_app --factory --host 127.0.0.1 --port 8000
```

In another window, run the frontend:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open [the local workspace](http://127.0.0.1:5173). Vite proxies the API through
the same origin to port 8000. The browser does not receive database or
provider credentials. For a separately served frontend, set
`VITE_API_BASE_URL` before building to the API's public browser-accessible
base path, including `/api/v1`, and allow that origin in the backend's CORS
configuration. Use no credentials in Vite variables.

```powershell
npm run typecheck
npm run lint
npm run build
npm run preview
```

For hosted use, the [single-service Render configuration](deployment_readiness.md)
builds this app and serves it through FastAPI on the same origin as
`/api/v1`. Use `VITE_ASTRA_REAL_GRAPH=true` and `VITE_ASTRA_FICTIONAL_DEMO=false` for the M10 graph. Use the opposite settings for the fictional rollback. These are build-time flags.

## Pages and API coverage

| Page | API routes |
| --- | --- |
| Overview and connection indicator | Dashboard statistics, liveness, readiness |
| Mission Explorer | Mission search, profile, comparison |
| Knowledge Graph | Visualization, neighbors, bounded paths with evidence coverage |
| Engineering Intelligence | Patterns, advisor, checklist, temporal, technology, impact and uncertainty |
| GraphRAG Assistant | Chat with the returned in-session context |
| Evidence Explorer | Evidence, provenance and unresolved conflicts |

The graph offers mouse and touch navigation plus accessible list-based node
and relationship selection. Path results retain the backend's bound and
evidence coverage. The assistant exposes clickable citations and graph paths.
Derived advice, hypotheses, and candidate review statuses retain their
labels. Relevance is not failure probability. Chat context remains in the
open page and resets on reload or when starting a new conversation. The
interface uses the backend's configured Gemini behavior or deterministic
fallback. Current layouts are bounded by the graph query limits and do not
replace a full data export or an engineering review interface.

## Publication manifest

Eligible for review are the frontend source tree, build and lint
configuration, the dependency lockfile when generated, the generated
orbital illustration in `frontend/public/orbital-banner.jpg`, and the
frontend portions of README, this guide and the ignore rules. The banner
is an illustration and is not source evidence.

Exclude installed dependencies, build caches, build output, local
environment files, credentials, `frontend/artifacts/` screenshots containing live
results, private datasets and real evidence excerpts. Preserve the
existing licensing and attribution documentation.
