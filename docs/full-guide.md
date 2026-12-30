# AgentFlow 0.5 — Full local setup and operations guide

All commands in this guide are run from the repository root unless a different directory is explicitly specified.

Persistent workflow engine: FastAPI · LangGraph · PostgreSQL · Redis · Celery

This cumulative project includes all four prior parts and a real, opt-in live internship search and Gemini analysis workflow. Demo mode remains available for offline durability tests.

## Upgrade from Part 4 (Windows)

Stop submitting new runs and let active workflows finish before upgrading. Extract this archive into a **new folder**. Keep the original project folder as a backup. In Windows PowerShell, from the new extracted AgentFlow directory:

```powershell
# Preserve your existing ports (including API_PORT=8001) and database passwords.
if (!(Test-Path .env)) { Copy-Item "$HOME\Downloads\AgentFlow-Part-4\AgentFlow\.env" .env }
notepad .env
```

If your prior project is somewhere else, substitute its real path. For a first installation, instead copy .env.example to .env. Append the following lines to .env (use your own key, never paste it into chat or a repo):

```dotenv
GEMINI_API_KEY=YOUR_REAL_KEY_HERE
GEMINI_MODEL=gemini-3.5-flash-lite
```

Get your key from https://aistudio.google.com/apikey. A valid model and quota/billing may be required; verify in your own account. The API key is separate from any ChatGPT subscription. This project does not create or collect keys. Do not paste a placeholder key.

```powershell
docker compose up -d --build
docker compose ps -a
```

No `docker compose down -v` is needed. Compose project name remains `agentflow`; using the same Docker context and existing volumes preserves the run history and credentials. Existing demo request fingerprints and database schema are compatible. Do not run old and new versions simultaneously. Dashboard: http://localhost:5173; API at http://localhost:8001/docs if your preserved API_PORT is 8001.

## Live internship workflow

1. Select **New workflow → Live · actual job boards + Gemini**.
2. Enter your actual name, graduation year, skills, education/experience/project evidence (one factual line each), and preferred locations.
3. Confirm sending skills, evidence, graduation year, locations and fetched job descriptions to Gemini. The candidate name is kept local; do not include personal contact information or secrets in evidence fields. Stored candidate data, provider responses and results live in the local database.
4. Start the workflow. The planner persists the selected board configuration and model. Three Celery search batches fetch public Greenhouse, Lever, and Ashby postings in parallel; the fan-in deduplicates technical internships and pre-ranks up to 100 by location and skill matches.
5. Gemini evaluates available JDs in bounded batches of 20, including eligibility and compensation uncertainty. It selects up to ten role-specific drafts and ranks the candidate's **supplied** evidence. The résumé output keeps original facts verbatim rather than asking models to invent claims.
6. From Workflow output, open employer posting links, inspect all analyzed records and source coverage, download individual plain-text resume drafts, or export all results as JSON. No application is submitted. Review and format drafts before using them.

Public boards are not a complete job-search index: no LinkedIn/Internshala scraping, private postings, guaranteed paid jobs, or guaranteed 100 relevant listings. The search target is 100 candidate postings, not a claim that all qualify; eligible/paid unknown are explicit, and postings may close. Configure your own preferred employers with `LIVE_JOB_BOARDS=greenhouse:board,lever:board,ashby:board` (up to 60). The board tokens are the public URLs' employer identifiers, not login credentials. A default set of public employer boards is supplied; coverage is reported, not filled with fake jobs.

Optional `LLM_INPUT_USD_PER_MILLION` and `LLM_OUTPUT_USD_PER_MILLION` values enable a rough estimate using your verified model rates. Otherwise cost is unknown. Usage counts are provider-reported for accepted responses; retries interrupted before a response can incur unrecorded charges. The service does not claim live accuracy without ground-truth labels. Skills/project selection is checked against supplied evidence, not a verification of real experience.

