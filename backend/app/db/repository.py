""" PostgreSQL ledger. All writes affecting a run lock workflows first. """
from datetime import datetime, timezone
from uuid import uuid4
from psycopg.types.json import Jsonb

from app.core.config import settings
from app.core.util import fingerprint, retry_delay
from app.db.connection import connect

TERMINAL = {"completed", "failed", "cancelled"}
LOGICAL = ("planner", "search", "analysis", "resume", "evaluation")
SHARDS = ("search.a", "search.b", "search.c")

class Conflict(Exception): pass
class NotFound(Exception): pass
class Deferred(Exception): pass
class PermanentFailure(Exception): pass
class StaleOwner(Exception): pass

def lock_workflow(conn, workflow_id):
    row = conn.execute("SELECT * FROM public.workflows WHERE id=%s FOR UPDATE", (workflow_id,)).fetchone()
    if not row:
        raise NotFound("Workflow not found")
    return row

def event(conn, workflow_id, kind, node_key=None, payload=None):
    seq = conn.execute("UPDATE public.workflows SET event_cursor=event_cursor+1 WHERE id=%s RETURNING event_cursor", (workflow_id,)).fetchone()["event_cursor"]
    conn.execute("""INSERT INTO public.workflow_events(workflow_id,event_seq,event_type,node_key,payload)
                    VALUES(%s,%s,%s,%s,%s)""", (workflow_id, seq, kind, node_key, Jsonb(payload or {})))
    return seq

def enqueue(conn, workflow_id, key, name, payload, delay=0):
    conn.execute("""INSERT INTO public.task_outbox(workflow_id,dedupe_key,task_name,payload,available_at)
                    VALUES(%s,%s,%s,%s,now()+%s*interval '1 second')
                    ON CONFLICT(workflow_id,dedupe_key) DO NOTHING""",
                 (workflow_id, key, name, Jsonb(payload), delay))

def coordinator_message(conn, wid, key, delay=0):
    enqueue(conn, wid, key, "agentflow.coordinate", {"workflow_id":str(wid)}, delay)

def shard_message(conn, wid, key, epoch, token, delay=0):
    enqueue(conn, wid, f"shard:{key}:{epoch}:{token}", "agentflow.search_shard",
            {"workflow_id":str(wid),"node_key":key,"epoch":epoch}, delay)

def create_workflow(request_key, task, profile, crash_on_resume=False, fail_once_node=None, mode="demo", live_config=None):
    context = {"profile":profile,"crash_armed":crash_on_resume,"crash_consumed":False,
               "fail_once_node":fail_once_node,"failure_consumed":False}
    request={"task":task,"profile":profile,"crash_on_resume":crash_on_resume,"fail_once_node":fail_once_node}
    # Remain compatible with old demo request/operation fingerprints and volumes.
    if mode=="live":
        context.update(mode="live",live_config=live_config)
        request["mode"]="live"
    digest = fingerprint(request)
    with connect() as conn:
        row = conn.execute("""INSERT INTO public.workflows(request_key,request_hash,user_input,input_context)
                              VALUES(%s,%s,%s,%s) ON CONFLICT(request_key) DO NOTHING RETURNING *""",
                           (request_key,digest,task,Jsonb(context))).fetchone()
        if row:
            wid = row["id"]
            conn.execute("INSERT INTO public.workflow_nodes(workflow_id,node_key,agent) VALUES(%s,'planner','planner')", (wid,))
            event(conn,wid,"workflow.queued")
            coordinator_message(conn,wid,"coord:start")
            return {"id":str(wid),"status":"queued","reused":False}
        row = conn.execute("SELECT id,status,request_hash FROM public.workflows WHERE request_key=%s", (request_key,)).fetchone()
        if row["request_hash"] != digest:
            raise Conflict("Idempotency-Key already used with different request")
        return {"id":str(row["id"]),"status":row["status"],"reused":True}

