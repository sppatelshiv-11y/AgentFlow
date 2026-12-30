# AgentFlow — 90-second recruiter demo

## Prepare (before recording)

- Start Docker Desktop and the existing Compose stack.
- Open http://localhost:5173; make sure the dashboard says API online.
- Use **demo mode** so no personal candidate data or Gemini API key appears.
- If the stack has historical runs, choose your new workflow in the run history. Do not delete database volumes.
- Enable the Resume crash when starting the run. If needed, record an uninterrupted run and a crash run separately.

## Script (Hinglish)

**0–15 seconds — problem**

"Imagine ek AI agent internship search kar raha hai. Search aur job analysis complete ho chuke hain, but resume generation ke time worker crash ho gaya. Agar completed work save nahi hua, toh poori pipeline dobara chalani pad sakti hai. AgentFlow isi problem ko solve karta hai."

**15–35 seconds — architecture and run**

"Yeh dashboard FastAPI backend se real-time SSE updates receive karta hai. LangGraph agents ko orchestrate karta hai, Celery aur Redis independent search tasks manage karte hain, aur PostgreSQL har completed node ka persistent checkpoint store karta hai. Main ab demo workflow start kar raha hoon with a simulated Resume crash."

Show Planner, Search and Analysis completion.

**35–65 seconds — recovery proof**

"Resume generate hote time ek Celery worker child intentionally terminate hota hai. PostgreSQL mein previous checkpoints safe hain. Lease expire hone ke baad dispatcher same workflow ko recover karta hai. Notice karo, Search aur Analysis ke attempts one hain, aur Resume ke attempts two. Completed nodes repeat nahi hue."

Wait for actual recovery; show attempts and recovered-task count. If default lease makes this section longer, keep footage honest rather than making it look instantaneous.

**65–90 seconds — result**

"Evaluation complete ho gayi, aur final output available hai. Is demo mein 100 synthetic internship listings hain aur up to 10 personalized draft resumes. Live mode public employer boards aur Gemini integrate karta hai. Is project ka main focus reliable AI execution hai: checkpointing, retries, idempotency aur crash recovery."

Show workflow output and export; finish with the repository.

## English one-line interview pitch

"AgentFlow is a persistent AI workflow engine that uses LangGraph, PostgreSQL and Celery to recover interrupted multi-agent pipelines from their last committed checkpoint instead of recomputing completed steps."

## Claims to keep accurate

- The injected crash is a real worker-process exit, not an animated dashboard failure and not a test of total datacenter/database failure.
- The deterministic demo validates recovery; it does not prove live job-match accuracy.
- Live model availability and quota depend on the configured Gemini account.
- It is a local single-user MVP; the public GitHub repository does not mean the service is deployed online.