Demo mode is still available without credentials and uses the original fixtures. Fault injection deliberately applies only to demo mode; an ordinary live worker crash still uses the same database checkpoint/lease recovery. Previously validated LLM subcalls are cached as additional successful idempotency records per workflow/node/request hash and reused after retry. A crash between the provider accepting a request and recording its result can still cause a duplicate charged call; external exactly-once billing is not guaranteed.

See [live-integration.md](live-integration.md) for API contract, official provider documentation and verification scope.

## Quick start (Docker Compose v2)

Download and extract the archive **first**. Open the extracted AgentFlow folder containing docker-compose.yml, .env.example, backend and frontend. Do not create an empty AgentFlow directory. Keep existing .env values; do not overwrite secrets or delete volumes.

Windows PowerShell:

```powershell
# Run these commands only inside the extracted folder.
Get-ChildItem -Force
if (!(Test-Path docker-compose.yml)) { throw "Open the extracted AgentFlow folder first." }
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs -f api dispatcher coordinator worker frontend
```

Alternatively, run `.\Start-AgentFlow.ps1` from the extracted folder. It checks the file location, Docker Compose and .env before bringing up the stack. Linux/macOS/WSL: use `test -f .env || cp .env.example .env` and the Docker Compose commands. Stop following the logs with Ctrl+C; containers continue running. The one-shot init service provisions native LangGraph tables in its own schema, then exits successfully. API health should become ready. The Compose setup defaults to local-only published ports.

Open **http://localhost:5173** for the AgentFlow dashboard (or the FRONTEND_PORT configured in .env). Open **http://localhost:8000/docs** for Swagger API UI. `GET /health/ready` checks PostgreSQL and Redis. If you ran Part 1 previously with the same Compose project/database volume, its schema is reused. Initialization SQL only runs for a fresh PostgreSQL volume. For normal shutdown: `docker compose down`. Do not run `docker compose down -v` unless you intend to delete persisted workflow/checkpoint data.

## Run the demo

The **demo mode** uses 100 deterministic, synthetic internship listings (40 / 30 / 30), a default demo candidate profile, and grounded résumé templates. It does not scrape real jobs or call an LLM; no external API credentials are required. The candidate may supply a custom profile. These are draft resume JSON objects, not fabricated experience or PDF resumes.

In Swagger, call **POST /api/v1/workflows** with:
- Header Idempotency-Key: choose a unique string, e.g. `demo-normal-1`.
- Body: `{}` (the default task and candidate profile).

Response: HTTP 202, workflow ID. Open GET /api/v1/workflows/{workflow_id} to see status, checkpoints, attempts, metrics and the final output. GET /api/v1/metrics shows dashboard KPI data.

PowerShell:

```powershell
$wf = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/workflows -Headers @{"Idempotency-Key"="demo-$(New-Guid)"} -ContentType application/json -Body '{}'
$wf
Invoke-RestMethod "http://localhost:8000/api/v1/workflows/$($wf.id)"
```

### Test automatic retry

POST with body `{"fail_once_node":"analysis"}` and a new idempotency key. This requires DEMO_CRASH_ENABLED=true; the injected temporary error is persisted, then retried with backoff. Expected: analysis attempt_count=2, others=1.

### Test the crash path

POST with body `{"crash_on_resume":true}` and a new idempotency key, or POST /api/v1/workflows/{id}/simulate-crash before Resume starts. This requires DEMO_CRASH_ENABLED=true. The coordinator worker's prefork child process prepares the first resume draft in memory, records the crash-point marker, then exits with code 86 before committing a Resume checkpoint. The API, broker and PostgreSQL stay up. After the lease expires, the dispatcher fences the old attempt and wakes the same graph thread, which resumes from its durable state. Manual POST /api/v1/workflows/{id}/resume is a safe additional wake-up, not a way to preempt a healthy worker. Recovery is automatic.