def workflow_detail(wid):
    with connect() as conn:
        # Consistent snapshot including cursor: readers never see half of a commit.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        row = conn.execute("""SELECT id,user_input,plan,status,execution_epoch,recovery_count,event_cursor,
                      result,error_code,error_message,created_at,updated_at,started_at,completed_at,
                      coalesce(input_context->>'mode','demo') AS mode,
                      jsonb_build_object('enabled',%s::boolean AND coalesce(input_context->>'mode','demo')='demo',
                       'crash_armed',coalesce((input_context->>'crash_armed')::boolean,false),
                       'crash_consumed',coalesce((input_context->>'crash_consumed')::boolean,false)) AS fault_injection
                      FROM public.workflows WHERE id=%s""", (settings.crash_enabled,wid)).fetchone()
        if row is None: raise NotFound("Workflow not found")
        row["nodes"] = conn.execute("""SELECT node_key,agent,status,attempt_count,max_attempts,next_retry_at,
                             started_at,completed_at,updated_at FROM public.workflow_nodes
                             WHERE workflow_id=%s ORDER BY node_key""", (wid,)).fetchall()
        row["checkpoints"] = conn.execute("""SELECT id,node_key,execution_epoch,created_at
                              FROM public.checkpoints WHERE workflow_id=%s ORDER BY id""", (wid,)).fetchall()
        row["attempts"] = conn.execute("""SELECT node_key,attempt_no,status,worker_id,execution_epoch,
                          started_at,finished_at,error_code FROM public.node_attempts
                          WHERE workflow_id=%s ORDER BY started_at,id""", (wid,)).fetchall()
        row["metrics"] = conn.execute("""SELECT a.node_key,a.attempt_no,m.latency_ms,m.total_tokens,
                          m.estimated_cost_usd,m.accuracy_score,m.sample_count,m.evaluation_details
                          FROM public.eval_metrics m JOIN public.node_attempts a ON a.id=m.attempt_id
                          WHERE a.workflow_id=%s ORDER BY a.started_at,a.id""", (wid,)).fetchall()
        return row

def list_workflows(limit, offset):
    with connect() as conn:
        return conn.execute("""SELECT id,user_input,status,recovery_count,created_at,started_at,completed_at,coalesce(input_context->>'mode','demo') AS mode
                          FROM public.workflows ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s""",
                          (limit, offset)).fetchall()

def metrics():
    with connect() as conn:
        row = conn.execute("""SELECT count(*) FILTER (WHERE status IN ('queued','running','recovering')) AS active_tasks,
                  count(*) FILTER (WHERE status='completed') AS completed,
                  count(*) FILTER (WHERE status='failed') AS failed,
                  count(*) FILTER (WHERE status='completed' AND recovery_count>0) AS recovered_tasks
                  FROM public.workflows""").fetchone()
        denom = row["completed"]+row["failed"]
        row["success_rate"] = round(100*row["completed"]/denom,2) if denom else None
        more = conn.execute("""SELECT count(*) AS measured_attempts, sum(total_tokens) AS measured_tokens,
                    CASE WHEN count(*) FILTER (WHERE estimated_cost_usd IS NULL AND (total_tokens IS NULL OR total_tokens>0))>0 THEN NULL ELSE sum(estimated_cost_usd) END AS measured_cost_usd, avg(latency_ms) AS avg_attempt_latency_ms
                    FROM public.eval_metrics WHERE latency_ms IS NOT NULL""").fetchone()
        return row | more

def read_events(wid, since, limit=100):
    with connect() as conn:
        return conn.execute("""SELECT workflow_id,event_seq,event_type,node_key,payload,created_at
                               FROM public.workflow_events WHERE workflow_id=%s AND event_seq>%s
                               ORDER BY event_seq LIMIT %s""", (wid,since,limit)).fetchall()

def arm_crash(wid):
    if not settings.crash_enabled:
        raise Conflict("Crash simulation disabled")
    with connect() as conn:
        wf = lock_workflow(conn,wid)
        if wf["input_context"].get("mode")=="live": raise Conflict("Fault injection is only available in demo mode")
        node = conn.execute("SELECT status FROM public.workflow_nodes WHERE workflow_id=%s AND node_key='resume'",(wid,)).fetchone()
        if wf["status"] in TERMINAL or (node and node["status"] in {"running","completed","failed"}) or wf["input_context"]["crash_consumed"]:
            raise Conflict("Cannot arm: resume started, finished, or already crashed")
        if not wf["input_context"]["crash_armed"]:
            context = wf["input_context"] | {"crash_armed":True}
            conn.execute("UPDATE public.workflows SET input_context=%s WHERE id=%s",(Jsonb(context),wid))
            event(conn,wid,"workflow.crash_armed")
        return {"id":str(wid),"crash_armed":True}

def request_resume(wid):
    with connect() as conn:
        wf=lock_workflow(conn,wid)
        if wf["status"]=="completed": return {"id":str(wid),"status":"completed"}
        if wf["status"] in {"failed","cancelled"}: raise Conflict("Terminal workflow; start a new run")
        # Normal reconcile handles leases. This is only an additional, deduped wakeup.
        bucket=int(datetime.now(timezone.utc).timestamp())//5
        coordinator_message(conn,wid,f"coord:manual:{wf['execution_epoch']}:{bucket}")
        return {"id":str(wid),"status":wf["status"],"resume_requested":True}

def _nodes(conn,wid):
    return conn.execute("SELECT * FROM public.workflow_nodes WHERE workflow_id=%s ORDER BY node_key",(wid,)).fetchall()

def shard_state(wid):
    with connect() as conn:
        nodes={n["node_key"]:n["status"] for n in _nodes(conn,wid)}
        return all(nodes.get(k)=="completed" for k in SHARDS)

def coordinator_ready(wid):
    with connect() as conn:
        wf=lock_workflow(conn,wid)
        if wf["status"] in TERMINAL: return None
        # Never preempt a logical node's unexpired owner; reconciler handles expiration.
        nodes={n["node_key"]:n for n in _nodes(conn,wid)}
        cur=next((nodes.get(k) for k in LOGICAL if not nodes.get(k) or nodes[k]["status"]!="completed"),None)
        if cur and cur["status"]=="running": return None
        if cur and cur["next_retry_at"] and cur["next_retry_at"]>conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]: return None
        if wf["status"]!="running":
            conn.execute("UPDATE public.workflows SET status='running', started_at=coalesce(started_at,now()) WHERE id=%s",(wid,))
            event(conn,wid,"workflow.running")
        return wf["execution_epoch"]

def claim_node(wid, node_key, epoch, worker_id):
    with connect() as conn:
        wf=lock_workflow(conn,wid)
        if wf["execution_epoch"]!=epoch: raise StaleOwner("Epoch changed")
        node=conn.execute("SELECT * FROM public.workflow_nodes WHERE workflow_id=%s AND node_key=%s FOR UPDATE",(wid,node_key)).fetchone()
        if not node: raise PermanentFailure("Unknown workflow node")
        parents=conn.execute("""SELECT d.depends_on,c.state FROM public.node_dependencies d
                    LEFT JOIN public.checkpoints c ON c.workflow_id=d.workflow_id AND c.node_key=d.depends_on
                    WHERE d.workflow_id=%s AND d.node_key=%s""",(wid,node_key)).fetchall()
        if any(r["state"] is None for r in parents): raise Deferred("Dependencies incomplete")
        inputs={"task":wf["user_input"],"profile":wf["input_context"]["profile"],
                "node_input":node["input_data"],"parents":{r["depends_on"]:r["state"] for r in parents}}
        if wf["input_context"].get("mode")=="live":
            inputs.update(mode="live",live_config=wf["input_context"]["live_config"])
        digest=fingerprint({"version":1,"node_key":node_key,"inputs":inputs})
        op_key=f"{node_key}:v1"
        operation=conn.execute("SELECT * FROM public.idempotency_keys WHERE workflow_id=%s AND operation_key=%s FOR UPDATE",(wid,op_key)).fetchone()
        if operation and operation["request_hash"]!=digest: raise PermanentFailure("Operation fingerprint changed")
        if operation and operation["status"]=="succeeded":
            return {"cached":True,"output":operation["response"]}
        if wf["status"] in TERMINAL: raise Deferred("Terminal workflow")
        now=conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        if node["status"]=="running": raise Deferred("Node claimed; wait for reconciliation")
        if node["status"] not in {"queued","recovering"}: raise Deferred("Node not runnable")
        if node["next_retry_at"] and node["next_retry_at"]>now: raise Deferred("Retry not due")
        if node["attempt_count"]>=node["max_attempts"]: raise PermanentFailure("Retry budget exhausted")
        owner=uuid4()
        attempt_no=node["attempt_count"]+1
        conn.execute("""UPDATE public.workflow_nodes SET status='running',attempt_count=%s,
                       lease_owner=%s,lease_until=now()+%s*interval '1 second',started_at=coalesce(started_at,now()),
                       next_retry_at=NULL WHERE workflow_id=%s AND node_key=%s""",
                     (attempt_no,owner,settings.lease_seconds,wid,node_key))
        conn.execute("""INSERT INTO public.idempotency_keys(workflow_id,operation_key,node_key,request_hash,status,execution_epoch,owner_token,lease_until)
                       VALUES(%s,%s,%s,%s,'in_progress',%s,%s,now()+%s*interval '1 second')
                       ON CONFLICT(workflow_id,operation_key) DO UPDATE SET status='in_progress',
                       execution_epoch=excluded.execution_epoch,owner_token=excluded.owner_token,
                       lease_until=excluded.lease_until,response=NULL""",
                     (wid,op_key,node_key,digest,epoch,owner,settings.lease_seconds))
        attempt=conn.execute("""INSERT INTO public.node_attempts(workflow_id,node_key,attempt_no,execution_epoch,worker_id)
                        VALUES(%s,%s,%s,%s,%s) RETURNING id""",(wid,node_key,attempt_no,epoch,worker_id)).fetchone()["id"]
        event(conn,wid,"node.running",node_key,{"attempt":attempt_no})
        return {"cached":False,"node":node_key,"workflow":wid,"epoch":epoch,"owner":owner,"op":op_key,
                "attempt":attempt,"attempt_no":attempt_no,"max_attempts":node["max_attempts"],"inputs":inputs,"agent":node["agent"]}

def _owned(conn, claim):
    wf=lock_workflow(conn,claim["workflow"])
    node=conn.execute("SELECT * FROM public.workflow_nodes WHERE workflow_id=%s AND node_key=%s FOR UPDATE",
                      (claim["workflow"],claim["node"])).fetchone()
    op=conn.execute("SELECT * FROM public.idempotency_keys WHERE workflow_id=%s AND operation_key=%s FOR UPDATE",
                    (claim["workflow"],claim["op"])).fetchone()
    now=conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
    if (wf["status"] in TERMINAL or wf["execution_epoch"]!=claim["epoch"] or
        node["status"]!="running" or node["lease_owner"]!=claim["owner"] or node["lease_until"]<=now or
        not op or op["status"]!="in_progress" or op["owner_token"]!=claim["owner"] or
        op["execution_epoch"]!=claim["epoch"] or op["lease_until"]<=now):
        raise StaleOwner("Node ownership or lease lost")
    return wf

def llm_cache_get(claim,digest):
    """Fenced lookup for a completed LLM subcall, independent of node attempt."""
    with connect() as conn:
        _owned(conn,claim)
        key=f"{claim['node']}:llm:{digest}"
        row=conn.execute("""SELECT response,request_hash FROM public.idempotency_keys
                           WHERE workflow_id=%s AND operation_key=%s AND status='succeeded'""",(claim["workflow"],key)).fetchone()
        if row and row["request_hash"]!=digest: raise PermanentFailure("LLM request fingerprint changed")
        return row["response"] if row else None

def llm_cache_put(claim,digest,response):
    """Store validated subcall output; completed calls survive node retries."""
    with connect() as conn:
        _owned(conn,claim)
        key=f"{claim['node']}:llm:{digest}"
        conn.execute("""INSERT INTO public.idempotency_keys(workflow_id,operation_key,node_key,request_hash,status,execution_epoch,response)
                        VALUES(%s,%s,%s,%s,'succeeded',%s,%s) ON CONFLICT(workflow_id,operation_key) DO NOTHING""",
                     (claim["workflow"],key,claim["node"],digest,claim["epoch"],Jsonb(response)))


def heartbeat(claim):
    with connect() as conn:
        _owned(conn,claim)
        conn.execute("UPDATE public.workflow_nodes SET lease_until=now()+%s*interval '1 second' WHERE workflow_id=%s AND node_key=%s",
                     (settings.lease_seconds,claim["workflow"],claim["node"]))
        conn.execute("UPDATE public.idempotency_keys SET lease_until=now()+%s*interval '1 second' WHERE workflow_id=%s AND operation_key=%s",
                     (settings.lease_seconds,claim["workflow"],claim["op"]))

def consume_fault(claim, allow_crash):
    with connect() as conn:
        wf=_owned(conn,claim)
        ctx=wf["input_context"]
        fault=None
        if settings.crash_enabled and allow_crash and claim["node"]=="resume" and ctx["crash_armed"] and not ctx["crash_consumed"]:
            ctx=ctx | {"crash_armed":False,"crash_consumed":True}
            fault="crash"
        elif settings.crash_enabled and ctx["fail_once_node"]==claim["node"] and not ctx["failure_consumed"]:
            ctx=ctx | {"failure_consumed":True}
            fault="transient"
        if fault:
            conn.execute("UPDATE public.workflows SET input_context=%s WHERE id=%s",(Jsonb(ctx),claim["workflow"]))
            event(conn,claim["workflow"],"node.fault_injected",claim["node"],{"fault":fault})
        return fault

def record_execution_marker(claim, marker, **payload):
    """Fenced, persisted audit marker; no partial output or profile data stored."""
    if marker not in {"node.compute_started","node.crash_point"}:
        raise ValueError("Unknown execution marker")
    with connect() as conn:
        _owned(conn,claim)
        event(conn,claim["workflow"],marker,claim["node"],{
            "attempt":claim["attempt_no"],"epoch":claim["epoch"],**payload})

def _install_plan(conn,wid,output,epoch):
    conn.execute("UPDATE public.workflows SET plan=%s WHERE id=%s",(Jsonb(output),wid))
    for n in output["nodes"]:
        conn.execute("""INSERT INTO public.workflow_nodes(workflow_id,node_key,agent,input_data)
                        VALUES(%s,%s,%s,%s) ON CONFLICT(workflow_id,node_key) DO NOTHING""",
                     (wid,n["key"],n["agent"],Jsonb(n["input"])))
    for n in output["nodes"]:
        for dep in n["deps"]:
            conn.execute("""INSERT INTO public.node_dependencies(workflow_id,node_key,depends_on)
                           VALUES(%s,%s,%s) ON CONFLICT DO NOTHING""",(wid,n["key"],dep))
    for key in SHARDS:
        shard_message(conn,wid,key,epoch,"initial")

def commit_node(claim, output, latency_ms):
    wid,key=claim["workflow"],claim["node"]
    with connect() as conn:
        wf=_owned(conn,claim)
        conn.execute("""UPDATE public.idempotency_keys SET status='succeeded',owner_token=NULL,lease_until=NULL,response=%s
                    WHERE workflow_id=%s AND operation_key=%s""",(Jsonb(output),wid,claim["op"]))
        cid=conn.execute("""INSERT INTO public.checkpoints(workflow_id,node_key,operation_key,execution_epoch,state)
                          VALUES(%s,%s,%s,%s,%s) RETURNING id""",(wid,key,claim["op"],claim["epoch"],Jsonb(output))).fetchone()["id"]
        conn.execute("""UPDATE public.workflow_nodes SET status='completed',completed_at=now(),lease_owner=NULL,lease_until=NULL
                      WHERE workflow_id=%s AND node_key=%s""",(wid,key))
        conn.execute("UPDATE public.node_attempts SET status='completed',finished_at=now() WHERE id=%s",(claim["attempt"],))
        conn.execute("""INSERT INTO public.agent_memories(workflow_id,agent,memory_key,value) VALUES(%s,%s,%s,%s)
                        ON CONFLICT(workflow_id,agent,memory_key) DO UPDATE SET value=excluded.value,
                        version=public.agent_memories.version+1""",(wid,claim["agent"],key,Jsonb({"checkpoint_id":cid,"output":output})))
        live=claim["inputs"].get("mode")=="live"
        usage=output.get("_usage",{"prompt_tokens":0,"completion_tokens":0,"estimated_cost_usd":0,"model_name":"no_llm" if live else "deterministic_fixture"})
        conn.execute("""INSERT INTO public.eval_metrics(attempt_id,latency_ms,prompt_tokens,completion_tokens,estimated_cost_usd,
                         model_name,accuracy_score,sample_count,evaluation_details)
                         VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (claim["attempt"],latency_ms,usage["prompt_tokens"],usage["completion_tokens"],usage["estimated_cost_usd"],usage["model_name"],
                      output.get("accuracy_score") if key=="evaluation" else None,output.get("sample_count") if key=="evaluation" else None,
                      Jsonb({"provider":"live_ats" if live else "fixture"} | (output if key=="evaluation" else {}))))
        event(conn,wid,"node.completed",key,{"attempt":claim["attempt_no"],"checkpoint_id":cid,"latency_ms":latency_ms})
        if key=="planner":
            _install_plan(conn,wid,output,claim["epoch"])
        if key in SHARDS:
            remaining=conn.execute("SELECT count(*) AS n FROM public.workflow_nodes WHERE workflow_id=%s AND node_key=ANY(%s) AND status<>'completed'",
                                   (wid,list(SHARDS))).fetchone()["n"]
            if remaining==0: coordinator_message(conn,wid,f"coord:fan-in:{claim['epoch']}")
        if key=="evaluation":
            parents=claim["inputs"]["parents"]
            result={"provider":"synthetic_fixture","unique_jobs":parents["search"]["unique_count"],
                    "shortlist":parents["analysis"]["shortlist"],"resumes":parents["resume"]["resumes"],"evaluation":output}
            if live:
                result.update(provider="live_ats",jobs=parents["search"]["jobs"],sources=parents["search"]["sources"],
                              judgments=parents["analysis"]["judgments"],discovered_count=parents["search"]["discovered_count"])
                # Keep descriptions in the jobs list, not duplicated inside each shortlisted item.
                result["shortlist"]=[{k:v for k,v in j.items() if k!="description"} for j in result["shortlist"]]
            conn.execute("""UPDATE public.workflows SET status='completed',result=%s,completed_at=now() WHERE id=%s""",
                         (Jsonb(result),wid))
            event(conn,wid,"workflow.completed",payload={"unique_jobs":result["unique_jobs"],"resume_count":len(result["resumes"])})
        return output

