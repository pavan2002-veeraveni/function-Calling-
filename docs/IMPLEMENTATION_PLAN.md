# Implementation Plan

## 1. Completed Phases

| Phase | Scope | Status | Primary Artifacts |
| --- | --- | --- | --- |
| Phase 1 — Schemas (Task 1) | Define 3 strict JSON Schema tools with `required`, `enum`, and `additionalProperties: false` + matching Pydantic models | Complete | `backend/app/agent/schemas.py`, `test_task1_*` |
| Phase 2 — Dispatch Loop (Task 2) | Implement `AgentOrchestrator` loop, `LLMProvider` protocol, `OpenAIProvider`, scoped `role: "tool"` message appending | Complete | `backend/app/agent/loop.py`, `provider.py`, `trace_01_success_loop.json` |
| Phase 3 — Parallel Calls (Task 3) | Concurrent `ThreadPoolExecutor` execution for read-only calls, preserving original `call_id` order and isolating failures | Complete | `backend/app/agent/dispatcher.py`, `trace_02_parallel_calls.json` |
| Phase 4 — Error Paths (Task 4) | Recoverable JSON envelopes for `unknown_tool`, `malformed_json`, `invalid_arguments`, `not_found`, and `tool_execution_error` | Complete | `backend/app/agent/errors.py`, `dispatcher.py`, `trace_03_error_recovery.json` |
| Phase 5 — Guardrails & Tests (Task 5) | Hop limit, timeout, retries w/ backoff, input/output budgets, quarantine, secret redaction, unit & integration pytest suite | Complete | `backend/tests/`, `backend/app/core/logging.py`, `backend/cli_runner.py` |
| Phase 6 — Full-Stack Web UI | FastAPI REST API + styled React/Vite Task Board, KPI strip, AI chat & tool trace inspector | Complete | `backend/app/main.py`, `frontend/src/` |
| Phase 7 — Dockerization | Multi-stage frontend (`nginx` + `/api` proxy), hardened non-root backend, Compose stack (`db`, `backend`, `frontend`) | Complete | `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml` |
| Phase 8 — Single Full-Stack CI/CD | Unified GitHub Actions workflow: secret scan, backend CI, frontend CI, Compose smoke test, GHCR publish, gated deploy | Complete | `.github/workflows/ci-cd.yml` |
| Phase 9 — Documentation & Audit | Complete `docs/` suite and rubric-by-rubric verification against Topic 4 requirements | Complete | `docs/*.md`, `README.md` |

## 2. Hardening Fixes Applied During Final Audit

1. **Integration test lifespan fix (`test_api.py`):** Switched `TestClient(app)` to context-manager usage (`with TestClient(app) as client:`) so `lifespan` runs `init_db()`. Added tests for structured `404` and graceful `503`.
2. **Expanded unit coverage (`test_loop_guardrails.py`):** Added failure-case tests for every task (`ValidationError` rejections, provider crash handling, barrier-verified concurrent reads, partial parallel failure isolation, unexpected `tool_execution_error` without traceback/secret leakage, oversized output quarantine, and `TraceRecorder` redaction).
3. **Parallel SQLite bug fix (`cli_runner.py` & tests):** Discovered that `sqlite:///:memory:` without `StaticPool` created isolated empty databases per worker thread during parallel `list_tasks`. Switched deterministic runner and unit tests to file-backed temporary SQLite databases, matching PostgreSQL multi-connection concurrency.
4. **Trace recorder robustness (`logging.py`):** Made default output directory repo-root-relative (`Path(__file__).resolve().parents[3] / "traces"`) and guarded `events.append()` with `threading.Lock()`.
5. **Frontend proxy bug fix (`App.tsx`):** Changed `import.meta.env.VITE_API_URL || "http://localhost:8000"` to nullish coalescing (`??`) so Docker builds with `VITE_API_URL=""` correctly route requests through nginx's same-origin `/api/` proxy.

## 3. Stretch Task & Future Enhancements Roadmap

1. **Topic 4 Stretch Task (Bonus 5 marks):** Wire `AgentOrchestrator` into a multi-step goal-planning agent loop from Topic 1 (plan → call tools → evaluate goal completion → revise) and save a trace showing tool results altering the agent's next plan step.
2. **Exact Token Accounting:** Replace character-based budgets with `tiktoken` / OpenAI response `usage` metrics (`prompt_tokens`, `completion_tokens`, estimated USD cost per trace).
3. **Database Migrations:** Add Alembic migrations (`alembic/versions/`) and run `alembic upgrade head` in container startup and CI.
4. **Live Provider Evaluation Harness:** Add an opt-in nightly workflow (gated on a repository secret) running live `gpt-4o-mini` eval prompts and recording latency/cost/recovery rate trends.
5. **Streaming UI Responses:** Add SSE streaming to `/api/agent/chat` so tool calls appear live in the UI inspector as each hop finishes.
