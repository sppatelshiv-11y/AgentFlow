# AgentFlow — Persistent AI Workflow Engine

A failure-aware, multi-agent workflow engine that checkpoints execution in PostgreSQL and resumes unfinished work instead of restarting a long-running AI pipeline.

**FastAPI · LangGraph · PostgreSQL · Redis · Celery · React · Docker Compose**

## Why AgentFlow?

Long-running AI tasks can involve several expensive searches and model calls. If a worker crashes halfway through, replaying the entire pipeline wastes time and may repeat external requests. AgentFlow persists completed node outputs, tracks attempts, and recovers the same workflow from its latest durable checkpoint.

The implemented use case is an internship pipeline: discover candidate postings, analyze job descriptions, shortlist opportunities, generate evidence-grounded resume drafts, and evaluate the run.

## Architecture

```mermaid
flowchart TD
    UI["React dashboard"] <-->|REST + SSE| API["FastAPI"]
    API --> DB[("PostgreSQL: workflow state, checkpoints, memory, outbox, metrics")]
    DB --> D["Dispatcher: publish and recover"]
    D --> R[("Redis broker")]
    R --> C["Celery coordinator / LangGraph"]
    R --> W["Parallel Celery search workers"]
    C <-->|Durable state| DB
    W -->|Shard results| DB
    C --> G["Gemini: analysis and resume drafting (live only)"]
    W --> ATS["Public employer ATS APIs (live only)"]
```

### Workflow DAG

```mermaid
flowchart LR
    P["Planner"] --> S1["Search shard 1"]
    P --> S2["Search shard 2"]
    P --> S3["Search shard 3"]
    S1 --> S["Search fan-in"]
    S2 --> S
    S3 --> S
    S --> A["Analysis"]
    A --> R["Resume"]
    R --> E["Evaluation"]
```

- **Durable execution:** native LangGraph PostgreSQL checkpoints plus an application-level ledger, using a stable workflow thread ID.
- **Parallel work:** independent search shards execute through a separate Celery worker queue.
- **Recovery:** persisted leases, heartbeats and fencing protect against stale-worker commits; the dispatcher schedules recovery of expired work.
- **Idempotency:** request keys prevent duplicate workflow creation; completed nodes reuse committed outputs; validated LLM subcalls are cached.
- **Retries:** temporary errors are retried on a persisted schedule with exponential backoff.
- **Observability:** live SSE events, agent status, checkpoint/attempt history, KPI cards and evaluation metrics.

## Crash recovery in action

The demo intentionally terminates a Celery coordinator child during Resume, after Search and Analysis have committed their results. The dispatcher detects the expired lease and resumes the **same workflow**, without recomputing completed upstream nodes.

| Agent | Before crash | After recovery |
|---|---|---|
| Planner | Completed | Reused |
| Search (including 3 shards) | Completed | Reused |
| Analysis | Completed | Reused |
| Resume | Uncommitted, worker exits | Retried from unfinished node |
| Evaluation | Queued | Completed |

The fault injection kills a worker process, not the entire VM or database. PostgreSQL remains available during this test.

### Dashboard evidence

![AgentFlow dashboard after successful recovery, showing 8 checkpoints and 2 Resume attempts](docs/assets/dashboard-recovered.png)

[Before recovery: worker exit and persisted Analysis checkpoint](docs/assets/dashboard-crash.png) · [Browser test and capture notes](docs/dashboard-evidence.md)

These screenshots were captured from a real isolated local stack running the deterministic demo. The capture uses a longer lease than the benchmark below, so timings differ.

## Measured recovery results

The checked-in version 0.5 regression report contains four passing scenarios, including direct PostgreSQL verification.

| Scenario | Completion time | Outcome |
|---|---:|---|
| Normal workflow | 3.483 s | Passed |
| Resume worker crash | 9.744 s | Passed |
| Temporary Analysis error | 5.950 s | Passed |
| Crash with manual resume request | 9.708 s | Passed |

In the crash case, the recovery marker-to-retry interval was **5.796 s**. Search and Analysis each executed once; Resume executed twice. All successful workflows finished with eight committed node checkpoints (including search shards).

These are local, deterministic fixture tests (100 synthetic listings, up to 10 resume drafts; one sample per scenario), using a six-second lease. They are not a production latency SLA or a live LLM benchmark.