def _terminal_failure(conn,wid,code):
    conn.execute("""UPDATE public.node_attempts SET status='abandoned',finished_at=now(),error_code='workflow_failed'
                    WHERE workflow_id=%s AND status='running'""",(wid,))
    conn.execute("""UPDATE public.idempotency_keys SET status='failed',owner_token=NULL,lease_until=NULL,response=NULL
                    WHERE workflow_id=%s AND status='in_progress'""",(wid,))
    conn.execute("""UPDATE public.workflow_nodes SET status='cancelled',lease_owner=NULL,lease_until=NULL,next_retry_at=NULL
                    WHERE workflow_id=%s AND status IN ('queued','running','recovering')""",(wid,))
    conn.execute("UPDATE public.workflows SET status='failed',error_code=%s,error_message=%s,completed_at=now() WHERE id=%s",
                 (code,"A workflow node failed or exhausted retries",wid))
    event(conn,wid,"workflow.failed",payload={"error_code":code})

def fail_node(claim, code, temporary, latency_ms):
    wid,key=claim["workflow"],claim["node"]
    with connect() as conn:
        _owned(conn,claim)
        again=temporary and claim["attempt_no"]<claim["max_attempts"]
        delay=retry_delay(claim["attempt_no"]) if again else 0
        conn.execute("""UPDATE public.node_attempts SET status='failed',finished_at=now(),error_code=%s WHERE id=%s""",(code,claim["attempt"]))
        conn.execute("""INSERT INTO public.eval_metrics(attempt_id,latency_ms,prompt_tokens,completion_tokens,estimated_cost_usd,model_name)
                       VALUES(%s,%s,%s,%s,%s,%s)""",(claim["attempt"],latency_ms,
                       None if claim["inputs"].get("mode")=="live" else 0,
                       None if claim["inputs"].get("mode")=="live" else 0,
                       None if claim["inputs"].get("mode")=="live" else 0,
                       claim["inputs"].get("live_config",{}).get("model","deterministic_fixture")))
        conn.execute("""UPDATE public.idempotency_keys SET status='failed',owner_token=NULL,lease_until=NULL,response=NULL
                        WHERE workflow_id=%s AND operation_key=%s""",(wid,claim["op"]))
        conn.execute("""UPDATE public.workflow_nodes SET status=%s,lease_owner=NULL,lease_until=NULL,
                      next_retry_at=CASE WHEN %s THEN now()+%s*interval '1 second' ELSE NULL END
                      WHERE workflow_id=%s AND node_key=%s""",("recovering" if again else "failed",again,delay,wid,key))
        if again:
            event(conn,wid,"node.retry_scheduled",key,{"attempt":claim["attempt_no"],"delay_seconds":delay,"error_code":code})
            if key in SHARDS: shard_message(conn,wid,key,claim["epoch"],f"retry:{claim['attempt_no']}",delay)
            else: coordinator_message(conn,wid,f"coord:retry:{key}:{claim['epoch']}:{claim['attempt_no']}",delay)
        else:
            event(conn,wid,"node.failed",key,{"error_code":code})
            _terminal_failure(conn,wid,code)

