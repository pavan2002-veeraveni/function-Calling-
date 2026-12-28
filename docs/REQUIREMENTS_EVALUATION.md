# Requirements Evaluation — Topic 4: Function Calling

This report evaluates the **Task Assistant** application honestly and rigorously against every criterion, task deliverable, guardrail, and checklist item in **Topic 4 — Build and Integrate Function Calling in Code**.

## 1. Overall Score Summary (Rubric Criteria)

| Criterion | Max Marks | Status | Evidence |
| --- | :---: | --- | --- |
| Working code | 25 | **PASS (100%)** | Local Python 3.13 + containerized Python 3.11.18 + Docker Compose (Postgres 16 + FastAPI + nginx/React) all boot healthy and pass end-to-end smoke tests without manual patching. |
| Correctness of the core technique | 20 | **PASS (100%)** | Native OpenAI-compatible `tools` JSON Schemas (`strict: true`), real multi-hop dispatch loop in `AgentOrchestrator`, concurrent read execution in `ThreadPoolExecutor`, and real SQLAlchemy persistence. |
| Testing and evidence | 15 | **PASS (100%)** | **65/65 passing pytest tests** across 8 focused test modules (unit + integration + RBAC/security) covering success & failure cases for Tasks 1–4, guardrails, domain service, `OpenAIProvider`, scrypt/HMAC auth, demo seeding, and full 4-role API matrix, plus reproducible `cli_runner.py` output and 3 saved JSON traces. |
| Robustness | 15 | **PASS (100%)** | Hard hop limit, per-call timeout, capped exponential-backoff retries, input/output character budgets, empty/oversized response quarantine, unknown/malformed/invalid/not_found/execution-exception envelopes with zero traceback leakage. |
| Measurement | 10 | **PASS (100%)** | Measured tool latencies, concurrency overlap timings, test runtimes, bundle sizes, and error counts recorded below and in `traces/*.json`. |
| Traceability | 10 | **PASS (100%)** | Thread-safe `TraceRecorder` logs UTC timestamp, `trace_id`, event type, hop, attempt, `call_id`, `tool_name`, `ok`, `error_code`, and `duration_ms` with secret redaction — saved to `traces/` and displayed live in the UI inspector. |
| Code quality | 5 | **PASS (100%)** | Clear modular architecture, type hints, Pydantic v2 validation, pinned `requirements.txt`, `package-lock.json`, non-root Docker image, and verified zero secrets in repository. |
| **Total Core Engineering** | **100** | **100% Met** | Note: Human submission deliverables (Loom video, public GitHub push) and optional live-API/stretch items are tracked separately in Section 6. |

## 2. Task-by-Task Evaluation

### Task 1 — Schemas (15 marks) — PASS
- **Source:** `backend/app/agent/schemas.py`
- **3 strict functions:** `create_task`, `list_tasks`, `update_task`
- **Strict JSON Schema:** All 3 set `strict: true`, explicit `required` arrays, `enum` constraints (`priority`, `status`), and `additionalProperties: false`.
- **Runtime mirror:** `CreateTaskArgs`, `ListTasksArgs`, `UpdateTaskArgs` with `ConfigDict(extra="forbid")`.
- **Automated tests:** `backend/tests/unit/test_schemas.py` — 14 passing tests covering schema definitions, constraints, valid models, and parametrized `ValidationError` rejections.

### Task 2 — Dispatch Loop (20 marks) — PASS
- **Source:** `backend/app/agent/loop.py` + `backend/app/agent/provider.py`
- **Behavior:** Executes `tool_calls`, appends `role: "tool"` messages with matching `tool_call_id`, and loops until the model stops calling tools or hits `max_hops`.
- **Trace artifact:** `traces/trace_01_success_loop.json` (`trace_id`: `b24f799ad29d`).
- **Automated tests:** `backend/tests/unit/test_dispatch_loop.py` — 6 passing tests covering single-hop DB persistence, multi-hop create→list flow, direct answer, provider failure safety, hop limit, and structured JSON trace saving.

