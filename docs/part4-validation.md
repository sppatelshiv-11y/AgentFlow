# Part 4 — Crash-recovery validation

Engine 0.4.0. The supplied reports/verified-run/ directory contains measured results, not estimated metrics.

## Test protocol

1. Submit the fixed internship task with a fresh request idempotency key.
2. Run Planner, three parallel search shards, Search and Analysis. Persist application checkpoints and native LangGraph state in PostgreSQL.
3. In a crash trial, enter Resume, prepare the first draft in process memory, persist a diagnostic crash-point event and terminate the coordinator's Celery prefork child via `os._exit(86)`. Do not commit the draft or the Resume checkpoint.
4. Detect the expired execution lease, fence the old attempt, have the outbox/dispatcher wake the same workflow and native LangGraph thread. A replacement worker process recomputes the uncommitted Resume node, commits it, and finishes Evaluation.
5. Verify that Planner, all three shards, Search and Analysis retain their original checkpoint IDs and compute-entry counts. Compare the final result hash to the non-crashing baseline.
6. Optionally query PostgreSQL directly to independently compare checkpoint state hashes, agent memory versions/hashes, idempotency result hashes, and the retained/extended native checkpoint lineage. Verify event replay and Last-Event-ID.

The test verifies node-boundary durability, rather than restoring a dead process's instruction pointer. Only uncommitted Resume work is repeated.

## Observed regression results

The suite passed all eight workflows: 3 baseline, 3 automatic crash recovery, 1 transient Analysis retry with concurrent idempotent submissions, and 1 manual-resume crash case. All eight produced the same final output hash, 100 unique synthetic listings, 10 draft resume records and 8 application checkpoints. Three search shards overlapped in time in all trials. Crash runs had nine attempts (eight committed nodes, with Resume attempted twice); normal runs had eight.

Example (first automatic crash trial, ID f259ccd7-c319-4628-9a42-1f5ec8969f79):

| Node | Checkpoint at crash | Final checkpoint | Compute entries |
|---|---:|---:|---:|
| Search | 15 | 15 | 1 |
| Analysis | 16 | 16 | 1 |
| Resume | none | 17 | 2 |
| Evaluation | none | 18 | 1 |

The first crash occurred in worker PID 80; the successful retry ran in PID 352. Native LangGraph checkpoint count increased from five to seven on the same thread. The direct SQL verifier confirmed the six upstream checkpoints, corresponding persisted memories, and idempotency results were unchanged. The temporary failure case observed a scheduled backoff of 2.991 seconds and an elapsed delay of 3.198 seconds.

## Benchmark (seconds)

| Scenario | Samples | Median workflow duration | Range | Median crash marker to retry |
|---|---:|---:|---:|---:|
| Baseline | 3 | 4.286 | 3.840–4.598 | — |
| Automatic recovery | 3 | 11.113 | 10.718–11.114 | 5.944 |
| Transient retry | 1 | 7.781 | 7.781–7.781 | — |
| Manual resume + crash | 1 | 10.682 | 10.682–10.682 | 5.904 |

Median crash overhead versus baseline: 6.827 seconds. Runtime used a 6-second lease, 0.4-second fixture delay and 0.4-second dispatcher interval. Workflow time is durable started_at to completed_at; recovery time starts at the pre-exit crash marker and ends at retry start. Lease expiry and scheduling are included. Total node latency is not a measure of elapsed time saved because shards run in parallel.

Fixture label accuracy is 84%; this measures the deterministic fixture classifier against synthetic labels, not real job relevance or LLM accuracy. Every trial used zero LLM tokens and zero estimated LLM cost.

## Environment and limits

- Actual isolated PostgreSQL 16.2, Redis 6.2.14, Celery 5.5.3 prefork processes, Python 3.12 and FastAPI; no mocked persistence or broker in the integration tests.
- Four backend unit tests and six frontend unit tests passed; TypeScript/Vite production build passed. A live Chromium smoke test against the updated stack also passed: normal and crash runs, 35 replayed events, SSE reconnect after a simulated proxy outage, JSON export, run navigation, and no mobile horizontal overflow or console errors. The measured browser result is in reports/verified-run/dashboard_browser_smoke.json.
- The real child-process crash path was exercised four times in the benchmark. API, Redis and PostgreSQL remained running.
- Docker/Compose and PowerShell were not available for executing the containerized stack or the Windows launch script here. The optional disruptive whole-coordinator-container restart test is supplied but not executed; it is separate from observed child-process termination and recovery. No claims are made about database loss, host outage, failover, or exactly-once external API side effects.
- This sample measures deterministic local demo execution only. Live job providers and LLM calls are intentionally not included in the demo fixtures. It is not a load test or production SLA.

## Repeat locally

Use the README quick start to extract and start the project. With the API ready and demo fault injection enabled:
```sh
python tests/part4_recovery.py --runs 3
python -m pip install "psycopg[binary]"
python tests/part4_recovery.py --runs 3 --verify-db
```
Results appear under reports/local-* as JSON, CSV and Markdown. For a faster check use `--runs 1 --skip-extra`. See the README for the isolated-stack-only container restart option.
