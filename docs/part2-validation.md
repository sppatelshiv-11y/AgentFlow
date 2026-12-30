# Part 2 validation record

## Test environment

Python 3.12.16, FastAPI 0.115.14, Celery 5.5.3, LangGraph 0.6.11, PostgreSQL saver 2.0.25. Temporary local PostgreSQL 16.2 and Redis 6.2.14 were run as real processes with API, dispatcher, and two Celery prefork worker pools. The final test used fixture delay 0.4 s, node lease 6 s, dispatcher interval 0.4 s. Docker itself was unavailable, so Compose was structurally parsed and its dependency graph inspected but its container build/start was not executed. Compose targets PostgreSQL 16 and Redis 7.

## Observed results

| Test | Outcome |
|---|---|
| Schema initialization and db/verify.sql | Passed |
| Official LangGraph saver migrations | Passed |
| Python compileall | Passed |
| Agent unit tests | 4 passed |
| Normal workflow | Completed: 100 unique fixture jobs, 10 resumes, 8 checkpoints, Analysis attempts=1 |
| Request idempotency | Passed: identical request returned existing workflow; changed profile with same key returned 409 |
| Parallel search | At least two independent shard attempt intervals overlapped in both completed smoke runs |
| SSE replay | Passed: 19 contiguous events for normal run; 22 contiguous events for one-time retry run |
| Retry | Completed: 100 jobs, 10 resumes, 8 checkpoints; Analysis attempts=2 and all other nodes=1 |
| Resume endpoint on completed workflow | Passed: returned completed, no duplicate run |
| Crash arm on completed workflow | Passed: 409 |
| Early abrupt-worker-loss sanity check | Passed: worker child exited with status 86, Celery logged WorkerLostError, new child recovered workflow; recovery_count=1 |

Crash sanity check counts, observed in the final local run:

| Node | Execution attempts |
|---|---:|
| Planner | 1 |
| Search batch A | 1 |
| Search batch B | 1 |
| Search batch C | 1 |
| Search merge | 1 |
| Analysis | 1 |
| Resume | 2 |
| Evaluation | 1 |

Final workflow status: completed. This is an early sanity check, not a formal crash-recovery benchmark. The separate crash-recovery regression suite, explicit before/after checkpoint-ID comparison, container restart test, repeated-run measurements, and benchmark methodology are reserved for Part 4.

No real LLM tokens or third-party API costs were incurred in this deterministic fixture experiment. No production latency, throughput or real job matching accuracy benchmark is claimed.

## Implementation corrections during testing

The first local integration attempt surfaced a serializer argument unsupported by the pinned LangGraph checkpoint package. The implementation was corrected to use the installed serializer signature and the subsequent complete integration runs passed. A dependency deprecation warning remains, but did not affect execution.