Expected result: Search and Analysis each have one attempt, Resume has two, recovery_count is at least one, and workflow status is completed.

If you are using your Part 1 .env, add the settings from .env.example (particularly DEMO_CRASH_ENABLED=true) before enabling fault injection. Keep fault injection off outside local demos.

## Architecture

- FastAPI accepts idempotent requests, reads durable workflow/agent status, returns KPIs, and streams events.
- The outbox relay publishes tasks from committed PostgreSQL rows to Redis. Reconciliation requeues missing/expired work. Two Celery queues separate the graph coordinator from independent search shards.
- LangGraph handles Planner → Search → Analysis → Resume → Evaluation with a PostgreSQL saver and the stable workflow UUID as the thread ID. Search pauses at a native interrupt until all three independently executed search shards commit.
- An application-level checkpoint, idempotency result, node status, event, memory and measured metrics commit together. Re-entry returns the stored output rather than executing again. A per-workflow advisory lock and lease ownership/epoch fencing protect against concurrent/stale workers.
- A real provider call could repeat if the process dies before the database commit; exactly-once external side effects are not guaranteed.

## Backend structure

```
backend/
├── Dockerfile
├── requirements.txt
└── app/
    ├── main.py                  # REST, SSE, readiness, KPIs
    ├── api/models.py            # Pydantic input validation
    ├── agents/demo.py           # deterministic, pluggable fixture agents
    ├── core/config.py
    ├── core/util.py
    ├── db/connection.py
    ├── db/bootstrap.py          # native LangGraph schema initialization
    ├── db/repository.py         # transactional state, claims, outbox, events
    ├── workflows/graph.py       # LangGraph state machine + resume
    ├── workers/celery_app.py
    ├── workers/tasks.py
    └── services/
        ├── dispatcher.py        # outbox relay + reconciliation
        └── execution.py         # leases, heartbeat, fault injection, commit
```

## Tests

From the project root, with Compose services ready:

```powershell
python tests/smoke_backend.py
python tests/smoke_backend.py --retry
```

Smoke tests create distinct runs, validate request-idempotency, HTTP 409 on mismatched input, 100 unique fixture jobs, 10 resumes, eight committed checkpoints, correct attempt counts, and ordered SSE replay. They require Python 3.10+ and only its standard library on the host. The retry test requires demo mode.

For backend unit tests, install backend/requirements.txt in a Python 3.12 virtual environment and run the following from the backend folder:

```powershell
python -m unittest discover -s ../tests -p "test_*.py" -v
```

Infrastructure schema check (PowerShell):

```powershell
Get-Content -Raw db/verify.sql | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1'
```

See docs/part2-validation.md for observed test outcomes, and docs/part2-api.md for the dashboard contract. docs/architecture.md is the original Part 1 architectural design; this README and the Part 2 API contract describe actual implementation.


## React dashboard (Part 3)

The Compose frontend uses an Nginx reverse proxy on one browser origin, so the React app calls /api and /health without cross-origin setup. SSE buffering is disabled. The backend's published API port is still available for Swagger and scripts.

1. Click New workflow; leave the standard demo task unchanged.
2. Start a normal run, or enable the one-shot Resume crash option at creation.
3. For an active run whose Resume has not started, use Simulate crash. The button reflects actual armed/consumed state returned by the backend.
4. Resume requests recovery; an active healthy worker is not interrupted. Automatic recovery also happens after lease expiry.
5. Review the five agent stages, the three parallel search batches, checkpoints, attempt history, live events and final JSON output. Switch runs and filter/search the latest 100 loaded runs.

The three KPI cards come from the metrics API; zero and unavailable metrics are deliberately distinct. A workflow URL retains its selected run UUID after reload. EventSource replays persisted events on selection/reconnect, deduplicates by event sequence, and falls back to detail polling. The dashboard shows the latest 200 events per selected workflow. There is no simulated UI data.

