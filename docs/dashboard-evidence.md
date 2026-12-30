# Dashboard recovery evidence

Both images were captured from the actual AgentFlow 0.5 application with real PostgreSQL, Redis, Celery, FastAPI and React services in a clean isolated local test stack. The internship and candidate inputs were synthetic; live Gemini mode was not invoked. The test used a 12-second node lease, 1-second fixture delay, and 0.4-second dispatcher interval.

- [Worker crash](assets/dashboard-crash.png): shows workflow f8b3153b, six saved upstream checkpoints, completed Search and Analysis, and the worker-loss event. Resume still appears running until the dispatcher detects the expired lease.
- [Recovered workflow](assets/dashboard-recovered.png): same workflow ID, recovery count one, eight saved checkpoints, completed stages, one attempt for Search and Analysis, and two attempts for Resume. The final output shows 100 fixture listings and ten resume drafts. The 84% accuracy is against synthetic fixture labels, not live job relevance.

The existing browser smoke test finished successfully. It exercised normal completion, crash injection using the dashboard, manual resume request, recovery, JSON export, replay of 35 workflow events, SSE reconnect, history switching and a mobile viewport. No browser page errors or horizontal mobile overflow were observed.

Reproduce after starting the local stack with demo crash enabled:

```powershell
cd frontend
npm ci
npx playwright install chromium
npm run test:browser
```

See [browser smoke test source](../frontend/tests/browser-smoke.mjs) for exact assertions. The separate [recovery benchmark](../reports/verified-run/demo-v05/benchmark_summary.md) uses shorter timing settings and additional database verification. The screenshot run is not a hosted service or a live LLM benchmark.
