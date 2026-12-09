# M10 AuraDB staging and Render cutover

This is a runbook for an approved future release. The existing fictional
Render service and AuraDB instance remain the rollback target and must stay
available during staging.

## 1. Verify and stage the exact graph

From the root of the public checkout, using the project Python 3.11
environment:

```powershell
python -m pipeline.integration.import_public_graph
git check-ignore .env.aura-m10
```

The approved artifact under `data/public_graph` has 490 nodes and 267
relationships. Its graph run ID is
`883510c90b20d36edc1ed5d7fca9e18ff34e9dfdf0f35198b6ab8b553c3a0763`.
Inspect the [source review](public_graph.md) and [attribution](../DATA_SOURCES.md)
and confirm ownership and permission to publish before any remote action.

After approval, create a separate AuraDB instance with an empty user
database. Confirm the new hostname in the Aura console, distinct from the
fictional production instance. Check the plan's instance allowance and cost
before provisioning. If the account cannot run both instances, defer the
cutover while the fictional instance is the only rollback target.
[Connection instructions](https://neo4j.com/docs/aura/connecting-applications/overview/)

```powershell
Copy-Item deploy/aura-m10.env.example .env.aura-m10
```

Edit the ignored file locally with the new TLS driver URI, import username,
password and database name. Verify the console's instance ID and run:

```powershell
$stagingHost = '<staging-id>.databases.neo4j.io'
python -m pipeline.integration.import_public_graph --apply-aura --expected-host $stagingHost
python -m pipeline.integration.import_public_graph --verify-aura --expected-host $stagingHost
```

The importer checks snapshot identity, TLS URI, expected hostname, and
target contents. Repeating it against the exact release performs a
read-only check. Unexpected content stops the import. If a partial load
fails, retain it for diagnosis and use a fresh, separately approved empty
staging database. The importer does not delete records. Verify that the
tier accepts the schema and the database has adequate capacity. Use a
dedicated read-only runtime account where supported. Treat limited
database-role support as a deployment approval item before exposing the app.

## 2. Verify a separate Render preview

Use a separate Render Python Web Service, with auto deploy off, or review
and apply the Blueprint to create the new `astra-kg-real-graph` service.
Never apply it to the fictional fallback during staging. Use the approved
release revision of the personal repository and leave the service root
at the repository root.

| Setting | Value |
| --- | --- |
| Python / Node | `3.11.14` / `24.22.1` |
| Build command | `python -m pip install -r requirements.txt && cd frontend && npm ci --include=dev && npm run build` |
| Start command | `python -m uvicorn backend.app:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1 --limit-concurrency 12 --no-access-log` |
| Health check | `/api/v1/health/live` |
| Frontend | `VITE_API_BASE_URL=/api/v1`, `VITE_ASTRA_REAL_GRAPH=true`, `VITE_ASTRA_FICTIONAL_DEMO=false`, `VITE_ASTRA_PUBLIC_DEMO=true` |
| Backend | `ASTRA_API_SERVE_FRONTEND=true`, `ASTRA_API_MODE=public-demo`, `ASTRA_API_ENABLE_GEMINI=false`, empty `ASTRA_API_CORS_ORIGINS` |
| Host validation | `ASTRA_API_ALLOWED_HOSTS` contains the actual preview hostname and, later, any production custom hostname |
| Limits | `ASTRA_API_QUERY_TIMEOUT=5`, `ASTRA_API_REQUESTS_PER_MINUTE=60`, `ASTRA_API_CHAT_PER_MINUTE=4` |
| Credentials | `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and `NEO4J_DATABASE` from the staged instance, entered server-side |

Render supplies `PORT`. Leave `GEMINI_API_KEY` and
`ASTRA_API_ACCESS_TOKEN` unset. The Blueprint retains
`GEMINI_TIMEOUT_SECONDS=25` as an unused provider setting with Gemini off.
[Render Web Services](https://render.com/docs/web-services)

Check the preview over HTTPS without a token, substituting its hostname:

```powershell
$base = 'https://<preview-service>.onrender.com'
Invoke-RestMethod "$base/api/v1/health/live"
Invoke-RestMethod "$base/api/v1/health/ready"
Invoke-RestMethod "$base/api/v1/dashboard/stats"
Invoke-RestMethod "$base/api/v1/missions/search?q=Chandrayaan"
Invoke-RestMethod "$base/api/v1/chat" -Method Post -ContentType 'application/json' -Body '{"question":"Tell me about Mars Climate Orbiter"}'
```

Check the exact counts and partitions against the manifest, the real-data
notice on all six workspaces, navigation and search, the seven intelligence
cases, same-origin API access, and deterministic cited chat. Review how the
UI handles unavailable excerpts and conflicting observations before going
live.

## 3. Cut over or roll back

1. Record the currently deployed fictional revision, service URL, and
   environment setting names in the operator's secure notes. Keep credentials
   in their existing secret store. Leave both services and both databases
   running during the switch.
2. After approval and a passing preview, change the portfolio link to the
   new service URL, or move a custom domain from the fictional service to
   the verified service and add that hostname to its host allowlist. Leave
   the old default Render URL available. If the original default Render URL
   must be retained, use a separately approved manual deploy of the release
   revision on the old service with the new Aura settings and rebuild the
   frontend with the real-data flags. Never import the new graph into the
   fictional database.
3. Check the production URL with the same commands and UI checks. If
   readiness, counts, the notice, or citation checks fail, point the portfolio
   link or custom domain back to the original fictional service. For an
   in-place deploy, restore the original fictional Neo4j settings, set
   `VITE_ASTRA_FICTIONAL_DEMO=true` and `VITE_ASTRA_REAL_GRAPH=false`,
   and manually deploy the prior revision. A Render deploy rollback must be
   paired with restoring the matching environment settings. Confirm the
   fictional notice and its 22 nodes and 22 relationships after rollback.
   [Render deploys and rollback](https://render.com/docs/deploys)
