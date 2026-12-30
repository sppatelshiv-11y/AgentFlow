"""TEST ONLY: asserts the isolated mock worker pipeline, not actual Gemini."""
import json,time,uuid,urllib.request,urllib.error,os
from pathlib import Path
from app.db.connection import connect
if os.environ.get("AGENTFLOW_MOCK_TEST")!="1" or os.environ.get("GEMINI_API_KEY")!="mock-key": raise RuntimeError("Use only with isolated mock workers")
BASE=os.environ.get("MOCK_API_BASE","http://127.0.0.1:58000")
def call(path,body=None):
    headers={"Content-Type":"application/json","Idempotency-Key":str(uuid.uuid4())}
    with urllib.request.urlopen(urllib.request.Request(BASE+path, data=json.dumps(body).encode() if body is not None else None,headers=headers),timeout=5) as r:return json.load(r)
p={"name":"Test Candidate","graduation_year":2028,"skills":["Python","React"],"projects":["Built APIs in Python"],"locations":["India"]}
try:call("/api/v1/workflows",{"mode":"live","profile":p})
except urllib.error.HTTPError as e:assert e.code==422
else:raise AssertionError("Missing consent was not blocked")
wid=call("/api/v1/workflows",{"mode":"live","profile":p,"consent_to_llm":True})["id"]
for i in range(360):
    d=call("/api/v1/workflows/"+wid)
    if d["status"] in ("completed","failed"): break
    time.sleep(.5)
assert d["status"]=="completed",d
r=d["result"]
assert r["provider"]=="live_ats" and r["unique_jobs"]==27 and len(r["resumes"])==10
assert d["mode"]=="live" and not d["fault_injection"]["enabled"]
assert len(d["checkpoints"])==8
counts={n["node_key"]:n["attempt_count"] for n in d["nodes"]}
assert counts["analysis"]==2 and counts["search"]==counts["resume"]==1,counts
calls=(Path(os.environ["MOCK_LOG_DIR"])/"calls.txt").read_text().splitlines()
assert calls==["analysis-20","analysis-7","analysis-7","resume"],calls
with connect() as c:
    cached=c.execute("SELECT node_key,status FROM public.idempotency_keys WHERE workflow_id=%s AND operation_key LIKE %s",(wid,"%:llm:%")).fetchall()
    assert len(cached)==3 and all(x["status"]=="succeeded" for x in cached),cached
    metric=c.execute("SELECT m.prompt_tokens,m.completion_tokens,a.node_key FROM public.eval_metrics m JOIN public.node_attempts a ON a.id=m.attempt_id WHERE a.workflow_id=%s AND a.status='completed' AND a.node_key IN ('analysis','resume')",(wid,)).fetchall()
    assert sum(x["prompt_tokens"] for x in metric)==300 and sum(x["completion_tokens"] for x in metric)==180,metric
assert r["evaluation"]["grounded_resumes"]==10 and r["evaluation"]["accuracy_score"] is None
assert r["evaluation"]["prompt_tokens"]==300 and r["evaluation"]["completion_tokens"]==180
assert all(x["url"].startswith("https://") for x in r["shortlist"])
print(json.dumps({"status":"passed","provider_transport":"mocked","workflow":wid,"job_count":r["unique_jobs"],"resume_count":len(r["resumes"]),"checkpoints":len(d["checkpoints"]),"attempt_counts":counts,"validated_llm_cache_rows":len(cached),"llm_transport_calls":calls,"accepted_prompt_tokens":300,"accepted_completion_tokens":180},indent=2))
