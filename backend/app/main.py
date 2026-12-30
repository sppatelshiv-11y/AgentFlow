import asyncio
import json
import time
from uuid import UUID
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import redis
from app.api.models import WorkflowCreate
from app.core.config import settings
from app.agents.live import live_ready, configured_boards, LiveConfigurationError
from app.agents.demo import DEFAULT_PROFILE
from app.core.util import json_default
from app.db.connection import connect
from app.db import repository as repo

app=FastAPI(title="AgentFlow API",version="0.5.0",description="Persistent internship workflow engine (demo and live modes)")
app.add_middleware(CORSMiddleware,allow_origins=list(settings.cors_origins),allow_credentials=False,
                   allow_methods=["GET","POST"],allow_headers=["Content-Type","Idempotency-Key","Last-Event-ID"])

def call(fn,*args):
    try: return fn(*args)
    except repo.NotFound as exc: raise HTTPException(404,str(exc)) from exc
    except repo.Conflict as exc: raise HTTPException(409,str(exc)) from exc

@app.get("/health/live")
def live(): return {"status":"ok"}

@app.get("/health/ready")
def ready():
    try:
        with connect() as conn:
            row=conn.execute("""SELECT to_regclass('public.workflows') AS ledger,
                         to_regclass('langgraph.checkpoints') AS native""").fetchone()
            if row["ledger"] is None or row["native"] is None: raise RuntimeError("Uninitialized")
        client=redis.Redis.from_url(settings.broker_url,socket_connect_timeout=2,socket_timeout=2)
        try: client.ping()
        finally: client.close()
    except Exception as exc:
        raise HTTPException(503,"PostgreSQL schema or Redis unavailable") from exc
    return {"status":"ready","demo_crash_enabled":settings.crash_enabled,
            "engine_version":"0.5.0","live_configured":live_ready(),"llm_model":settings.gemini_model,
            "demo_timing":{"fixture_delay_seconds":settings.fixture_delay,
                           "node_lease_seconds":settings.lease_seconds,
                           "dispatcher_interval_seconds":settings.dispatcher_interval}}

@app.post("/api/v1/workflows",status_code=202)
def create(body: WorkflowCreate,idempotency_key: str=Header(...,alias="Idempotency-Key",min_length=1,max_length=200)):
    key=idempotency_key.strip()
    if not key: raise HTTPException(422,"Idempotency-Key cannot be blank")
    if (body.crash_on_resume or body.fail_once_node) and not settings.crash_enabled:
        raise HTTPException(403,"Demo fault injection is disabled")
    live_config=None
    if body.mode=="live":
        if not live_ready(): raise HTTPException(503,"Live mode needs GEMINI_API_KEY and a valid GEMINI_MODEL in .env")
        if not body.consent_to_llm: raise HTTPException(422,"Confirm sending supplied skills, experience and job descriptions to Gemini")
        if body.profile.model_dump()==DEFAULT_PROFILE: raise HTTPException(422,"Enter your own candidate profile for live mode")
        if body.crash_on_resume or body.fail_once_node: raise HTTPException(422,"Fault injection is only available in demo mode")
        try: live_config={"boards":configured_boards(),"model":settings.gemini_model}
        except LiveConfigurationError as exc: raise HTTPException(503,str(exc)) from exc
    return call(repo.create_workflow,key,body.task,body.profile.model_dump(),body.crash_on_resume,body.fail_once_node,body.mode,live_config)

@app.get("/api/v1/workflows")
def workflow_list(limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0)):
    return {"items":repo.list_workflows(limit,offset),"limit":limit,"offset":offset}

@app.get("/api/v1/workflows/{workflow_id}")
def detail(workflow_id:UUID): return call(repo.workflow_detail,workflow_id)

@app.post("/api/v1/workflows/{workflow_id}/simulate-crash",status_code=202)
def simulate_crash(workflow_id:UUID): return call(repo.arm_crash,workflow_id)

@app.post("/api/v1/workflows/{workflow_id}/resume",status_code=202)
def resume(workflow_id:UUID): return call(repo.request_resume,workflow_id)

@app.get("/api/v1/metrics")
def metrics(): return repo.metrics()

@app.get("/api/v1/workflows/{workflow_id}/events")
async def events(request: Request,workflow_id:UUID,after:int|None=Query(None,ge=0),
                 last_event_id:str|None=Header(None,alias="Last-Event-ID")):
    snapshot=await asyncio.to_thread(call,repo.workflow_detail,workflow_id)
    try:
        cursor=int(last_event_id) if last_event_id else after
        if cursor is not None and (cursor<0 or cursor>snapshot["event_cursor"]): raise ValueError()
    except ValueError as exc:
        raise HTTPException(400,"Invalid event cursor") from exc
    async def stream():
        nonlocal cursor
        # No cursor: snapshot plus replay of new events only. Supplied cursor: replay.
        if cursor is None:
            cursor=snapshot["event_cursor"]
            payload={k:snapshot[k] for k in ("id","status","nodes","recovery_count","event_cursor")}
            yield f"id: {cursor}\nevent: snapshot\ndata: {json.dumps(payload,default=json_default)}\n\n"
        last_ping=time.monotonic()
        while not await request.is_disconnected():
            rows=await asyncio.to_thread(repo.read_events,workflow_id,cursor)
            for row in rows:
                cursor=row["event_seq"]
                yield f"id: {cursor}\nevent: {row['event_type']}\ndata: {json.dumps(row,default=json_default)}\n\n"
            if time.monotonic()-last_ping>=15:
                yield ": heartbeat\n\n"
                last_ping=time.monotonic()
            await asyncio.sleep(0.6 if not rows else 0.05)
    return StreamingResponse(stream(),media_type="text/event-stream",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