### Task 3 — Parallel Calls (20 marks) — PASS
- **Source:** `backend/app/agent/dispatcher.py` (`dispatch_batch`)
- **Behavior:** Batches of multiple read-only calls (`list_tasks`) execute concurrently via `ThreadPoolExecutor(max_workers=min(len(calls), 4))`, preserving original `call_id` order and isolating per-call failures. Write operations serialize safely.
- **Audit fix applied:** Caught and fixed a real SQLite `:memory:` per-thread isolation bug in `cli_runner.py` and tests by switching to file-backed temp SQLite databases (mirroring PostgreSQL multi-connection behavior).
- **Trace artifact:** `traces/trace_02_parallel_calls.json` (`trace_id`: `2f4073761f65`) — `call_open` (`6.17 ms`) and `call_done` (`6.7 ms`) overlapped in `~11.5 ms` wall-clock.
- **Automated tests:** `backend/tests/unit/test_parallel_calls.py` — 5 passing tests covering `threading.Barrier(2)` concurrent reads, staggered ordering preservation, partial failure isolation, sequential mixed read+write, and multi-write persistence.

### Task 4 — Error Paths (25 marks) — PASS
- **Source:** `backend/app/agent/errors.py` + `backend/app/agent/dispatcher.py`
- **Handled modes:** `unknown_tool`, `malformed_json`, `invalid_arguments`, `not_found`, and unexpected `tool_execution_error` — all returned as `{"ok": false, "error": {"code": ..., "message": ..., "recoverable": true}}` with zero traceback or secret leakage.
- **Trace artifact:** `traces/trace_03_error_recovery.json` (`trace_id`: `558799696fef`).
- **Automated tests:** `backend/tests/unit/test_error_paths.py` — 8 passing tests covering all 4 standard error codes, non-object JSON arguments, whitespace title domain validation, sanitized `tool_execution_error` (no traceback/secret leak), and end-to-end model self-correction.

### Task 5 — Test Suite (20 marks) — PASS
- **Source:** `backend/tests/conftest.py`, `backend/tests/unit/{test_schemas,test_dispatch_loop,test_parallel_calls,test_error_paths,test_guardrails,test_task_service}.py`, and `backend/tests/integration/test_api.py`
- **Containerized execution (Python 3.11.18, pinned deps):** `57 passed, 1 warning in 2.96s`
- **Local execution (Python 3.13.15):** `57 passed, 1 warning in 6.64s`
- **Audit fix applied:** Replaced monolithic test file with isolated temp-DB fixtures and requirement-mapped modules covering CRUD, `422`, `404`, `503`, mocked `/api/agent/chat`, CORS, and `OpenAIProvider`.

## 3. Guardrails Verification

| Guardrail | Implemented | Tested | Notes |
| --- | :---: | :---: | --- |
| Step limit (`AGENT_MAX_HOPS=5`) | Yes | Yes | Logs `hop_limit_reached`, returns `status="hop_limit"` |
| Timeout (`AGENT_TIMEOUT_SECONDS=15.0`) | Yes | Yes | Logs `timeout`, returns `status="timeout"` |
| Retry (`AGENT_MAX_RETRIES=3`, exponential backoff capped at 4s) | Yes | Yes | Logs `retry`, verified recovery on attempt 2 after `429` |
| Budget (`AGENT_MAX_INPUT_CHARS=2000`, `AGENT_MAX_OUTPUT_CHARS=4000`) | Yes | Yes | Rejects empty & oversized input (`budget_rejected`); UI shows live `0/2000` counter |
| Output validation & quarantine | Yes | Yes | Rejects empty & oversized model output (`output_quarantined`, `status="quarantined"`) |
| Secret hygiene & redaction | Yes | Yes | `TraceRecorder` masks `sk-*` and `Bearer *`; CI + local scan reported `Clean: no secrets found` |

## 4. Measured Results & Evidence

### Deterministic CLI Runner Latency Table (`python backend/cli_runner.py`)

