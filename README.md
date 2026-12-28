# Task Assistant — Topic 4 Function Calling Assessment

Full-stack Task Assistant demonstrating strict JSON Schema function calling, allowlisted tool dispatch, parallel read execution, structured recoverable errors, layered guardrails (step limits, timeouts, retries, budgets, output quarantine, secret redaction), structured JSON traces, a polished React UI, Docker Compose deployment, and a single full-stack CI/CD pipeline.

> Full architecture, system design, API/schema specs, CI/CD guide, and requirements audit live in [`docs/`](./docs/README.md).

## Quick Start

### 1. Run Full-Stack with Docker Compose (Recommended)
```bash
# Default ports: frontend http://localhost:5173, backend http://localhost:8000, postgres :5432
docker compose up -d --build --wait

# Optional: use alternate host ports if defaults are occupied
POSTGRES_PORT=5444 BACKEND_PORT=8004 FRONTEND_PORT=5175 docker compose up -d --build --wait

# Optional: enable live OpenAI function calling
cp .env.example .env  # add your OPENAI_API_KEY, then re-run docker compose up -d
```

### 2. Backend Tests & Deterministic CLI Runner (No API Key Required)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest -v
python cli_runner.py
```

Or run directly inside the backend container:
```bash
docker compose run --rm --no-deps backend pytest -v
docker compose run --rm --no-deps backend python cli_runner.py
```

### 3. Run Locally Without Docker
```bash
# Backend (defaults to local SQLite if DATABASE_URL is unset)
cd backend && uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend && npm ci && npm run dev
```

### 4. Secret Hygiene Check
```bash
grep -rnE "(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|PRIVATE KEY)" backend/ frontend/src/ traces/ docs/ docker-compose.yml README.md || echo "Clean: no secrets found"
```

## Latest Verified Test Output (`pytest -v`)

Executed inside `task-assistant-backend:local` (Python 3.11.18, pinned `requirements.txt`):

```text
65 passed, 1 warning in 4.05s
```

Run `pytest -v` in `backend/` (or `docker compose run --rm --no-deps backend pytest -v`) to inspect all 65 tests across `test_schemas.py`, `test_dispatch_loop.py`, `test_parallel_calls.py`, `test_error_paths.py`, `test_guardrails.py`, `test_rbac.py`, `test_task_service.py`, and `test_api.py`.

## Latest Deterministic CLI Runner Output (`python cli_runner.py`)

```text
=== Task 1: Strict Schemas ===
- create_task (strict=True, required=['title', 'priority'], additionalProperties=False)
- list_tasks (strict=True, required=['status'], additionalProperties=False)
- update_task (strict=True, required=['task_id', 'status'], additionalProperties=False)

=== Task 2: Dispatch Loop ===
AgentResponse(trace_id='b24f799ad29d', answer='Created high-priority task: Prepare Topic 4 demo.', tool_activity=[{'call_id': 'call_1', 'tool': 'create_task', 'ok': True, 'error_code': None, 'duration_ms': 19.46}], status='ok')

=== Task 3: Parallel Tool Calls ===
AgentResponse(trace_id='2f4073761f65', answer='Listed both open and completed tasks in parallel.', tool_activity=[{'call_id': 'call_open', 'tool': 'list_tasks', 'ok': True, 'error_code': None, 'duration_ms': 6.17}, {'call_id': 'call_done', 'tool': 'list_tasks', 'ok': True, 'error_code': None, 'duration_ms': 6.7}], status='ok')

