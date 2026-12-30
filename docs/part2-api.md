# Part 2 API contract for the Part 3 React dashboard

Base: http://localhost:8000. API uses JSON and SSE. Swagger: /docs.

| Endpoint | Result |
|---|---|
| GET /health/live | Process responds |
| GET /health/ready | App/native PostgreSQL schema and Redis reachable |
| POST /api/v1/workflows | 202, {id,status,reused}; Idempotency-Key header mandatory |
| GET /api/v1/workflows?limit=20&offset=0 | Paginated list |
| GET /api/v1/workflows/{id} | Full workflow, node rows, checkpoints, attempts, metrics, final result |
| POST /api/v1/workflows/{id}/simulate-crash | 202 arms once before Resume; 409 unavailable |
| POST /api/v1/workflows/{id}/resume | 202 idempotent wake-up; terminal completed returns completed; failed/cancelled gives 409 |
| GET /api/v1/workflows/{id}/events | SSE; accepts Last-Event-ID or after cursor |
| GET /api/v1/metrics | active_tasks, completed, failed, recovered_tasks, success_rate, measured_attempts, measured_tokens, measured_cost_usd, avg_attempt_latency_ms |

Create accepts optional task (exact supported demo task), profile, crash_on_resume and fail_once_node. Default task and profile are built in. A reused key with the same body returns the existing ID; mismatched normalized request returns HTTP 409. A validation error returns HTTP 422. Fault injection is dev-only.

## Dashboard mapping

- Research Agent: search plus search.a/b/c. If search is completed, display Completed. While shards are running or complete but merge is pending, display Running. When any shard/search is recovering, display Recovering (unless failed). Show Queued prior to shard execution.
- Analysis Agent: analysis
- Resume Agent: resume
- Evaluation Agent: evaluation
- Planner Agent: planner (optional detailed display).
- Each logical node may be absent until Planner commits; render Queued until present. Preserve Failed/Cancelled as distinct terminal statuses.
- Active Tasks counts workflows queued/running/recovering. Success rate uses completed/(completed+failed); null if no terminal successes/failures. Recovered tasks counts completed workflows with recovery_count>0. Metrics are measured, not fabricated; fixture LLM usage is zero.

## SSE

Connection without cursor yields a snapshot event containing id, status, nodes, recovery_count, event_cursor. Then all later durable events are delivered in increasing sequence. Connection with cursor replays events strictly after the cursor (Last-Event-ID takes precedence over after). EventSource automatically reconnects with Last-Event-ID. A manual reconnect can supply ?after=N. Heartbeat comments occur roughly every 15 seconds. Use GET detail to refresh full state on node/workflow events; SSE payloads are intentionally lightweight and contain no candidate profile. Maintain sequence per workflow and close the previous stream when switching workflows.

Event types include workflow.queued, workflow.running, workflow.recovering, workflow.crash_armed, node.running, node.completed, node.retry_scheduled, node.interrupted, node.fault_injected, node.failed, workflow.completed, workflow.failed.

A typical node completion:
```text
id: 12
event: node.completed
data: {"workflow_id":"<uuid>","event_seq":12,"event_type":"node.completed","node_key":"analysis","payload":{"attempt":1,"checkpoint_id":6,"latency_ms":402},"created_at":"<timestamp>"}
```

## Part 3 additive fields

GET /health/ready now also returns demo_crash_enabled (boolean). GET workflow detail also returns fault_injection: {enabled, crash_armed, crash_consumed}. These read-only fields disclose no profile data and let the dashboard correctly disable unavailable or consumed crash controls. Existing fields and request behavior are unchanged. The dashboard uses same-origin proxy paths in Compose and Vite development.


## Part 4 additive fields and events

GET /health/ready reports engine_version and the effective demo_timing (fixture delay, lease and dispatcher cadence).
New durable events: node.compute_started (inside the actual compute entry, includes node attempt and epoch); node.crash_point (resume after the first draft is prepared in memory, includes draft count and no profile or draft data). The React dashboard consumes and replays both event types.


## 0.5 live mode extension

Existing demo requests still work. For live mode submit mode=live, consent_to_llm=true, and a custom profile as described in docs/live-integration.md. /health/ready provides live_configured and llm_model; it does not validate quota or credentials. Live mode disables deliberate crash injection and exposes live source coverage, URLs, judgments and downloadable factual drafts.