def reconcile_one(wid):
    """Reclaim expired leases and regenerate lost messages. Never override an active coordinator."""
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked",(str(wid),)).fetchone()["locked"]:
            return
        wf=lock_workflow(conn,wid)
        if wf["status"] in TERMINAL: return
        nodes=_nodes(conn,wid)
        now=conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
        expired=[n for n in nodes if n["status"]=="running" and n["lease_until"] and n["lease_until"]<=now]
        epoch=wf["execution_epoch"]
        if expired:
            # Logical node crashed: fence the previous coordinator generation.
            logical_loss=any(n["node_key"] in LOGICAL for n in expired)
            if logical_loss:
                epoch+=1
                expired=[n for n in nodes if n["status"]=="running"]
            conn.execute("""UPDATE public.workflows SET status='recovering',execution_epoch=%s,
                            recovery_count=recovery_count+1 WHERE id=%s""",(epoch,wid))
            event(conn,wid,"workflow.recovering",payload={"epoch":epoch,"reason":"expired_worker_lease"})
            for n in expired:
                key=n["node_key"]
                exhausted=n["attempt_count"]>=n["max_attempts"]
                conn.execute("""UPDATE public.node_attempts SET status='interrupted',finished_at=now(),error_code='worker_lost'
                                 WHERE workflow_id=%s AND node_key=%s AND attempt_no=%s AND status='running'""",
                             (wid,key,n["attempt_count"]))
                conn.execute("""UPDATE public.idempotency_keys SET status='failed',owner_token=NULL,lease_until=NULL,response=NULL
                                 WHERE workflow_id=%s AND node_key=%s AND status='in_progress'""",(wid,key))
                conn.execute("""UPDATE public.workflow_nodes SET status=%s,lease_owner=NULL,lease_until=NULL,
                                  next_retry_at=CASE WHEN %s THEN NULL ELSE now() END WHERE workflow_id=%s AND node_key=%s""",
                             ("failed" if exhausted else "recovering",exhausted,wid,key))
                event(conn,wid,"node.interrupted",key,{"attempt":n["attempt_count"],"epoch":epoch})
                if exhausted:
                    event(conn,wid,"node.failed",key,{"error_code":"worker_lost_retry_exhausted"})
                    _terminal_failure(conn,wid,"worker_lost_retry_exhausted")
                    return
            nodes=_nodes(conn,wid)
        bucket=int(now.timestamp())//5
        by_key={n["node_key"]:n for n in nodes}
        # Shards are independent; reconnect or lost broker delivery is harmless.
        if by_key.get("planner",{}).get("status")=="completed":
            for key in SHARDS:
                n=by_key.get(key)
                if n and n["status"] in {"queued","recovering"} and (not n["next_retry_at"] or n["next_retry_at"]<=now):
                    shard_message(conn,wid,key,epoch,f"reconcile:{n['attempt_count']}:{bucket}")
        for key in LOGICAL:
            n=by_key.get(key)
            if not n: break
            if n["status"]=="completed": continue
            if n["status"] not in {"queued","recovering"} or (n["next_retry_at"] and n["next_retry_at"]>now):
                break
            # The initial planner invocation creates shard outbox rows; the search
            # fan-in must not spin while agents are still executing.
            if key=="search" and not all(by_key.get(s,{}).get("status")=="completed" for s in SHARDS):
                break
            coordinator_message(conn,wid,f"coord:reconcile:{epoch}:{key}:{n['attempt_count']}:{bucket}")
            break

def active_workflow_ids():
    with connect() as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM public.workflows WHERE status IN ('queued','running','recovering') ORDER BY created_at").fetchall()]

def mark_unexpected_failure(wid, epoch, code):
    with connect() as conn:
        wf=lock_workflow(conn,wid)
        if wf["execution_epoch"]==epoch and wf["status"] not in TERMINAL:
            _terminal_failure(conn,wid,code)
