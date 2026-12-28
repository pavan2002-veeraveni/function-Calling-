# Codebase Guide

## 1. Repository Layout

```text
task-assistant-fc/
├── .github/
│   └── workflows/
│       └── ci-cd.yml                  # Single full-stack CI/CD pipeline
├── backend/
│   ├── app/
│   │   ├── agent/
│   │   │   ├── dispatcher.py          # Allowlisted tool dispatcher & parallel executor
│   │   │   ├── errors.py              # Uniform tool success/error JSON envelopes
│   │   │   ├── loop.py                # AgentOrchestrator hop loop & guardrails
│   │   │   ├── provider.py            # LLMProvider protocol + OpenAIProvider adapter
│   │   │   └── schemas.py             # Strict JSON Schemas + Pydantic arg models
│   │   ├── api/
│   │   │   └── deps.py                # get_current_user & require_permission FastAPI deps
│   │   ├── core/
│   │   │   ├── config.py              # Env-based Pydantic Settings (incl. RBAC/auth)
│   │   │   ├── logging.py             # Thread-safe, redacted JSON TraceRecorder
│   │   │   ├── rbac.py                # Roles, permissions, tool access matrix
│   │   │   └── security.py            # scrypt password hashing & HMAC-SHA256 tokens
│   │   ├── db/
│   │   │   ├── models.py              # SQLAlchemy User & Task ORM models
│   │   │   └── session.py             # Engine, SessionLocal, init_db, get_db
│   │   ├── services/
│   │   │   ├── tasks.py               # Shared CRUD + delete domain service
│   │   │   └── users.py               # Auth, bootstrap admin, demo seeding & role admin
│   │   └── main.py                    # FastAPI app, CORS, lifespan, auth & RBAC routes
│   ├── tests/
│   │   ├── conftest.py                # Shared db_factory, dispatcher & ScriptedProvider fixtures
│   │   ├── integration/
│   │   │   └── test_api.py            # Auth, full RBAC matrix, CRUD, 422, 404, 503, CORS tests
│   │   └── unit/
│   │       ├── test_schemas.py        # Task 1: strict JSON Schemas & Pydantic constraints
│   │       ├── test_dispatch_loop.py  # Task 2: single/multi-hop loop, hop limit & trace save
│   │       ├── test_parallel_calls.py # Task 3: barrier concurrency, ordering & write safety
│   │       ├── test_error_paths.py    # Task 4: error envelopes, sanitization & self-correction
│   │       ├── test_guardrails.py     # Budgets, quarantine, timeout, retry, redaction, OpenAIProvider
│   │       ├── test_rbac.py           # RBAC matrix, scrypt/HMAC, tool filtering & demo seeding
│   │       └── test_task_service.py   # Domain service lifecycle & validation rules
│   ├── .dockerignore                  # Excludes caches, venv, .env, *.db
│   ├── cli_runner.py                  # Deterministic runner generating traces/
│   ├── Dockerfile                     # Non-root Python 3.11-slim + healthcheck
│   ├── pytest.ini                     # Pytest discovery config
│   └── requirements.txt               # Exact pinned Python dependencies
├── docs/                              # Architecture, design, CI/CD & evaluation docs
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   └── Icons.tsx              # Lightweight inline SVG icon library
│   │   ├── App.tsx                    # Workspace UI, Task Board, AI Chat & Trace viewer
│   │   ├── main.tsx                   # React root mounting + CSS import
│   │   ├── styles.css                 # Full responsive CSS design system
│   │   └── vite-env.d.ts              # Vite client TypeScript definitions
│   ├── .dockerignore                  # Excludes node_modules, dist, .env
│   ├── Dockerfile                     # Multi-stage Node 20 -> nginx 1.27-alpine
│   ├── index.html                     # Inter & JetBrains Mono fonts + app mount
│   ├── nginx.conf                     # SPA fallback, /api proxy, /healthz, headers
│   ├── package.json                   # Exact frontend dependencies & scripts
│   ├── package-lock.json              # Reproducible lockfile for npm ci
│   ├── tsconfig.json                  # Strict TypeScript compiler options
│   └── vite.config.ts                 # Vite configuration (port 5173)
├── traces/
│   ├── trace_01_success_loop.json     # Task 2 trace: single tool call loop
│   ├── trace_02_parallel_calls.json   # Task 3 trace: parallel list_tasks calls
│   └── trace_03_error_recovery.json   # Task 4 trace: 4 recoverable error paths
├── .env.example                       # Environment template (no real secrets)
├── .gitignore                         # Ignores venv, node_modules, .env, *.db
├── docker-compose.yml                 # 3-service stack: db, backend, frontend
└── README.md                          # Setup, commands, pytest output, reflection
```

## 2. Backend Module Highlights

- **`app/agent/schemas.py`**: Defines `CreateTaskArgs`, `ListTasksArgs`, `UpdateTaskArgs` (`extra="forbid"`) and OpenAI-compatible `TOOL_SCHEMAS` with `strict: true`, explicit `required` arrays, `enum` constraints, and `additionalProperties: false`.
- **`app/agent/dispatcher.py`**: `ToolDispatcher` validates tool name, JSON syntax, object type, and Pydantic schema, then executes handlers via scoped DB sessions. Concurrent reads use `ThreadPoolExecutor(max_workers=min(len(calls), 4))`.
- **`app/agent/loop.py`**: `AgentOrchestrator` enforces input budget, hop cap, per-call timeout, exponential-backoff retries, output quarantine, and trace saving.
- **`app/agent/provider.py`**: Defines `LLMProvider` protocol (`complete(messages, tools, timeout)`) and `OpenAIProvider`, mapping `TimeoutError` → `ProviderTimeoutError` and HTTP `429/500/502/503/504` → `TransientProviderError`.
- **`app/core/logging.py`**: `TraceRecorder` masks secret patterns (`sk-*`, `Bearer *`), uses a `threading.Lock`, and resolves default save path to `<project-root>/traces` regardless of working directory.
- **`app/services/tasks.py`**: Shared business rules (`create_task`, `list_tasks`, `update_task`) reused by both FastAPI REST handlers and the LLM tool dispatcher.

## 3. Frontend Module Highlights

- **`src/styles.css`**: Design tokens (`:root` custom properties), sticky frosted top bar, 4-card KPI strip, segmented filter control, task list rows, chat stream bubbles, tool activity inspector card, responsive layouts (`980px`, `680px`), and reduced-motion support.
- **`src/App.tsx`**:
  - Uses `import.meta.env.VITE_API_URL ?? "http://localhost:8000"` so `""` cleanly selects the same-origin nginx `/api` proxy in Docker.
  - Polls `/api/health` and `/api/tasks?status=all` on mount and manual refresh.
  - Renders live KPI counts (`Total`, `Open`, `Completed %`, `High Priority`).
  - Displays per-turn tool activity traces with status badge, total latency (`ms`), click-to-copy `trace_id`, and allowlisted tool legend pills.
  - Handles HTTP `503` (`provider_unconfigured`) with an informational setup warning while keeping task CRUD active.
- **`src/components/Icons.tsx`**: Zero-dependency inline SVG icons for consistent crisp rendering.
