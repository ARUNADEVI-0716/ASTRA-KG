# Local Neo4j setup

ASTRA-KG uses Neo4j Community Edition **5.26.34 LTS** and the official Python driver **6.4.0** for this milestone. The standalone Windows ZIP reuses a compatible Java installation and runs in a regular console. Neo4j Desktop adds a GUI and bundles its own runtime. Docker requires a container runtime. Neither is needed for this setup. [Neo4j database releases](https://neo4j.com/release-notes/database/) · [Windows setup](https://neo4j.com/docs/operations-manual/current/installation/windows/) · [Java requirements](https://neo4j.com/docs/operations-manual/current/installation/requirements/) · [Python driver compatibility](https://neo4j.com/docs/python-manual/current/install/)

## After local setup approval

From the repository root in PowerShell, download the official Windows Community ZIP and extract it into a per-user directory outside both repositories. Compare the ZIP SHA-256 against the matching file from Neo4j's distribution server. The guard below protects an existing installation. Set the current shell's `JAVA_HOME` to your installed JDK 21 directory before running these commands.

```powershell
$install = Join-Path $env:LOCALAPPDATA 'ASTRA-KG'
$env:NEO4J_HOME = Join-Path $install 'neo4j-community-5.26.34'
if (-not $env:JAVA_HOME) { throw 'Set JAVA_HOME to your installed JDK 21 directory.' }
& "$env:JAVA_HOME\bin\java.exe" -version
if (Test-Path -LiteralPath $env:NEO4J_HOME) { throw 'Neo4j target already exists.' }
if (Get-NetTCPConnection -State Listen -LocalPort 7474,7687 -ErrorAction SilentlyContinue) {
    throw 'A Neo4j port is already in use.'
}
New-Item -ItemType Directory -Force -Path $install | Out-Null
$zip = Join-Path $install 'neo4j-community-5.26.34-windows.zip'
$url = 'https://dist.neo4j.org/neo4j-community-5.26.34-windows.zip'
Invoke-WebRequest -Uri $url -OutFile $zip
$checksum = "$zip.sha256"
Invoke-WebRequest -Uri "$url.sha256" -OutFile $checksum
$expectedHash = ((Get-Content -LiteralPath $checksum -Raw).Trim() -split '\s+')[0]
if ($expectedHash -notmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash -LiteralPath $zip).Hash -ne $expectedHash) {
    throw 'Neo4j archive checksum verification failed.'
}
Expand-Archive -LiteralPath $zip -DestinationPath $install
notepad "$env:NEO4J_HOME\conf\neo4j.conf"
```

In the new installation's `neo4j.conf`, set each of these keys once. This development profile allocates 256 MiB initial heap, 512 MiB maximum heap, and 256 MiB page cache. JVM and operating-system overhead are additional. Both enabled connectors are loopback-only and authentication is enabled. [Configuration reference](https://neo4j.com/docs/operations-manual/current/configuration/configuration-settings/) · [Memory configuration](https://neo4j.com/docs/operations-manual/current/performance/memory-configuration/)

```text
server.default_listen_address=127.0.0.1
server.default_advertised_address=localhost
server.http.enabled=true
server.http.listen_address=127.0.0.1:7474
server.https.enabled=false
server.bolt.enabled=true
server.bolt.listen_address=127.0.0.1:7687
dbms.security.auth_enabled=true
server.memory.heap.initial_size=256m
server.memory.heap.max_size=512m
server.memory.pagecache.size=256m
```

Start in the same PowerShell window. To stop, press **Ctrl+C in that server console** and wait for shutdown.

```powershell
& "$env:NEO4J_HOME\bin\neo4j.bat" console
```

Open a second PowerShell window at the repository root. Confirm the ports are bound to loopback, then open the local Browser.

```powershell
Get-NetTCPConnection -State Listen -LocalPort 7474,7687 | Select-Object LocalAddress,LocalPort
Start-Process 'http://localhost:7474/browser/'
```

On a new installation, sign in to Neo4j Browser using the initial `neo4j` account and complete the first-login password change privately. Use `bolt://localhost:7687` for Browser connectivity and the `neo4j` user database. Keep the HTTP and Bolt ports local. [First-login password behavior](https://neo4j.com/docs/operations-manual/current/authentication-authorization/manage-users/) · [Neo4j Browser connection](https://neo4j.com/docs/browser/legacy/operations/dbms-connection/)

## Python connectivity

Create a local Python environment if you do not already have one. Check that `python --version` reports Python 3.11. Use the environment's interpreter directly, which avoids changing PowerShell's execution policy.

```powershell
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item .env.example .env }
notepad .env
```

Enter the new Neo4j password only in ignored local configuration. The four `NEO4J_*` environment variables take precedence over the repository's `.env`. The file accepts literal values after `=`; surrounding single or double quotes preserve leading or trailing whitespace. It does not evaluate code, expand variables or strip inline comments.

```powershell
& .\.venv\Scripts\python.exe -m knowledge_graph.health_check --report
& .\.venv\Scripts\python.exe -m knowledge_graph.smoke_test --run --report
& .\.venv\Scripts\python.exe -m unittest discover -s tests
```

The read-only health check verifies authentication and connectivity, then runs a parameterized query on the configured database. Its JSON includes server version, database name, and measured client-side connectivity and query latency. The connection times out after five seconds per socket connect with a ten-second acquisition budget. Exit code 0 indicates success, 2 configuration errors, 3 missing driver, 4 authentication or permission failure, 5 unavailable server or database, 6 timeout, 7 database-name errors, and 8 other operational errors.

The smoke test requires an explicit `--run` and a direct loopback Bolt URI pointing at a user database. It creates, reads, and removes two uniquely tagged synthetic nodes and one relationship in one managed transaction. Cleanup is restricted to the assigned run ID and returned element IDs. A failed assertion aborts the transaction. The default CLI mode leaves writes disabled.

Both CLIs accept `--env-file` and optional `--report [PATH]`. With no report path they write to stdout only. With bare `--report`, the report is stored at the ignored path `data/evaluation/neo4j_connectivity_report.json`. A later smoke run replaces the previous report with its own health and smoke results. The offline tests use mocks and need no database or driver import. A passing live health check and smoke test are the next validation gates before graph ingestion.

## Publication manifest

After rights review, eligible files are `knowledge_graph/{__init__,config,connection,health_check,smoke_test}.py`, the three `tests/test_neo4j_*.py` modules, this guide, dependency and template changes, and the README and ignore-rule updates. Keep `.env`, local installations and stores, dumps, backups, logs, detailed reports, and private graph exports local.
