# AgentFlow 0.5 — live integrations

The default request remains an offline demo and keeps pre-0.5 database request and operation fingerprints unchanged. Live requests are opt-in:

```json
{
  "mode": "live",
  "consent_to_llm": true,
  "profile": {
    "name": "Your Name",
    "graduation_year": 2028,
    "skills": ["Python", "FastAPI", "SQL"],
    "projects": ["Your confirmed education or work fact"],
    "locations": ["India", "Remote", "Bengaluru"]
  }
}
```

POST /api/v1/workflows, with a unique Idempotency-Key, creates a durable run. Do not use the demo crash/failure flags in live mode. GET /health/ready exposes live_configured and llm_model (configuration presence only, not key validity), never the API key. GET /api/v1/workflows/{id} exposes mode, attempts, checkpoints, and live results. The result contains all analyzed posting data, source coverage, eligibility/pay classification and matching reasons, shortlist, resume drafts, and evaluation. The system sends the candidate skills, supplied facts, preferred locations and graduation year to Gemini, but not the name field. The system does not include automatic job applications, tools for the LLM, or arbitrary URL requests from LLM output.

## Provider interfaces

- Greenhouse official Job Board API: https://docs.greenhouse.io/job-board (public GET jobs; content=true).
- Lever official Postings API: https://github.com/lever/postings-api (published listings; mode=json).
- Ashby official public posting API: https://developers.ashbyhq.com/docs/public-job-posting-api (public listed jobs).
- Gemini REST content generation: https://ai.google.dev/api/generate-content (JSON mode, usage metadata, x-goog-api-key header).
- Configurable Gemini model: https://ai.google.dev/gemini-api/docs/models. Default gemini-3.5-flash-lite; change GEMINI_MODEL to a currently available compatible model if needed.

Search submits only GET requests to fixed official ATS hosts with constrained board tokens, bounded response sizes, HTML stripping, and no redirects. Job links must be HTTPS. Model prompts explicitly treat posting text as untrusted data and give no tools or external actions. Model IDs, score ranges, employment/eligibility labels and evidence indices are validated before committing. Search filters and model rankings are heuristic and must not be treated as authoritative hiring decisions. No real-world accuracy is claimed. Any candidate evidence provided by the user may be transmitted to Gemini; do not paste confidential facts.

## Durability

Mode, board list and model are persisted in the workflow context; the key stays in the worker environment. No schema migration is needed: successful validated paid model response subcalls are persisted as extra idempotency_keys rows under the current node, after lease and epoch ownership verification. Retries use a request fingerprint to reuse the exact cached response. Application node checkpoints and LangGraph controls stay unchanged. A crash before the response transaction commits can still trigger another external request; recorded token usage is not a complete billing ledger. Confirm provider usage and quotas separately.

Latencies are recorded for node attempts. Prompt and completion token counts reflect accepted response usage (completion includes other tokens reported in the total); costs are nullable unless rates are supplied. Failed attempts may have unknown usage. Provider connection errors, 429 and server failures use persisted exponential backoff; invalid authorization/model requests fail visibly. A partial board scan reports unavailable boards rather than fabricating jobs.

## Validation

The prior Part 4 benchmark remains historical. See reports/verified-run/live-ats-probe.json for a real public ATS probe, and live-mocked-integration.json for a test against real PostgreSQL/Redis/Celery using mocked external HTTP responses. Actual Gemini credentials are not provided, so there is no claim of a successful real Gemini inference call or real job suitability benchmark. The default boards are a bounded employer list, not a global search index. Run a small live workflow locally with your API key and inspect provider conditions before relying on output.

The full local mock run exercised real PostgreSQL, Redis, Celery and LangGraph; 27 normalized jobs, 10 factual drafts, 8 application checkpoints, and 3 validated subcall cache rows. A deliberate provider rate-limit fault after the first analysis batch resulted in two Analysis attempts; the first successful 20-job call was not sent again. The original Part 4 baseline/crash/retry/manual-resume suite also passed against 0.5 with direct database checks (reports/verified-run/demo-v05). Mock worker/check code is provided under tests/ for isolated developer environments only. They are not the production worker and must not be attached to an existing user database. For ordinary offline unit tests run `python -m unittest discover -s ../tests -p "test_*.py" -v` from backend.

For actual public board connectivity only, from project root: `python tests/probe_live_ats.py`. This is read-only, does not read profile data or call Gemini, and does not guarantee eligibility.

The final configured 25-board live probe returned HTTP success from all 25 and 138 unique technical internship postings before capping to 100; counts are historical and no LLM-based suitability was verified. The separate initial 30-board probe included 404s; unavailable tokens were removed from defaults. The final 25-board report is reports/verified-run/live-ats-final-probe.json.

Validation of 0.5: 15 Python unit tests passed, 6 frontend unit tests passed, TypeScript and Vite build passed, the full mocked-provider live workflow passed against actual PostgreSQL/Redis/Celery/LangGraph, four offline demo regression runs with direct PostgreSQL verification passed, and a live-mode Chromium browser smoke test against that mock-provider stack passed (source coverage, posting navigation links, individual resume text download, mobile overflow, no console errors). The actual Gemini inference endpoint still requires the user's own valid key. Docker Desktop/Compose build and upgrade are intended for the user's machine; the 0.5 runtime integration tests here used direct local processes instead of Docker.
