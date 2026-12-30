# AgentFlow architecture contract — Part 1

## Scope and success criteria

A user submits: “Find 100 relevant internships, analyze job descriptions, shortlist suitable jobs, and generate tailored resumes.”

The deterministic demo provider planned for Part 2 supplies 100 clearly labeled synthetic internship records (40 / 30 / 30 independent batches). It makes crash testing reproducible, not a claim of live search or actual internship availability. The Search Agent will expose a provider interface so a permitted live internship source can be added without changing orchestration. A demo candidate profile is used by default; real resumes require separately supplied, consented facts. Resume generation must not invent qualifications.

The architecture implements this as a typed, validated DAG, with a Planner that may instantiate bounded tasks using deterministic rules for the demo. An LLM planner, if enabled later, must emit validated structured data and cannot execute arbitrary tool names or code. Reject unknown node types, cycles, missing dependencies, excess fan-out, and excessive resource budgets.

## Components

```mermaid
flowchart TD
  UI[React dashboard] <-->|REST and SSE| API[FastAPI]
  API --> DB[(PostgreSQL)]
  API --> OUT[Outbox relay and reconciler]
  OUT --> DB
  OUT --> R[(Redis broker)]
  R --> C[Celery coordinator queue]
  R --> W[Celery agent worker queue]
  C --> LG[LangGraph coordinator]
  LG --> DB
  LG --> WQ[Persist search fan-out requests]
  WQ --> DB
  W --> DB
  W --> A[Independent search and resume work]
  A --> DB
```

PostgreSQL is the source of truth. Redis is a delivery mechanism, not a source of workflow progress. The Celery result backend is unnecessary for workflow correctness; collect outputs from PostgreSQL. App-level state belongs in the public schema. Native LangGraph saver state lives in the separate langgraph schema.

### Demo graph

```mermaid
flowchart TD
  P[Planner] --> S[Search dispatch]
  S --> A[Search batch A: 40]
  S --> B[Search batch B: 30]
  S --> C[Search batch C: 30]
  A --> J[Search merge and checkpoint]
  B --> J
  C --> J
  J --> N[Analysis and shortlist]
  N --> R[Resume generation]
  R --> E[Evaluation]
  E --> F[Completed result]
```

The high-level graph is Planner → Search → Analysis → Resume → Evaluation. Search dispatch/fan-in and optional per-resume work are durable child operations inside logical nodes. The dashboard aggregates child statuses for Research Agent (the Search stage). Planner may also be shown as a detailed stage. All three search shards use dedicated Celery agent workers, and the coordinator never blocks by calling AsyncResult.get() on child tasks.

Search dispatch persists shard nodes, dependencies and outbox entries transactionally; the coordinator can pause through a LangGraph interrupt while awaiting durable shard results. Its node re-entry before an interrupt must be idempotent. Workers commit shard outputs independently. A reconciler notices all required shard commits, emits one deduplicated wake-up, and the coordinator resumes the interrupt using the saved thread and Command(resume=...). This mechanism does not depend on an ephemeral Celery chord result. Merge results deterministically; preserve stable IDs, deduplicate, and record unique count. The fixture should yield 100 unique records; live sources may return fewer and must report actual counts.

## Storage model

| Table | Purpose |
| --- | --- |
| workflows | Request dedupe, lifecycle, plan, fencing epoch, result, event sequence, recovery count. |
| workflow_nodes | Durable node and child-step status, retry schedule and attempt/lease metadata. |
| node_dependencies | Links each node to required predecessors; the application validates acyclicity. |
| node_attempts | Each real execution attempt, worker ID, timestamps and failure class. |
| idempotency_keys | Stable operation keys, canonical input fingerprint, claim lease and committed response. |
| checkpoints | One durable output/state boundary for each successfully completed logical or child node. |
| agent_memories | Agent-scoped durable JSON data and version for optimistic concurrency. |
| eval_metrics | Per-attempt observed latency, tokens, estimated cost and optional labeled accuracy. |
| workflow_events | Per-workflow event sequence and retained event payload for reconnecting SSE clients. |
| task_outbox | Durable pending task messages, publish metadata and per-workflow deduplication. |

Each workflow ID is also the stable LangGraph thread_id (as a string). The workflow's execution_epoch increments when recovery claims a new run. It is not the idempotency key; retries must reuse the same operation key. A checkpoint is immutable within a run, and deliberate reruns use a new workflow ID.

### Two complementary checkpoint layers