- [Benchmark summary](reports/verified-run/demo-v05/benchmark_summary.md)
- [Raw checkpoint IDs, attempts, hashes and SQL evidence](reports/verified-run/demo-v05/benchmark_results.json)
- [Recovery test source](tests/part4_recovery.py)
- [Earlier multi-run benchmark](reports/verified-run/benchmark_summary.md)

## Run locally

Prerequisites: Docker Desktop / Docker Engine with Compose v2. Clone the repository and enter its root:

```powershell
git clone https://github.com/sppatelshiv-11y/AgentFlow.git
cd AgentFlow
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build
docker compose ps -a
```

For Linux/macOS, use `cp .env.example .env` only if the file does not already exist.

| Local URL | Purpose |
|---|---|
| http://localhost:5173 | Monitoring dashboard |
| http://localhost:8000/docs | REST API / Swagger |
| http://localhost:8000/health/ready | PostgreSQL and Redis readiness |

If 8000 is occupied, set `API_PORT=8001` in your local `.env` and use that port for the API and tests. The frontend continues to proxy to the internal API. The one-shot init container should exit successfully (code 0).

### Demo mode (no API key)

1. Open the dashboard and select **New workflow**.
2. Use the demo task; start a normal run or enable the Resume crash option.
3. Watch Search and Analysis complete, the Resume crash and recovery, and the final output.
4. Inspect Resume's two attempts, Search and Analysis's single attempts, the activity events, and recovered tasks.

Reproduce the full four-scenario test suite:

```powershell
python tests/part4_recovery.py --base http://127.0.0.1:8000 --runs 1
```

Use port 8001 if configured. Add `--runs 3` instead for more normal/crash pairs, or `--verify-db` to compare persisted PostgreSQL records (requires `psycopg[binary]` on the host). See the [full guide](docs/full-guide.md) for details.

### Live mode (optional)

Set your own `GEMINI_API_KEY` and a supported `GEMINI_MODEL` in the local `.env`, then recreate the Compose services. Select the live workflow mode, enter confirmed candidate facts and consent to sending the job descriptions and selected candidate facts to Gemini.

Search queries public Greenhouse, Lever and Ashby boards, deduplicates technical internship postings, and reports coverage. Gemini analyzes up to 100 postings and creates up to ten tailored text drafts grounded in the supplied facts. Results depend on available postings and API access; no applications are submitted.

The included [live integration report](reports/verified-run/live-mocked-integration.json) validates orchestration with mocked external provider responses and actual persistence/queue infrastructure. [Public ATS probe results](reports/verified-run/live-ats-final-probe.json) document a separate real-source search. Real Gemini model quality/latency has not been benchmarked in the checked-in report. See the [live integration guide](docs/live-integration.md).

Never commit `.env` or your API key. To stop the stack, run `docker compose down`; do not add `-v` unless you intentionally want to delete persisted data.

## Repository map

| Path | Responsibility |
|---|---|
| `backend/app/workflows/graph.py` | LangGraph orchestration and resume |
| `backend/app/db/repository.py` | Transactional state, idempotency, events and outbox |
| `backend/app/services/` | Execution leases and dispatcher reconciliation |
| `backend/app/agents/` | Demo and live agent implementations |
| `backend/app/workers/` | Celery queue and worker tasks |
| `db/init/001_agentflow.sql` | PostgreSQL application schema |
| `frontend/` | React dashboard, SSE and interaction tests |
| `tests/`, `reports/` | Recovery verification and recorded results |

## Documentation

- [Full setup, API, testing and operations guide](docs/full-guide.md)
- [Original architecture design](docs/architecture.md)
- [API contract](docs/part2-api.md)
- [Recovery validation and limitations](docs/part4-validation.md)
- [Recruiter demo walkthrough](docs/demo-script.md)

## Scope and next steps

This is a locally runnable, single-user MVP, not a hosted production service. The Planner implements an internship-specific DAG, rather than an arbitrary task planner. PostgreSQL and Redis are single instances. A crash between an accepted provider request and its persisted response can repeat external charges; exactly-once external side effects are not guaranteed. Live relevance/eligibility scores are model estimates, not ground-truth accuracy. Resume drafts need human review and formatting.

Future production work: authentication and tenant isolation, managed backing services and backups, rate limits, secret management, tracing, infrastructure-level failover tests and deployment.