Frontend-only development (backend already running at port 8000):

```powershell
cd frontend
npm ci
npm run dev
```

For a different API endpoint, set AGENTFLOW_API_TARGET before launching Vite. Vite proxies API, health and Swagger paths. Node.js 22+ is recommended.

```powershell
npm run build
npm test
npx playwright install chromium
npm run test:browser
```

The live browser smoke test requires a running dashboard and backend with DEMO_CRASH_ENABLED=true. It creates real fixture workflows, arms a worker crash, requests resume, verifies status/attempt counts, event replay, result export, run switching, reload and mobile width. It writes only local screenshots to test-results. Set DASHBOARD_URL or BROWSER_EXECUTABLE to override defaults. See docs/part3-validation.md for observed results and limits.

## Part 4 — repeatable crash-recovery verification and benchmarks

Run the test from the extracted project root after the complete stack is ready:

```powershell
python tests/part4_recovery.py --runs 3
```

The default suite creates **eight separate synthetic workflows**: three normal/crash pairs, one temporary Analysis retry with concurrent duplicate submissions, and one manual-resume crash case. It checks the six upstream node/shard checkpoint IDs before and after recovery, actual compute-entry events, worker IDs and attempt epochs; verifies resume restarts at the uncommitted node; verifies identical baseline/recovery output hashes; verifies SSE replay and Last-Event-ID; and validates parallel shard overlap and bounded backoff. It does not delete prior workflows. A crash-marker-to-retry interval includes lease expiration and scheduling delay.

For direct read-only PostgreSQL verification (recommended):

```powershell
python -m pip install "psycopg[binary]"
python tests/part4_recovery.py --runs 3 --verify-db
```

The optional verifier reads PGHOST, PGPORT, PGDATABASE, PGUSER and PGPASSWORD from the process environment, otherwise uses development .env values. It verifies checkpoint payload hashes, memory versions, idempotency responses, and that original native LangGraph checkpoint IDs are retained and extended on the same workflow thread. It never prints credentials or contents of database checkpoint payloads. For a quick test use `--runs 1 --skip-extra`. Set `--base http://127.0.0.1:8000` if using nondefault ports (replace 8000 as appropriate).

Results automatically write to a unique reports/local-* directory:
- benchmark_summary.md — human-readable results
- benchmark_results.csv — per-trial metrics
- benchmark_results.json — full checkpoint and attempt evidence, SSE events, hashes, timing configuration and optional SQL verifier evidence

The included reports/verified-run files are actual measurements from an isolated local test stack. They use a 6-second lease, 0.4-second fixture delay and 0.4-second dispatcher interval, rather than the slower default demo config. Your machine and settings will produce different timings.

**Optional disruptive container restart test:** only on an isolated development Compose stack, explicitly append `--restart-coordinator` to add one extra case that restarts the entire coordinator container after the Resume crash marker. This can interrupt other coordinator work; the script refuses if the global active-workflow count is not exactly one. The standard suite does NOT issue Docker stop/restart commands; it exercises actual prefork-child process termination and replacement. This optional container restart was not executed in the supplied test environment because Docker was unavailable.

See docs/part4-validation.md for verified scope, results and limitations. A passing result is not a production SLA, real-world job matching benchmark or guarantee of exactly-once external API side effects.

## Boundaries

This is a local single-user MVP, not a production deployment. Live integrations are read-only public ATS boards plus Gemini; no tenant authorization, TLS, automated applications, long-term outbox retention, distributed tracing, or complete job-market coverage. Automatic retry uses a persisted database schedule and Celery delivery instead of a Celery-only retry counter. PostgreSQL and Redis services are single instances; a worker crash is not the same as total database loss. The demo planner provides a validated internship-specific DAG, not an arbitrary general-purpose agent planner. The included small-sample Part 4 benchmarks measure deterministic fixture execution and recovery, not live LLM performance or multi-user production capacity.