=== Task 4: Structured Recoverable Error Paths ===
AgentResponse(trace_id='558799696fef', answer='Handled all 4 recoverable errors without crashing.', tool_activity=[{'call_id': 'err_1', 'tool': 'drop_database', 'ok': False, 'error_code': 'unknown_tool', 'duration_ms': 0.01}, {'call_id': 'err_2', 'tool': 'create_task', 'ok': False, 'error_code': 'malformed_json', 'duration_ms': 0.11}, {'call_id': 'err_3', 'tool': 'create_task', 'ok': False, 'error_code': 'invalid_arguments', 'duration_ms': 0.07}, {'call_id': 'err_4', 'tool': 'update_task', 'ok': False, 'error_code': 'not_found', 'duration_ms': 3.86}], status='ok')
```

## CI/CD Pipeline

A single unified GitHub Actions workflow ([`.github/workflows/ci-cd.yml`](./.github/workflows/ci-cd.yml)) executes:
1. **Secret Hygiene Scan** (`.env` tracking check + secret pattern grep)
2. **Backend CI** (Python 3.11 compile check, `pytest -v`, `cli_runner.py`, JSON trace validation, artifact upload)
3. **Frontend CI** (`npm ci`, `tsc --noEmit`, Vite production build, artifact upload)
4. **Docker Build & Full-Stack Smoke Test** (Compose validation, image builds, live Postgres + FastAPI + nginx/React CRUD & error-path checks)
5. **Publish Images to GHCR** (`main` pushes only)
6. **Production Deploy Gate** (`main` pushes, triggers `DEPLOY_WEBHOOK_URL` when configured)

## Reflection (~300 words)

Building a production-grade function-calling loop requires treating the language model as an untrusted caller rather than a trusted internal service. Even when strict JSON Schemas with `additionalProperties: false`, required fields, and explicit enums are supplied to the provider, runtime validation remains essential. In this implementation, every tool call passes through an allowlisted `ToolDispatcher` that parses raw JSON, validates arguments against Pydantic models, and delegates to the same domain service layer used by the REST API. This prevents hallucinated tool names, malformed payloads, or invalid enum values from ever reaching the database or crashing the process.

A key design decision was normalizing all failure modes—unknown tools, malformed JSON, schema violations, missing records, and unexpected exceptions—into a consistent, recoverable JSON envelope (`{"ok": false, "error": {...}}`) tied to the exact `tool_call_id`. Returning structured errors instead of raising exceptions allows the model to self-correct on the next loop iteration without leaking stack traces or sensitive internals to the UI. For multi-call assistant turns, independent read-only calls (`list_tasks`) execute concurrently via a bounded thread pool while preserving original call-ID ordering, whereas write operations serialize to avoid race conditions.

Running real concurrency tests also surfaced a subtle SQLite `:memory:` pitfall where worker threads received isolated empty databases; switching deterministic runners and tests to file-backed temporary databases aligned local testing with PostgreSQL's multi-connection behavior. Guardrails were built directly into the orchestration loop: input/output character budgets, per-call timeouts, capped exponential-backoff retries for transient provider errors, output quarantine for empty or oversized responses, thread-safe secret-redacting trace recording, and a hard hop limit. Decoupling the provider behind a small `LLMProvider` protocol made the entire loop deterministically testable with `pytest` and zero network calls. The main limitation is that character-based budgets approximate rather than tokenize exact model usage, and future improvements include provider token accounting and Alembic migration automation in CI.

## Documentation

- [Documentation Index](./docs/README.md)
- [Architecture](./docs/ARCHITECTURE.md)
- [System Design](./docs/SYSTEM_DESIGN.md)
- [Codebase Guide](./docs/CODEBASE.md)
- [Implementation Plan](./docs/IMPLEMENTATION_PLAN.md)
- [API & Tool Schemas](./docs/API_AND_SCHEMAS.md)
- [CI/CD & Docker Guide](./docs/CICD_AND_DOCKER.md)
- [Requirements Evaluation](./docs/REQUIREMENTS_EVALUATION.md)

## Submission & Loom Demo Checklist
- [x] Run `pytest -v` (65/65 passing, output summary above).
- [x] Run `python cli_runner.py` and save structured JSON traces in `traces/`.
- [x] Styled React UI + full-stack Docker Compose + single CI/CD workflow.
- [x] Secret hygiene check verified clean (no keys in source, docs, or traces).
- [ ] Record Loom/YouTube demo video showing tests, traces, and live UI.
- [ ] Push repository publicly to GitHub (verify `.env` stays ignored).