1. LangGraph's official PostgreSQL saver restores graph control/state at the saved checkpoint boundary. In Part 2, initialize it through its own setup/migrations using a separate connection configuration with search_path=langgraph,public. Do not create or alter the library's native tables by hand. Pass public-qualified names to application SQL. Pin and integration-test the LangGraph saver versions in Part 2.
2. The application's public.checkpoints table is the authoritative committed node result ledger. Its unique key is (workflow_id, node_key); graph_checkpoint_id is optional trace metadata because graph commits and application commits need not be atomic.

If a worker completes and commits an operation, then dies before LangGraph persists that superstep, graph re-entry reads the already-committed result and returns it without re-running that agent's side effects. A missing graph checkpoint cannot erase a committed application checkpoint. If no native graph state exists, reconstruct progress from the validated plan and committed outputs through node wrappers, not by inventing missing graph state. On ordinary recovery, invoke the existing saved thread without replacing input; explicit interrupts are resumed with the appropriate Command. The application status and graph saver must be reconciled; the graph checkpoint is not a replacement for task coordination.

## Transaction and ownership contract

- Start: hash canonical request body; insert workflow using the client's Idempotency-Key. A duplicate key with same hash returns the existing workflow; different hash returns HTTP 409. Insert queued planner node, event, and outbox row in the same transaction. This is a single-user local MVP; in multi-user production scope request keys and all query access by tenant.
- Dispatch: a relay takes pending outbox rows using row locking (FOR UPDATE SKIP LOCKED); publishes to Celery, then marks published. A crash after publishing and before marking causes possible redelivery. Stable task/operation keys and claims protect against duplicates; the reconciler also requeues stale queued work even if prior messages were lost after publish. No claim of exactly-once broker delivery.
- Coordinator: single active execution per workflow using a PostgreSQL session advisory lock on its dedicated graph/checkpointer connection. Do not auto-reconnect or write native checkpoints after losing that lock/session; stop and let reconciliation recover. Only a coordinator holding this lock may start/resume graph execution, change epoch or write native LangGraph checkpoints. Acquire lock and update epoch in a transaction, marking prior expired/interrupted attempts appropriately. Active locks/leases cannot be preempted by a manual resume. Waiting for child work is an intentional pause; release coordinator lock at durable interrupt.
- Node claim: lock workflow row, verify epoch, verify dependencies and status, and atomically claim any expired/inactive operation and node lease. Record attempt number, owner token and epoch. Lease extensions and final writes must check the same epoch/owner. Lock ordering is workflow → node → operation to reduce deadlocks. The coordinator must not hold row locks during network/LLM work.
- Node commit: verify current fencing epoch and ownership; in one transaction write the idempotency response, checkpoint, memory changes, attempt metrics/status, completed node status, durable event and next outbox message(s). Memory updates check prior version. Commit only if operation is still owned; stale workers discard results.
- Re-entry: if the operation succeeded, return its stored response; if active, do not execute again. Reclaim failed/expired operations only after fencing and budget checks. Use operation keys such as `search.batch.a:v1` or `resume.job.<stable_job_id>:v1`, with a canonical SHA-256 request fingerprint (including input/schema version). The workflow ID scopes keys. No attempt count in operation keys.
- Side effects: database commits are deduplicated. External provider calls cannot be made exactly once purely with a DB constraint; a crash between provider response and DB commit may require another call and cost. Use provider idempotency keys where supported; never claim exactly-once external effects. Output files should be generated as durable DB JSON or content-addressed artifacts and committed by reference rather than an append-only filesystem action.
- Events: lock workflow row and atomically increment event_cursor to allocate each event_seq. Reconnection with Last-Event-ID reads (workflow_id,event_seq > cursor) in order. Read status and event_cursor in one snapshot initially. PostgreSQL remains the source; Redis pub/sub may be a wake-up hint but must not be the only event history.

## Crash, retry and recovery

Use late acknowledgement and reject-on-worker-loss for relevant Celery tasks, bounded task time limits, and a Redis visibility timeout longer than the allowed execution duration. Duplicate delivery still remains possible. Separate coordinator and agent queues; the coordinator yields during fan-out. Local demo can deliberately terminate an isolated prefork worker child process while executing Resume, after Search and Analysis are committed but before Resume commits. The worker's crash mechanism must be limited to the demo environment and persist a one-time crash-consumed flag before exit to avoid infinite crash loops.

On resume after a dead worker:
1. Reconciler observes expired lease or a confirmed worker-loss signal. Mark the interrupted attempt and queue recovery in the durable outbox; never recover a healthy active owner.
2. Coordinator holds advisory lock, increments execution_epoch, and marks workflow recovering exactly once for this recovery episode. Stale old-epoch commits are rejected. In-flight children invalidated by the epoch must be reconciled/reclaimed; completed nodes remain completed.
3. Resume the original LangGraph thread from its existing checkpoint. Any graph re-entry into a completed node returns its stored application checkpoint without rerunning agent work.
4. Resume Agent starts a new attempt (repeat only uncommitted work); Evaluation runs; workflow result is committed once.
5. Recovery count, node attempts, durable event stream and evaluation metrics provide proof.

