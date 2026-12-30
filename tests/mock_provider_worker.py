"""TEST ONLY: run an isolated Celery worker with synthetic HTTP transport.
Never start this against your actual AgentFlow project or database.
Set PYTHONPATH=backend and AGENTFLOW_MOCK_TEST=1, plus isolated PG/Redis ports.
"""
import json,os
from pathlib import Path
from urllib.parse import urlsplit
from app.agents import live
from app.workers.celery_app import celery_app
if os.environ.get("AGENTFLOW_MOCK_TEST")!="1" or os.environ.get("GEMINI_API_KEY")!="mock-key": raise RuntimeError("Opt into isolated mock integration only")
log=Path(os.environ["MOCK_LOG_DIR"])
def provider(url,*,payload=None,headers=None,**kwargs):
    if "googleapis.com" in url:
        data=json.loads(payload["contents"][0]["parts"][0]["text"])
        jobs=data["jobs"]
        resume="drafts array" in payload["systemInstruction"]["parts"][0]["text"]
        label="resume" if resume else f"analysis-{len(jobs)}"
        with open(log/"calls.txt","a") as f:f.write(label+"\n")
        if not resume and len(jobs)<20:
            try:
                fd=os.open(log/"failed-once",os.O_CREAT|os.O_EXCL|os.O_WRONLY)
            except FileExistsError: pass
            else:
                os.close(fd)
                raise live.ProviderTemporaryError("simulated rate limit")
        out={"drafts":[{"id":j["id"],"skill_indices":[0,1],"project_indices":[0]} for j in jobs]} if resume else {"judgments":[{"id":j["id"],"score":.86,"eligible":"yes","paid":"unknown","reason":"Relevant supplied Python and React skills","matched_skill_indices":[0,1]} for j in jobs]}
        return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(out)}]}}],"usageMetadata":{"promptTokenCount":100,"totalTokenCount":160}}
    if "greenhouse" in url:
        return {"jobs":[{"id":i,"title":f"Software Engineer Intern {i}","location":{"name":"India"},"content":"Python, React, backend APIs","absolute_url":f"https://boards.greenhouse.io/test/jobs/{i}"} for i in range(1,10)]}
    if "lever" in url:
        return [{"id":str(i),"text":f"Backend Intern {i}","categories":{"location":"India","commitment":"Intern"},"descriptionPlain":"Python React APIs","hostedUrl":f"https://jobs.lever.co/test/{i}"} for i in range(1,10)]
    return {"jobs":[{"title":f"AI Intern {i}","location":"India","employmentType":"Intern","descriptionPlain":"Python React APIs","jobUrl":f"https://jobs.ashbyhq.com/test/{i}","isListed":True} for i in range(1,10)]}
live.request_json=provider
celery_app.start(__import__("sys").argv[1:])