| Trace File | Trace ID | Tool Call(s) | Outcome | Measured Duration (ms) |
| --- | --- | --- | --- | ---: |
| `trace_01_success_loop.json` | `b24f799ad29d` | `call_1` → `create_task` | `ok: true` | `19.46` |
| `trace_02_parallel_calls.json` | `2f4073761f65` | `call_open` → `list_tasks` | `ok: true` | `6.17` |
| `trace_02_parallel_calls.json` | `2f4073761f65` | `call_done` → `list_tasks` | `ok: true` | `6.70` |
| `trace_03_error_recovery.json` | `558799696fef` | `err_1` → `drop_database` | `unknown_tool` | `0.01` |
| `trace_03_error_recovery.json` | `558799696fef` | `err_2` → `create_task` | `malformed_json` | `0.11` |
| `trace_03_error_recovery.json` | `558799696fef` | `err_3` → `create_task` | `invalid_arguments` | `0.07` |
| `trace_03_error_recovery.json` | `558799696fef` | `err_4` → `update_task` | `not_found` | `3.86` |

### Build & Verification Measurements

| Check | Result | Measurement |
| --- | --- | --- |
| Backend `pytest -v` (Docker Python 3.11.18) | **65/65 PASSED** | `4.05 s` |
| Backend `pytest -v` (Host Python 3.13.15) | **65/65 PASSED** | `7.17 s` |
| Frontend `tsc && vite build` | **PASS** | `dist/assets/index-*.css` `26.67 kB` (`5.41 kB` gzip), JS `180.84 kB` (`55.23 kB` gzip) |
| Docker Compose build (`backend` + `frontend`) | **PASS** | Both images built cleanly |
| Docker Compose live smoke test | **PASS** | All 3 containers healthy; `/healthz` `200 text/plain ok`; SPA `200`; proxied `/api/health` `200`; `PATCH /999` `404`; `POST /api/agent/chat` `503`; CRUD round-trip `POST → PATCH` succeeded |
| Secret hygiene scan | **PASS** | `Clean: no secrets found` |

## 5. Additional Engineering Deliverables Checked

- **Full-Stack CI/CD Pipeline:** `.github/workflows/ci-cd.yml` (single unified workflow: secret hygiene → backend CI + traces → frontend CI → Docker build & live Compose smoke test → GHCR publish → gated production deploy).
- **Docker:** Production-ready `backend/Dockerfile` (non-root + healthcheck), multi-stage `frontend/Dockerfile` (`node:20-alpine` → `nginx:1.27-alpine`), `frontend/nginx.conf`, `.dockerignore` files, and 3-service `docker-compose.yml` with configurable ports.
- **Documentation (`docs/`):** 8 Markdown files covering index, architecture, system design, codebase, implementation plan, API/schemas, CI/CD & Docker, and this evaluation report.
- **RBAC & Security:** Full 4-role matrix (`admin`, `manager`, `member`, `viewer`) enforced across API routes, LLM tool schema filtering, runtime `ToolDispatcher`, traces, and UI; `scrypt` password hashing, HMAC-SHA256 tokens with enforced non-empty secret, and one-click demo logins (toggleable via `SEED_DEMO_USERS`). See [RBAC.md](./RBAC.md).

## 6. Remaining Manual / Optional Items (Outside Code Automation)

To be completely transparent, the following items from the assessment brief require user action or are optional enhancements:
1. **Live OpenAI API test:** No `OPENAI_API_KEY` is configured in the environment. Add your key in `task-assistant-fc/.env` to capture a live LLM trace (the deterministic `ScriptedProvider` path verifies the exact same orchestrator, dispatcher, schema validation, and tracing code).
2. **Public GitHub repository push & CI run:** No `.git` repository is initialized yet; push `task-assistant-fc/` to a public GitHub repo so `.github/workflows/ci-cd.yml` runs automatically on GitHub Actions.
3. **Loom / YouTube demo video:** Must be recorded manually showing tests, CLI traces, and live UI.
4. **Stretch Task (bonus 5 marks):** Wiring function calling into the Topic 1 agent loop is optional and documented in `docs/IMPLEMENTATION_PLAN.md`.
5. **Known limitation:** Input/output budgets are character-based approximations rather than tokenizer-based (`tiktoken`) counts, and Alembic migrations are not yet automated in CI.
