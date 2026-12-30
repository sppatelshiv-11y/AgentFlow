"""Repeatable, real AgentFlow crash/recovery regression and small-sample benchmark.

Python 3.10+ standard library by default. Optional --verify-db uses psycopg.
Runs create synthetic-fixture workflows; no existing workflow is deleted.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import uuid
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODES = ("planner", "search.a", "search.b", "search.c", "search", "analysis", "resume", "evaluation")
UPSTREAM = NODES[:6]
SHARDS = NODES[1:4]
TERMINAL = {"completed", "failed", "cancelled"}


class TestFailure(RuntimeError):
    pass


def check(condition, message):
    if not condition:
        raise TestFailure(message)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def dt(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seconds(start, end):
    return round((dt(end)-dt(start)).total_seconds(), 3)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def call(self, path, body=None, key=None, expected=200):
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if key:
            headers["Idempotency-Key"] = key
        req = urllib.request.Request(self.base+path,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                check(res.status == expected, f"Expected HTTP {expected}, got {res.status}: {path}")
                return json.load(res)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            check(exc.code == expected, f"Expected HTTP {expected}, got {exc.code}: {path} {raw[:300]}")
            return json.loads(raw)

    def detail(self, wid):
        return self.call(f"/api/v1/workflows/{wid}")

    def replay(self, wid, through=None, after=0, *, header=False, stop_at=None, timeout=25):
        """Read the actual SSE stream, stopping at a known committed cursor/event."""
        if through is not None and through == after:
            return []
        req = urllib.request.Request(
            f"{self.base}/api/v1/workflows/{wid}/events?after={0 if header else after}",
            headers={"Accept": "text/event-stream", **({"Last-Event-ID": str(after)} if header else {})})
        events, fields = [], {}
        deadline = time.monotonic()+timeout
        with urllib.request.urlopen(req, timeout=min(timeout, 10)) as stream:
            check("text/event-stream" in stream.headers.get("Content-Type", ""), "Expected SSE content type")
            while time.monotonic() < deadline:
                raw = stream.readline()
                check(bool(raw), "SSE connection closed before target event")
                line = raw.decode("utf-8").rstrip("\r\n")
                if not line:
                    if "data" not in fields:
                        fields = {}
                        continue
                    data = json.loads(fields["data"])
                    expected_id = after+len(events)+1
                    check(int(fields["id"]) == expected_id == data["event_seq"], "Gap or duplicate in SSE replay")
                    check(fields["event"] == data["event_type"] and str(data["workflow_id"]) == wid, "SSE event mismatch")
                    events.append(data)
                    fields = {}
                    if (through is not None and data["event_seq"] >= through) or (stop_at and data["event_type"] == stop_at):
                        return events
                elif not line.startswith(":"):
                    name, _, value = line.partition(":")
                    value = value.lstrip(" ")
                    if name == "data" and name in fields:
                        fields[name] += "\n"+value
                    else:
                        fields[name] = value
        raise TestFailure("SSE target event was not reached before timeout")


def env_file(path):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            values[key.strip()] = val
    return values


class DBVerifier:
    """Read-only PostgreSQL proof; does not print credentials or checkpoint data."""
    def __init__(self):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise TestFailure("Install psycopg[binary] to use --verify-db; or omit this flag.") from exc
        self.psycopg, self.row_factory = psycopg, dict_row
        f = env_file(ROOT/".env")
        self.args = dict(
            host=os.getenv("PGHOST", "127.0.0.1"),
            port=int(os.getenv("PGPORT", f.get("POSTGRES_PORT", "5432"))),
            dbname=os.getenv("PGDATABASE", f.get("POSTGRES_DB", "agentflow")),
            user=os.getenv("PGUSER", f.get("POSTGRES_USER", "agentflow")),
            password=os.getenv("PGPASSWORD", f.get("POSTGRES_PASSWORD", "agentflow_dev_change_me")),
            connect_timeout=5, row_factory=dict_row)
        with self.psycopg.connect(**self.args) as conn:
            self.version = conn.execute("SHOW server_version").fetchone()["server_version"]

    def snapshot(self, wid):
        with self.psycopg.connect(**self.args) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            wf = conn.execute("SELECT status,execution_epoch,recovery_count FROM public.workflows WHERE id=%s", (wid,)).fetchone()
            check(wf is not None, "Workflow missing from PostgreSQL; confirm DB points to the API database")
            cps = conn.execute("SELECT id,node_key,execution_epoch,state FROM public.checkpoints WHERE workflow_id=%s ORDER BY id", (wid,)).fetchall()
            memories = conn.execute("SELECT memory_key,version,value FROM public.agent_memories WHERE workflow_id=%s", (wid,)).fetchall()
            keys = conn.execute("SELECT node_key,status,execution_epoch,response,owner_token,lease_until FROM public.idempotency_keys WHERE workflow_id=%s", (wid,)).fetchall()
            native = conn.execute("""SELECT checkpoint_ns,checkpoint_id,parent_checkpoint_id FROM langgraph.checkpoints
                                      WHERE thread_id=%s ORDER BY checkpoint_ns,checkpoint_id""", (wid,)).fetchall()
            completed = {r["node_key"]: {"id": r["id"], "epoch": r["execution_epoch"], "state_sha256": digest(r["state"])} for r in cps}
            memory = {r["memory_key"]: {"version": r["version"], "checkpoint_id": r["value"]["checkpoint_id"],
                                       "state_sha256": digest(r["value"]["output"])} for r in memories}
            operations = {r["node_key"]: {"status": r["status"],"epoch": r["execution_epoch"],
                                         "state_sha256": digest(r["response"]) if r["response"] is not None else None,
                                         "owner_released": r["owner_token"] is None and r["lease_until"] is None} for r in keys}
            return {"workflow": wf, "checkpoints": completed, "memories": memory, "idempotency": operations, "native_checkpoints": native}

    @staticmethod
    def validate_final(snap):
        check(snap["workflow"]["status"] == "completed", "SQL workflow status must be completed")
        check(set(snap["checkpoints"]) == set(snap["memories"]) == set(snap["idempotency"]) == set(NODES), "SQL ledger cardinality mismatch")
        check(bool(snap["native_checkpoints"]), "No native LangGraph PostgreSQL checkpoint rows")
        for n, cp in snap["checkpoints"].items():
            m, k = snap["memories"][n], snap["idempotency"][n]
            check(m["version"] == 1 and m["checkpoint_id"] == cp["id"] and m["state_sha256"] == cp["state_sha256"], f"{n}: memory mismatch or repeated write")
            check(k["status"] == "succeeded" and k["owner_released"] and k["state_sha256"] == cp["state_sha256"] and k["epoch"] == cp["epoch"], f"{n}: idempotency response mismatch")


def checkpoint_map(detail):
    return {row["node_key"]: {"id": row["id"], "epoch": row["execution_epoch"], "created_at": row["created_at"]} for row in detail["checkpoints"]}


def attempt_counts(detail):
    return {n["node_key"]: n["attempt_count"] for n in detail["nodes"]}


def by_attempt(detail, key):
    return sorted([a for a in detail["attempts"] if a["node_key"] == key], key=lambda a:a["attempt_no"])


def parallel_overlap(detail):
    attempts = [a for a in detail["attempts"] if a["node_key"] in SHARDS and a["status"] == "completed"]
    spans = [(dt(a["started_at"]),dt(a["finished_at"])) for a in attempts]
    return any(max(a[0],b[0]) < min(a[1],b[1]) for i,a in enumerate(spans) for b in spans[i+1:])


def wait_detail(client, wid, condition, timeout, poll):
    deadline=time.monotonic()+timeout
    while time.monotonic() < deadline:
        detail=client.detail(wid)
        if condition(detail):
            return detail
        if detail["status"] in TERMINAL:
            raise TestFailure(f"{wid}: reached {detail['status']} before expected state: {detail.get('error_code')}")
        time.sleep(poll)
    raise TestFailure(f"{wid}: timeout waiting for expected workflow state")


def event_one(events, kind, node=None, attempt=None):
    matched=[e for e in events if e["event_type"]==kind and (node is None or e.get("node_key")==node)
             and (attempt is None or e["payload"].get("attempt")==attempt)]
    check(len(matched)==1, f"Expected one {kind}/{node}/{attempt}; found {len(matched)}")
    return matched[0]


def validate_completed(detail, events, scenario):
    crash = scenario in ("crash", "manual_crash", "container_restart")
    retry = scenario == "transient_retry"
    expected_attempts = {n: 1 for n in NODES}
    expected_attempts["resume"] += int(crash)
    expected_attempts["analysis"] += int(retry)
    check(detail["status"]=="completed", f"Workflow failed: {detail.get('error_code')}")
    check(detail["execution_epoch"]==int(crash) and detail["recovery_count"]==int(crash), "Unexpected epoch or recovery count")
    check(attempt_counts(detail)==expected_attempts, "Unexpected node attempt counts")
    check(set(checkpoint_map(detail))==set(NODES) and len(detail["checkpoints"])==len(NODES), "Expected 8 unique durable checkpoints")
    check(all(n["status"]=="completed" for n in detail["nodes"]), "A node did not complete")
    for node in NODES:
        att=by_attempt(detail,node)
        check(len(att)==expected_attempts[node] and [a["attempt_no"] for a in att]==list(range(1,len(att)+1)), f"{node}: attempt rows mismatch")
        check(att[-1]["status"]=="completed", f"{node}: final attempt failed")
    check(parallel_overlap(detail), "No search shard attempt intervals overlapped; run at least 2 agent worker slots and a nonzero fixture delay")
    starts=Counter(e["node_key"] for e in events if e["event_type"]=="node.compute_started")
    expected_compute={n:1 for n in NODES}
    expected_compute["resume"]+=int(crash)
    check(dict(starts)==expected_compute, f"Unexpected execution entry counts: {dict(starts)}")
    complete_events=Counter(e["node_key"] for e in events if e["event_type"]=="node.completed")
    check(dict(complete_events)=={n:1 for n in NODES}, "A completion event was duplicated or missing")
    result=detail["result"]
    check(result["unique_jobs"]==100 and len(result["shortlist"])==len(result["resumes"])==10, "Expected 100 unique fixture jobs and 10 drafts")
    check(len({r["job_id"] for r in result["resumes"]})==10, "Duplicate resume job IDs")
    check(result["evaluation"]["sample_count"]==100 and result["evaluation"]["grounded_resumes"]==10, "Fixture evaluation missing")
    check(result["evaluation"]["prompt_tokens"]==result["evaluation"]["completion_tokens"]==result["evaluation"]["estimated_cost_usd"]==0, "Fixture must not incur LLM usage")
    check(len(detail["metrics"])==8+int(retry), "Metric count: interrupted attempt has no fabricated latency")
    event_one(events,"workflow.completed")
    return dict(starts)


def run_trial(client,args,scenario,index,db):
    crash=scenario in ("crash","manual_crash","container_restart")
    body={"crash_on_resume":True} if crash else {"fail_once_node":"analysis"} if scenario=="transient_retry" else {}
    key=f"part4-{scenario}-{uuid.uuid4()}"
    start=time.monotonic()
    if scenario=="transient_retry":
        # Concurrent requests race on the same request key; exactly one creates.
        with ThreadPoolExecutor(max_workers=3) as pool:
            responses=list(pool.map(lambda _:client.call("/api/v1/workflows",body,key,202),range(3)))
        check(len({r["id"] for r in responses})==1 and sum(not r["reused"] for r in responses)==1, "Concurrent request idempotency failed")
        created=responses[0]
        client.call("/api/v1/workflows",body|{"crash_on_resume":True},key,409)
    else:
        created=client.call("/api/v1/workflows",body,key,202)
        check(not created["reused"], "Unique benchmark key unexpectedly reused")
    wid=str(uuid.UUID(created["id"]))
    print(f"[{scenario} {index}] workflow {wid}", flush=True)
    before=None; sql_before=None
    if crash:
        pre=wait_detail(client,wid,lambda d:d["fault_injection"]["crash_consumed"] and
                        d["execution_epoch"]==0 and attempt_counts(d).get("resume")==1 and
                        "resume" not in checkpoint_map(d) and set(UPSTREAM)<=checkpoint_map(d).keys(),
                        args.timeout,args.poll)
        check(by_attempt(pre,"resume")[0]["status"]=="running", "Did not observe the first Resume attempt before recovery")
        before={"captured_at":utc_now(),"execution_epoch":pre["execution_epoch"],"event_cursor":pre["event_cursor"],
                "checkpoints":checkpoint_map(pre),"attempt_counts":attempt_counts(pre),"resume_attempt":by_attempt(pre,"resume")[0]}
        check(set(before["checkpoints"])==set(UPSTREAM), "Resume must not have a checkpoint at crash boundary")
        if db:
            sql_before=db.snapshot(wid)
            check(sql_before["workflow"]["execution_epoch"]==0 and set(sql_before["checkpoints"])==set(UPSTREAM), "SQL pre-recovery observation missed crash boundary; increase node lease")
            check(bool(sql_before["native_checkpoints"]), "No native checkpoints persisted before worker loss")
        print(f"  before recovery: search #{before['checkpoints']['search']['id']}, analysis #{before['checkpoints']['analysis']['id']}; no Resume checkpoint",flush=True)
        if scenario in ("manual_crash","container_restart"):
            client.replay(wid,stop_at="node.crash_point",timeout=args.timeout)
            if scenario=="container_restart":
                # OPT-IN: affects the coordinator service of the local Compose project.
                stats=client.call("/api/v1/metrics")
                check(stats["active_tasks"]==1,"Container restart requires isolated stack with exactly one active workflow")
                subprocess.run(["docker","compose","restart","-t","0","coordinator"],cwd=ROOT,check=True,timeout=60)
            else:
                # Multiple manual wakeups must not displace the valid lease or duplicate work.
                with ThreadPoolExecutor(max_workers=3) as pool:
                    acks=list(pool.map(lambda _:client.call(f"/api/v1/workflows/{wid}/resume",{},expected=202),range(3)))
                check(all(a["id"]==wid for a in acks), "Manual resume response mismatch")
    final=wait_detail(client,wid,lambda d:d["status"] in TERMINAL,args.timeout,args.poll)
    elapsed_client=round(time.monotonic()-start,3)
    events=client.replay(wid,through=final["event_cursor"],timeout=args.timeout)
    counts=validate_completed(final,events,scenario)
    cursor=before["event_cursor"] if before else max(1,len(events)//2)
    suffix=client.replay(wid,through=final["event_cursor"],after=cursor,header=True,timeout=args.timeout)
    check(suffix==events[cursor:], "Last-Event-ID replay did not reproduce the exact suffix")
    proof=None
    if crash:
        after=checkpoint_map(final)
        for n in UPSTREAM:
            check(before["checkpoints"][n]==after[n], f"{n}: checkpoint changed after crash")
            check(before["attempt_counts"][n]==attempt_counts(final)[n]==1, f"{n}: repeated upstream execution")
        check(after["resume"]["epoch"]==1 and after["evaluation"]["epoch"]==1, "Recovered nodes were not committed under the new epoch")
        lost, resumed=by_attempt(final,"resume")
        check(lost["status"]=="interrupted" and lost["error_code"]=="worker_lost" and lost["execution_epoch"]==0, "First Resume attempt was not interrupted by worker loss")
        check(resumed["status"]=="completed" and resumed["execution_epoch"]==1 and lost["worker_id"]!=resumed["worker_id"],"Recovery did not run in a different worker process/new epoch")
        point=event_one(events,"node.crash_point","resume",1)
        check(point["payload"]["drafts_prepared"]==1, "Crash was not injected after actual partial resume work")
        entry1=event_one(events,"node.compute_started","resume",1)
        entry2=event_one(events,"node.compute_started","resume",2)
        interrupted=event_one(events,"node.interrupted","resume",1)
        recovery=event_one(events,"workflow.recovering")
        committed=event_one(events,"node.completed","resume")
        check(event_one(events,"node.completed","search")["event_seq"] < event_one(events,"node.completed","analysis")["event_seq"] < entry1["event_seq"] < point["event_seq"] < recovery["event_seq"] <= interrupted["event_seq"] < entry2["event_seq"] < committed["event_seq"], "Crash/recovery event order incorrect")
        proof={"before":before,"after_checkpoints":after,"resume_attempts":[lost,resumed],
               "crash_point_event":point,"reused_upstream_nodes":len(UPSTREAM),
               "crash_marker_to_retry_start_s":seconds(point["created_at"],resumed["started_at"]),
               "crash_marker_to_completion_s":seconds(point["created_at"],final["completed_at"]),
               "upstream_measured_attempt_latency_ms":sum(m["latency_ms"] for m in final["metrics"] if m["node_key"] in UPSTREAM)}
        check(proof["crash_marker_to_retry_start_s"]>=0,"Negative recovery interval")
    if scenario=="transient_retry":
        first,second=by_attempt(final,"analysis")
        check(first["status"]=="failed" and first["error_code"]=="TemporaryAgentError" and second["status"]=="completed", "Temporary failure did not retry")
        retry_event=event_one(events,"node.retry_scheduled","analysis",1)
        actual=seconds(retry_event["created_at"],second["started_at"])
        check(actual+0.1>=retry_event["payload"]["delay_seconds"],"Retry started before persisted backoff")
        proof={"scheduled_backoff_s":retry_event["payload"]["delay_seconds"],"observed_retry_start_delay_s":actual,"concurrent_create_deduped":True,"mismatched_key_http_409":True}
    if db:
        sql_after=db.snapshot(wid)
        DBVerifier.validate_final(sql_after)
        if crash:
            for n in UPSTREAM:
                check(sql_before["checkpoints"][n]==sql_after["checkpoints"][n] and sql_before["memories"][n]==sql_after["memories"][n],f"{n}: database state/memory changed")
            a={(x["checkpoint_ns"],x["checkpoint_id"]) for x in sql_before["native_checkpoints"]}
            b={(x["checkpoint_ns"],x["checkpoint_id"]) for x in sql_after["native_checkpoints"]}
            check(a < b, "Existing native LangGraph checkpoints were not retained and extended on the same thread")
            proof["sql_before"]=sql_before
        sql_proof=sql_after
    else:
        sql_proof=None
    # Terminal wakeup and duplicate create are read-only: cannot add attempts.
    check(client.call(f"/api/v1/workflows/{wid}/resume",{},expected=202)["status"]=="completed","Terminal resume must be harmless")
    check(client.call("/api/v1/workflows",body,key,202)["id"]==wid,"Duplicate submission returned another workflow")
    reread=client.detail(wid)
    check(checkpoint_map(reread)==checkpoint_map(final) and attempt_counts(reread)==attempt_counts(final) and reread["event_cursor"]==final["event_cursor"],"Terminal duplicate caused repeat execution")
    row={"scenario":scenario,"index":index,"workflow_id":wid,"status":"passed",
         "workflow_duration_s":seconds(final["started_at"],final["completed_at"]),
         "submit_to_complete_s":seconds(final["created_at"],final["completed_at"]),
         "client_observed_s":elapsed_client,"checkpoint_count":len(final["checkpoints"]),
         "attempt_count":len(final["attempts"]),"attempt_counts":attempt_counts(final),"compute_entries":counts,
         "recovery_count":final["recovery_count"],"search_parallel_overlap":parallel_overlap(final),
         "sse_events":len(events),"sse_suffix_events":len(suffix),"unique_jobs":final["result"]["unique_jobs"],
         "resume_count":len(final["result"]["resumes"]),"fixture_accuracy":final["result"]["evaluation"]["accuracy_score"],
         "llm_tokens":sum(m["total_tokens"] for m in final["metrics"]),
         "estimated_cost_usd":sum(float(m["estimated_cost_usd"]) for m in final["metrics"]),
         "result_sha256":digest(final["result"]),"recovery_proof":proof,"db_final":sql_proof,
         "event_trace":events,"attempts":final["attempts"],"metrics":final["metrics"]}
    print(f"  PASS {row['workflow_duration_s']:.3f}s workflow, {row['checkpoint_count']} checkpoints, {row['attempt_count']} attempts, {row['sse_events']} events",flush=True)
    return row


def aggregate(rows):
    groups={}
    for name in ("baseline","crash","transient_retry","manual_crash","container_restart"):
        samples=[r for r in rows if r["scenario"]==name]
        if not samples: continue
        times=[r["workflow_duration_s"] for r in samples]
        group={"n":len(samples),"median_s":round(statistics.median(times),3),"min_s":min(times),"max_s":max(times),
               "median_submit_to_complete_s":round(statistics.median(r["submit_to_complete_s"] for r in samples),3)}
        if name in ("crash","manual_crash","container_restart"):
            delays=[r["recovery_proof"]["crash_marker_to_retry_start_s"] for r in samples]
            group["median_crash_marker_to_retry_start_s"]=round(statistics.median(delays),3)
            group["min_crash_marker_to_retry_start_s"]=min(delays)
            group["max_crash_marker_to_retry_start_s"]=max(delays)
        groups[name]=group
    if "baseline" in groups and "crash" in groups:
        groups["comparison"]={"crash_median_minus_baseline_median_s":round(groups["crash"]["median_s"]-groups["baseline"]["median_s"],3)}
    return groups


def write_reports(path,report):
    path.mkdir(parents=True,exist_ok=True)
    report["summary"]=aggregate(report["trials"])
    (path/"benchmark_results.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    with (path/"benchmark_results.csv").open("w",newline="",encoding="utf-8") as f:
        fields=["scenario","index","workflow_id","status","workflow_duration_s","submit_to_complete_s","client_observed_s","checkpoint_count","attempt_count","recovery_count","search_parallel_overlap","sse_events","unique_jobs","resume_count","fixture_accuracy","llm_tokens","estimated_cost_usd","crash_marker_to_retry_start_s"]
        w=csv.DictWriter(f,fieldnames=fields)
        w.writeheader()
        for r in report["trials"]:
            line={k:r.get(k) for k in fields}
            line["crash_marker_to_retry_start_s"]=(r["recovery_proof"] or {}).get("crash_marker_to_retry_start_s")
            w.writerow(line)
    lines=["# AgentFlow Part 4 — measured test results","",f"Status: **{report['status'].upper()}**",f"UTC: {report['started_at']}",f"Engine: {report.get('engine',{}).get('engine_version','unknown')}",f"Demo timing: `{json.dumps(report.get('engine',{}).get('demo_timing',{}))}`",
           f"Direct PostgreSQL verification: {'enabled' if report['verify_db'] else 'not requested'}",
           "", "| Scenario | Samples | Median workflow (s) | Range (s) | Median crash-marker → retry (s) |", "|---|---:|---:|---:|---:|"]
    for k,g in report["summary"].items():
        if k=="comparison": continue
        lines.append(f"| {k} | {g['n']} | {g['median_s']:.3f} | {g['min_s']:.3f}–{g['max_s']:.3f} | {g.get('median_crash_marker_to_retry_start_s','—')} |")
    comparison=report["summary"].get("comparison")
    if comparison: lines += ["",f"Observed crash median minus normal median: **{comparison['crash_median_minus_baseline_median_s']:.3f} s**."]
    lines += ["","Timing is persisted workflow started_at → completed_at; the recovery interval starts at the persisted pre-exit crash marker and ends at the second Resume attempt start. It includes lease expiry and scheduling. Synthetic fixtures, one local stack, a small number of sequential trials; not production throughput or an LLM speedup. The upstream latency sum is cumulative node latency (parallel shards overlap), not wall-clock time saved.","",
              "The JSON report includes all initial/post-recovery checkpoint IDs, execution-entry events, worker IDs, attempt epochs, optional database snapshots, result hashes and raw SSE evidence. Incomplete attempts have no invented evaluation latency or token cost."]
    if report.get("error"): lines += ["","Failure: "+report["error"]]
    (path/"benchmark_summary.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",default="http://127.0.0.1:8000",help="AgentFlow API base")
    p.add_argument("--runs",type=int,default=3,help="Number of baseline/crash pairs (1–20)")
    p.add_argument("--timeout",type=float,default=120,help="Maximum seconds per state wait")
    p.add_argument("--poll",type=float,default=0.15,help="REST polling interval seconds")
    p.add_argument("--verify-db",action="store_true",help="Read-only direct PostgreSQL verification using PG* or .env")
    p.add_argument("--skip-extra",action="store_true",help="Skip transient-retry/concurrent-create and manual-resume regressions")
    p.add_argument("--restart-coordinator",action="store_true",help="OPTIONAL disruptive extra case: restart Compose coordinator after crash marker, only in an isolated stack")
    p.add_argument("--output",type=Path,default=None,help="Report directory (must not contain existing result files)")
    args=p.parse_args()
    check(1<=args.runs<=20 and args.timeout>=15 and 0.05<=args.poll<=1, "Invalid run count, timeout or polling cadence")
    out=args.output or ROOT/"reports"/("local-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:6])
    check(not any((out/f).exists() for f in ("benchmark_results.json","benchmark_results.csv","benchmark_summary.md")), "Refusing to overwrite existing report files")
    report={"status":"running","started_at":utc_now(),"base":args.base,"python":platform.python_version(),
            "platform":platform.platform(),"verify_db":args.verify_db,"requested_pairs":args.runs,
            "poll_seconds":args.poll,"trials":[]}
    try:
        c=Client(args.base)
        health=c.call("/health/ready")
        check(health["status"]=="ready" and health.get("demo_crash_enabled"), "Enable DEMO_CRASH_ENABLED=true and restart the stack")
        check(health.get("engine_version") in {"0.4.0","0.5.0"}, "Run the Part 4 backend (rebuild Compose) for execution markers")
        report["engine"]=health
        db=DBVerifier() if args.verify_db else None
        if db: report["postgres_version"]=db.version
        for i in range(1,args.runs+1):
            normal=run_trial(c,args,"baseline",i,db)
            report["trials"].append(normal)
            recovered=run_trial(c,args,"crash",i,db)
            report["trials"].append(recovered)
            check(normal["result_sha256"]==recovered["result_sha256"],"Baseline/recovered output differs")
        if not args.skip_extra:
            for scenario in ("transient_retry","manual_crash"):
                row=run_trial(c,args,scenario,1,db)
                report["trials"].append(row)
                check(row["result_sha256"]==report["trials"][0]["result_sha256"],f"{scenario}: final output differs")
        if args.restart_coordinator:
            row=run_trial(c,args,"container_restart",1,db)
            report["trials"].append(row)
            check(row["result_sha256"]==report["trials"][0]["result_sha256"],"Container restart output differs")
        report["status"]="passed"
    except Exception as exc:
        report["status"]="failed"
        report["error"]=f"{type(exc).__name__}: {exc}"
        print(report["error"],file=sys.stderr,flush=True)
    finally:
        report["finished_at"]=utc_now()
        write_reports(out,report)
        print(f"Reports: {out.resolve()}",flush=True)
    return 0 if report["status"]=="passed" else 1


if __name__=="__main__":
    raise SystemExit(main())
