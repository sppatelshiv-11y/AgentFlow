# AgentFlow Part 4 — measured test results

Status: **PASSED**
UTC: 2026-12-30T18:57:20.343743+00:00
Engine: 0.4.0
Demo timing: `{"fixture_delay_seconds": 0.4, "node_lease_seconds": 6, "dispatcher_interval_seconds": 0.4}`
Direct PostgreSQL verification: enabled

| Scenario | Samples | Median workflow (s) | Range (s) | Median crash-marker → retry (s) |
|---|---:|---:|---:|---:|
| baseline | 3 | 4.286 | 3.840–4.598 | — |
| crash | 3 | 11.113 | 10.718–11.114 | 5.944 |
| transient_retry | 1 | 7.781 | 7.781–7.781 | — |
| manual_crash | 1 | 10.682 | 10.682–10.682 | 5.904 |

Observed crash median minus normal median: **6.827 s**.

Timing is persisted workflow started_at → completed_at; the recovery interval starts at the persisted pre-exit crash marker and ends at the second Resume attempt start. It includes lease expiry and scheduling. Synthetic fixtures, one local stack, a small number of sequential trials; not production throughput or an LLM speedup. The upstream latency sum is cumulative node latency (parallel shards overlap), not wall-clock time saved.

The JSON report includes all initial/post-recovery checkpoint IDs, execution-entry events, worker IDs, attempt epochs, optional database snapshots, result hashes and raw SSE evidence. Incomplete attempts have no invented evaluation latency or token cost.
