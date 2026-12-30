# Part 3 validation

## Environment and scope

React 19.1, TypeScript 5.8, Vite 6.3, Vitest 3.2, Playwright 1.62.1 and Chromium (headless). The browser ran against the actual Part 2 FastAPI API, PostgreSQL 16.2, Redis 6.2.14, Celery coordinator/agent workers and outbox dispatcher. Vite proxied same-origin HTTP and SSE calls; Docker/Nginx binaries were not available here, so the Compose YAML/dependency graph and Nginx configuration were reviewed but Docker container deployment was not executed. The real local services were initialized in a temporary database with the existing SQL schema.

## Observed results

| Check | Result |
|---|---|
| TypeScript typecheck and Vite production build | Passed |
| Vitest model/status/formatting/event tests | 6 passed |
| Real API readiness and metrics | Passed |
| Submit workflow from modal | Passed |
| Normal run | Completed, 100 fixture internships, 10 resume drafts |
| Export workflow output | Passed (JSON download) |
| Existing-run Simulate crash button | Passed |
| Manual Resume button | Passed |
| Worker-loss recovery | Completed, 1 recovery, 8 checkpoints |
| Search logical node attempts | 1 |
| Analysis attempts | 1 |
| Resume attempts | 2 |
| SSE recovered-run event replay | 25 events, all replayed |
| Temporary SSE 503 then reconnect | Passed; REST detail available during interruption |
| Switch workflow and reload selected run | Passed |
| Run history status filter | Passed in isolated test DB |
| Desktop screenshot visual inspection | Passed at 1440 × 1000 viewport |
| Mobile screenshot visual inspection | Passed at 390 × 844 viewport with no document horizontal overflow |
| Browser page errors | 0 |

The successful final run deliberately terminated a Celery prefork child once, not the whole server/database. Data was synthetic and no LLM was called; the displayed 84% fixture-label evaluation is not real-world job-match accuracy. Wall-time observations in a browser test are not production benchmarks. A formal repeated crash/benchmark suite is still reserved for Part 4.

## Fixes made during testing

- The environment's system Chromium wrapper pointed to a missing binary; a temporary bundled headless Chromium was used for tests only. It is not packaged.
- Initial mobile history layout overflowed horizontally because a visually hidden table heading escaped its scroll container; the scroll container now establishes a positioning context and its own width.
- SSE handles both native reconnection and explicit reopen with the last sequence after a permanent HTTP error; tested by injecting a temporary 503 response for the stream.
- Additive API fields expose only crash-control state and capability; no profile information is returned by the new fields.

## Reproduce

With the complete local stack running in development mode:

```bash
cd frontend
npm ci
npm run build
npm test
npx playwright install chromium
npm run test:browser
```

The browser smoke script assumes an isolated test database with no failed workflows (for the filter test), and DEVMODE fault injection enabled via DEMO_CRASH_ENABLED=true. It creates two workflows and does not delete them. To test with a separate browser executable, set BROWSER_EXECUTABLE. Set DASHBOARD_URL to use a custom port. Test screenshot files are local and excluded from the distribution.
