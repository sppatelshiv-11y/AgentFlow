"""Standalone local HTTP smoke test (normal completion; crash proof is Part 4)."""
import argparse,json,time,urllib.request,urllib.error,uuid
from datetime import datetime

def request(base,path,body=None,key=None,expected=None):
    headers={}
    if body is not None: headers["Content-Type"]="application/json"
    if key: headers["Idempotency-Key"]=key
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=10) as res:
            if expected is not None and res.status!=expected: raise AssertionError(f"Expected {expected}, got {res.status}")
            return json.load(res)
    except urllib.error.HTTPError as exc:
        if expected==exc.code: return json.load(exc)
        raise

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--base",default="http://127.0.0.1:8000")
    p.add_argument("--timeout",type=int,default=90)
    p.add_argument("--retry",action="store_true",help="Inject one temporary analysis failure; requires demo fault injection enabled")
    args=p.parse_args()
    base=args.base.rstrip("/")
    assert request(base,"/health/ready")["status"]=="ready"
    body={"fail_once_node":"analysis"} if args.retry else {}
    key="smoke-"+str(uuid.uuid4())
    created=request(base,"/api/v1/workflows",body,key)
    duplicate=request(base,"/api/v1/workflows",body,key)
    assert created["id"]==duplicate["id"] and duplicate["reused"]
    changed=body | {"profile":{"name":"Different","graduation_year":2028,"skills":["Python"],"locations":["Remote"],"projects":[]}}
    request(base,"/api/v1/workflows",changed,key,expected=409)
    path="/api/v1/workflows/"+created["id"]
    deadline=time.monotonic()+args.timeout
    while time.monotonic()<deadline:
        wf=request(base,path)
        if wf["status"] in ("completed","failed","cancelled"): break
        time.sleep(1)
    else: raise AssertionError("Workflow timeout")
    assert wf["status"]=="completed", wf["status"]
    assert wf["result"]["unique_jobs"]==100
    assert len(wf["result"]["resumes"])==10
    assert len(wf["checkpoints"])==8
    nodes={n["node_key"]:n for n in wf["nodes"]}
    assert all(n["status"]=="completed" for n in nodes.values())
    assert nodes["analysis"]["attempt_count"]==(2 if args.retry else 1)
    assert all(nodes[k]["attempt_count"]==1 for k in ("planner","search.a","search.b","search.c","search","resume","evaluation"))
    assert request(base,path+"/resume",{})["status"]=="completed"
    request(base,path+"/simulate-crash",{},expected=409)
    # Replay stored SSE events and confirm no missing or out-of-order cursor values.
    ids=[]
    kind=None
    with urllib.request.urlopen(base+path+"/events?after=0",timeout=5) as stream:
        for raw in stream:
            line=raw.decode().rstrip("\r\n")
            if line.startswith("id: "): ids.append(int(line[4:]))
            elif line.startswith("event: "): kind=line[7:]
            elif not line and kind=="workflow.completed": break
    assert ids==list(range(1,wf["event_cursor"]+1)),ids
    a=[x for x in wf["attempts"] if x["node_key"] in ("search.a","search.b","search.c")]
    overlap=any(datetime.fromisoformat(x["started_at"])<datetime.fromisoformat(y["finished_at"]) and
                datetime.fromisoformat(y["started_at"])<datetime.fromisoformat(x["finished_at"])
                for i,x in enumerate(a) for y in a[i+1:])
    print(json.dumps({"workflow_id":wf["id"],"status":wf["status"],"unique_jobs":100,"resumes":10,
                       "checkpoints":len(wf["checkpoints"]),"analysis_attempts":nodes["analysis"]["attempt_count"],"parallel_search_overlap":overlap,"sse_events_replayed":len(ids)},indent=2))

if __name__=="__main__": main()