For transient exceptions (timeouts, retryable HTTP 429/5xx or connection errors), use exponential backoff plus jitter, capped at 60 seconds: base delays 2, 4, 8 seconds for 4 total attempts. Use node max_attempts and persisted next_retry_at as the budget/source of truth; Celery scheduling must not reset it. Do not retry deterministic validation errors or permanent failures automatically. On exhaustion mark the workflow failed while preserving checkpoints. The demo's manual-resume endpoint permits only a safe recoverable run or already-resumed state, not silently unlimited attempts or redoing completed workflows.

## Proposed API contracts (Part 2)

| Method/path | Contract |
| --- | --- |
| POST /api/v1/workflows | Create workflow from task + optional fixture profile; Idempotency-Key required. 202 accepted. |
| GET /api/v1/workflows | Paginated workflow summaries. |
| GET /api/v1/workflows/{id} | Detailed workflow, node states and output if complete. |
| POST /api/v1/workflows/{id}/simulate-crash | Arm one-time Resume worker crash in development only; 409 when unavailable. For testing, arm at creation or before Resume starts. |
| POST /api/v1/workflows/{id}/resume | Request idempotent recovery, never start a duplicate active run. |
| GET /api/v1/workflows/{id}/events | SSE snapshot and event replay; heartbeat and Last-Event-ID support. |
| GET /api/v1/metrics | Active tasks, success rate, recovered tasks, plus optional aggregate execution metrics. |
| GET /health/live | Process liveness. |
| GET /health/ready | Required backend connectivity and initialization. |

SSE event types: workflow.queued, workflow.running, workflow.recovering, node.running, node.retry_scheduled, node.completed, node.interrupted, node.failed, workflow.completed, workflow.failed. Events include workflow_id, event_seq, timestamp, node_key where applicable and safe structured payloads. No secrets, resume bodies, or credentials in logs/events.

## KPI and evaluation definitions

- Active tasks = workflows in queued, running or recovering status.
- Success rate = completed workflows / (completed + failed workflows) × 100. Exclude active and cancelled workflows; report unavailable when denominator is zero.
- Recovered tasks = completed workflows with recovery_count > 0 (count each workflow once).
- Workflow latency = completed_at − started_at; per-attempt latency measured separately by monotonic clock when the attempt finishes. Interrupted attempts without verified finish metrics show unknown rather than fabricated values.
- Tokens = measured provider-reported prompt + completion tokens; unknown if not available. Fixtures that do not use an LLM report zero actual LLM usage.
- Estimated model cost = measured tokens × configured input/output prices for that model and price version (USD); do not assume prices or count unknown attempts as free.
- Accuracy = correct labeled judgments / labeled judgments, e.g. shortlist relevant/not-relevant against annotated fixtures. Report sample count and evaluation method. No accuracy percentage is justified without labels. Resume evaluation includes grounded candidate facts, format, and job requirement coverage rather than claiming real hiring likelihood.

## Part 4 acceptance test plan

- Start infrastructure, API and workers; create deterministic workflow with one-shot Resume crash.
- Wait for durable Search and Analysis checkpoints. Record their checkpoint IDs, attempt counts and actual provider-call counters.
- Observe real child-process loss before Resume commit, then restart/reconcile or request manual resume.
- Assert Search and Analysis checkpoint IDs and actual execution counts are unchanged. Resume has at least two attempts, Evaluation has at least one, and final status/result is completed.
- Assert only one completed checkpoint per node and duplicate create/task delivery returns the same committed response. Test distinct input with reused request key returns 409.
- Check that search shard start/finish intervals overlap with two or more agents and that final fan-in contains 100 unique fixture records.
- Test retryable and permanent failures, exhausted retries, stale epochs, and broker redelivery.
- Compare baseline vs recovery wall time and measured LLM/provider work; state sample size, hardware and methodology. Do not invent benchmark results early.

## Production hardening after MVP

Local Compose is not a security or availability boundary. Before multi-user or public deployment, add tenant authorization, separate least-privilege service/migration roles, secret storage, encrypted transport, backup/restore and retention, migration automation, provider rate limits, quota and PII handling, structured telemetry, monitoring and disaster-recovery tests. A single-node PostgreSQL or Redis instance does not guarantee high availability. AOF persistence reduces Redis loss risk but does not make the broker durable exactly-once.
