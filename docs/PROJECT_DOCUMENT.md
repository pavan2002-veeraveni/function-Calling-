# Task Assistant — Complete Project Document

**Assessment:** Topic 4 — Build and Integrate Function Calling in Code  
**Repository:** https://github.com/pavan2002-veeraveni/function-Calling-  
**Live Deployment:** https://task-assistant-function-calling.vercel.app (Vercel Services, Beta)  
**Latest Verified Commit:** `ed00ff2` (GitHub Actions run [`52287305991`](https://github.com/pavan2002-veeraveni/function-Calling-/actions/runs/52287305991) — `success`)

> **Audit Scope Note:** Every file path, command, API contract, test result, trace ID, and metric in this document is taken directly from the repository and observed execution logs. Planned, incomplete, externally blocked, or unmeasured items are explicitly labeled as such.

---

## 1. Project Overview

### Purpose
**Task Assistant** is a full-stack web application built to demonstrate **native LLM function calling** with strict JSON Schema definitions, allowlisted tool dispatch, concurrent read-only execution, structured recoverable error handling, layered runtime guardrails, structured JSON tracing, and role-based access control (RBAC).

### Target Users & Roles
The application supports four RBAC roles defined in [`backend/app/core/rbac.py`](../backend/app/core/rbac.py):
- **Admin** — Full task CRUD, AI assistant, execution traces, and user/role management.
- **Manager** — Full task CRUD (including delete), AI assistant, and execution traces.
- **Member** — View, create, and update tasks, and use the AI assistant.
- **Viewer** — Read-only task viewing (no mutations, no AI assistant, no traces, no user management).

### Main Features
1. **Strict Function-Calling Engine:** Exposes `create_task`, `list_tasks`, and `update_task` with OpenAI-compatible strict JSON Schemas and matching Pydantic v2 runtime models.
2. **Safe Dispatch Loop:** Executes model-selected tool calls through an allowlisted registry, appends `role: "tool"` messages keyed by `tool_call_id`, and loops up to `AGENT_MAX_HOPS`.
3. **Parallel Read Execution:** Runs batches of multiple read-only `list_tasks` calls concurrently via `ThreadPoolExecutor` while preserving original `call_id` order and isolating per-call failures.
4. **Recoverable Error Envelopes:** Converts unknown tools, malformed JSON, non-object JSON, schema violations, domain errors, missing records, RBAC denials, and unexpected tool exceptions into structured JSON payloads without tracebacks.
5. **Layered Guardrails & Traceability:** Enforces input/output character budgets, per-call timeouts, exponential-backoff retries, final-output quarantine, secret redaction, and thread-safe JSON trace recording.
6. **Full-Stack RBAC Workspace:** Styled React 18 + Vite UI with authentication, one-click demo logins (toggleable via `SEED_DEMO_USERS`), task KPI summary, AI chat stream, tool activity trace inspector, Traces tab, and Users & Roles admin tab.
7. **Containerization, CI/CD & Cloud Deployment:** 3-service Docker Compose stack (`db`, `backend`, `frontend`), unified 6-job GitHub Actions workflow, and Vercel Services deployment configuration.

### Scope & Key Assumptions
- **In scope:** Single-workspace task management, OpenAI-compatible function calling, deterministic offline testing via `ScriptedProvider`, RBAC enforcement across API + tool layer + UI, Docker, CI/CD, and Vercel deployment.
- **Out of scope / assumed:**
  - Multi-tenant organization isolation and SSO/OAuth are not implemented.
  - Token budgets are approximated via character counts (`AGENT_MAX_INPUT_CHARS`, `AGENT_MAX_OUTPUT_CHARS`) rather than exact tokenizer counts.
  - No real `OPENAI_API_KEY` was configured during automated verification; live OpenAI API responses are therefore unverified in this environment, while the identical orchestration, dispatch, schema validation, and tracing code paths are verified deterministically via `ScriptedProvider`.
  - On Vercel Serverless, without a remote `DATABASE_URL`, SQLite defaults to ephemeral `/tmp/task_assistant.db` (and traces to `/tmp/traces`).

---

## 2. Requirements and Acceptance Criteria

| Requirement | Implementation Location | Evidence / Verification | Status |
| --- | --- | --- | --- |
| **Task 1 — Schemas (15 marks):** 3 functions with strict JSON Schema, `required`, `enum`, `additionalProperties: false` | [`backend/app/agent/schemas.py`](../backend/app/agent/schemas.py) | [`test_schemas.py`](../backend/tests/unit/test_schemas.py) (14/14 passed); `cli_runner.py` Task 1 output | **Implemented & Verified** |
| **Task 2 — Dispatch loop (20 marks):** Execute `tool_calls`, append tool messages with `tool_call_id`, loop until model stops | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py), [`backend/app/agent/provider.py`](../backend/app/agent/provider.py) | [`test_dispatch_loop.py`](../backend/tests/unit/test_dispatch_loop.py) (6/6 passed); [`traces/trace_01_success_loop.json`](../traces/trace_01_success_loop.json) | **Implemented & Verified** |
| **Task 3 — Parallel calls (20 marks):** Handle multiple `tool_calls` in one assistant turn | [`backend/app/agent/dispatcher.py`](../backend/app/agent/dispatcher.py) (`dispatch_batch`) | [`test_parallel_calls.py`](../backend/tests/unit/test_parallel_calls.py) (5/5 passed, includes `threading.Barrier(2)` concurrency proof); [`traces/trace_02_parallel_calls.json`](../traces/trace_02_parallel_calls.json) | **Implemented & Verified** |
| **Task 4 — Error paths (25 marks):** Structured errors for unknown tool, bad args, and tool exceptions | [`backend/app/agent/errors.py`](../backend/app/agent/errors.py), [`backend/app/agent/dispatcher.py`](../backend/app/agent/dispatcher.py) | [`test_error_paths.py`](../backend/tests/unit/test_error_paths.py) (8/8 passed, incl. sanitized exception & self-correction); [`traces/trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) | **Implemented & Verified** |
| **Task 5 — Test suite (20 marks):** Pytest proving error paths return recoverable messages, not tracebacks | [`backend/tests/`](../backend/tests/) (8 files, `conftest.py` + 6 unit + 1 integration) | **65/65 passed** locally (`7.17s`, Python 3.13.15) and in Docker (`4.05s`, Python 3.11.18) | **Implemented & Verified** |
| **Guardrail — Step limit** | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py) (`max_hops`) | `test_task2_hop_limit_stops_runaway_loop` passed (`hop_limit_reached` logged) | **Implemented & Verified** |
| **Guardrail — Timeout** | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py), [`backend/app/agent/provider.py`](../backend/app/agent/provider.py) | `test_guardrail_timeout_returns_timeout_without_retry` passed (`timeout` logged) | **Implemented & Verified** |
| **Guardrail — Retry w/ exponential backoff** | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py) (`_call_with_retry`) | `test_guardrail_retry_recovers_with_exponential_backoff`, `test_guardrail_retry_exhausted_returns_provider_error` passed | **Implemented & Verified** |
| **Guardrail — Token/size budget** | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py) (`max_input_chars`, `max_output_chars`) | `test_guardrail_input_budget_rejects_empty_and_oversized` passed; UI shows live `0/2000` counter | **Partial** (character-based, not tokenizer-based) |
| **Guardrail — Output validation & quarantine** | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py) (`_validate_final_output`) | `test_guardrail_output_quarantines_empty_and_oversized` passed | **Implemented & Verified** |
| **Guardrail — Secret hygiene & redaction** | [`backend/app/core/config.py`](../backend/app/core/config.py), [`backend/app/core/logging.py`](../backend/app/core/logging.py), [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) | Secret scan reported `Clean: no secrets found` (incl. `sk-`, `ghp_`, `AKIA`, private keys); `test_guardrail_secret_redaction_in_trace_recorder` passed | **Implemented & Verified** |
| **Structured Traces (`traces/`, >= 3 JSON files)** | [`backend/app/core/logging.py`](../backend/app/core/logging.py), [`traces/`](../traces/) | 3 validated JSON traces generated by `cli_runner.py` | **Implemented & Verified** |
| **Pinned Dependencies** | [`backend/requirements.txt`](../backend/requirements.txt), [`frontend/package-lock.json`](../frontend/package-lock.json) | Exact `==` pins installed in Docker Python 3.11 and CI; `npm ci` reproducible lockfile | **Implemented & Verified** |
| **README + Reflection (~300 words)** | [`README.md`](../README.md) | Setup commands, test summary, CLI output, and ~300-word reflection | **Implemented & Verified** |
| **Public GitHub Repository** | https://github.com/pavan2002-veeraveni/function-Calling- | Verified public via `gh repo view`; CI/CD run `52287305991` passed | **Verified** |
| **Stretch Task (bonus 5 marks):** Wire into Topic 1 agent loop | Not implemented | Noted in [`docs/IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) | **Not Implemented** |
| **Loom / YouTube Demo Video** | External deliverable | No video URL present in repository | **Pending (Manual)** |

---

## 3. Planning and Design

### Implementation Plan & Completed Phases
1. **Strict Schemas (Task 1):** Defined `TOOL_SCHEMAS` and matching Pydantic argument models (`ConfigDict(extra="forbid")`).
2. **Dispatch Loop & Provider Boundary (Task 2):** Built `LLMProvider` protocol, `OpenAIProvider`, and `AgentOrchestrator`.
3. **Parallel Read Execution (Task 3):** Added bounded `ThreadPoolExecutor` execution for read-only batches with ordered future collection.
4. **Error Normalization (Task 4):** Standardized every error path into `{"ok": false, "error": {code, message, recoverable}}`.
5. **Guardrails & Tests (Task 5):** Added budgets, timeouts, retries, quarantine, redaction, `TraceRecorder`, and split pytest suite into 8 focused modules.
6. **Full-Stack UI & RBAC:** Built styled React/Vite workspace, added 4-role RBAC with `scrypt`/HMAC-SHA256 auth, demo login cards, Traces tab, and Users & Roles admin tab.
7. **Docker, CI/CD & Vercel:** Built non-root backend image, multi-stage nginx frontend image, 3-service Compose stack, single 6-job GitHub Actions workflow, and Vercel Services deployment.
8. **Hardening & Audit:** Fixed SQLite `:memory:` thread isolation, `TestClient` lifespan execution, `VITE_API_URL=""` nullish-coalescing fallback, GHCR trailing-hyphen tag normalization, empty `AUTH_SECRET_KEY` fallback, self-demotion tab redirect, whitespace-only password rejection, and trace mtime sorting.

### Major Design Decisions
- **Untrusted-caller model:** Provider `strict: true` schemas are reinforced with runtime Pydantic validation and domain service rules.
- **Shared service layer:** Both FastAPI REST endpoints and LLM tool handlers call [`backend/app/services/tasks.py`](../backend/app/services/tasks.py) to eliminate behavior drift.
- **Protocol abstraction for LLMs:** `LLMProvider` lets `pytest` and `cli_runner.py` run deterministically with zero network calls via `ScriptedProvider`.
- **Standard-library auth crypto:** Used `hashlib.scrypt` and `hmac` (SHA-256) in [`backend/app/core/security.py`](../backend/app/core/security.py) instead of adding `bcrypt`/`python-jose` dependencies that increase container complexity.
- **Sequential writes, parallel reads:** Only `list_tasks` batches execute concurrently, preventing write contention while demonstrating parallel call handling.
- **Same-origin API routing in production:** Both `nginx.conf` (Docker) and `vercel.json` (Vercel Services) proxy `/api/*` on the same origin with `VITE_API_URL=""`.

### Known Design Constraints
- Character-based budgets approximate token counts instead of exact model tokenization.
- `alembic==1.14.0` is installed, but schema creation relies on `Base.metadata.create_all(bind=engine)` at startup; no migration scripts exist yet.
- Live OpenAI behavior is not executed in CI because no API key secret is attached.

### System Architecture Diagram

```mermaid
flowchart LR
    Browser["User Browser"] -->|HTTPS / HTTP| Edge["Frontend Ingress<br/>(nginx in Docker / Vercel Services)"]
    Edge -->|"Static SPA /"| SPA["React 18 + Vite UI<br/>(frontend/src/App.tsx)"]
    Edge -->|"/api/*"| API["FastAPI Backend<br/>(backend/app/main.py)"]

    API -->|"Bearer Auth & RBAC"| Deps["api/deps.py + core/rbac.py<br/>+ core/security.py"]
    API -->|"Task CRUD"| TaskSvc["services/tasks.py"]
    API -->|"Auth & Role Admin"| UserSvc["services/users.py"]
    API -->|"POST /api/agent/chat"| Orch["AgentOrchestrator<br/>(agent/loop.py)"]

    Orch -->|"LLMProvider"| OpenAI["OpenAIProvider<br/>(OpenAI-compatible API)"]
    Orch -->|"dispatch_batch(actor_role)"| Disp["ToolDispatcher<br/>(agent/dispatcher.py)"]
    Disp -->|"Allowlist + RBAC + Pydantic"| TaskSvc

    TaskSvc -->|"SQLAlchemy 2.0"| DB[("PostgreSQL 16 (Docker)<br/>or SQLite (local / Vercel /tmp)")]
    UserSvc -->|"SQLAlchemy 2.0"| DB
    Orch -->|"Redacted events"| Trace["TraceRecorder<br/>(traces/*.json or /tmp/traces)"]
    Disp -->|"Per-call telemetry"| Trace
```

### Function-Calling Request Workflow Diagram

```mermaid
sequenceDiagram
    participant U as Browser UI
    participant A as FastAPI /api/agent/chat
    participant O as AgentOrchestrator
    participant L as LLMProvider
    participant D as ToolDispatcher
    participant S as TaskService / DB
    participant T as TraceRecorder

    U->>A: POST { message } + Bearer Token
    A->>A: require_permission("agent:chat")
    A->>O: run(message, save_trace=True, actor_role=user.role)
    O->>O: get_tool_schemas_for_role(role)
    O->>O: Validate input budget (1..2000 chars)
    loop hop = 1 .. max_hops (5)
        O->>L: complete(messages, role_filtered_tools, timeout=15s)
        alt Transient error (429 / 5xx)
            O->>T: record("retry", backoff)
            O->>O: sleep(min(0.5 * 2^(attempt-1), 4.0))
        else Timeout
            O->>T: record("timeout")
            O-->>A: AgentResponse(status="timeout")
        end
        O->>T: record("model_call", hop, attempt, actor_role, tool_call_count)
        alt No tool_calls
            O->>O: Validate output (non-empty, <= 4000 chars)
            O->>T: save()
            O-->>A: AgentResponse(status="ok" | "quarantined")
        else tool_calls present
            O->>D: dispatch_batch(tool_calls, trace, actor_role)
            alt len > 1 and all read-only (list_tasks)
                D->>S: ThreadPoolExecutor (max 4 workers)
            else single call or contains write
                D->>S: Sequential execution
            end
            D->>T: record("tool_call", call_id, actor_role, ok, error_code, duration_ms)
            D-->>O: Ordered ToolCallResults
            O->>O: Append assistant tool_calls + role="tool" messages
        end
    end
    O->>T: record("hop_limit_reached")
    O-->>A: AgentResponse(status="hop_limit")
```

---

## 4. Application Architecture

### Key Modules and Files

| Layer | File Path | Responsibility |
| --- | --- | --- |
| FastAPI Entrypoint | [`backend/app/main.py`](../backend/app/main.py) | Routes, CORS, lifespan `init_db()` + optional demo seeding, error formatting |
| Auth & RBAC Deps | [`backend/app/api/deps.py`](../backend/app/api/deps.py) | `get_current_user` (Bearer check + live DB user lookup) and `require_permission` |
| RBAC Policy | [`backend/app/core/rbac.py`](../backend/app/core/rbac.py) | `Role`, `Permission`, `ROLE_PERMISSIONS`, `TOOL_REQUIRED_PERMISSION`, metadata |
| Crypto / Tokens | [`backend/app/core/security.py`](../backend/app/core/security.py) | `scrypt` password hashing, constant-time compare, HMAC-SHA256 tokens |
| Configuration | [`backend/app/core/config.py`](../backend/app/core/config.py) | `pydantic-settings` env loader, Vercel `/tmp` DB fallback, non-empty secret validator |
| Tracing / Redaction | [`backend/app/core/logging.py`](../backend/app/core/logging.py) | Thread-safe `TraceRecorder`, `SECRET_PATTERN` redaction, `/tmp/traces` on Vercel |
| ORM Models | [`backend/app/db/models.py`](../backend/app/db/models.py) | SQLAlchemy `User` and `Task` models |
| DB Session | [`backend/app/db/session.py`](../backend/app/db/session.py) | Engine setup (`check_same_thread=False` for SQLite), `SessionLocal`, `init_db`, `get_db` |
| Task Service | [`backend/app/services/tasks.py`](../backend/app/services/tasks.py) | `create_task`, `list_tasks`, `update_task`, `delete_task`, domain exceptions |
| User Service | [`backend/app/services/users.py`](../backend/app/services/users.py) | Registration (1st=`admin`, later=`member`), login, role updates, last-admin guard, demo seeding |
| Tool Schemas | [`backend/app/agent/schemas.py`](../backend/app/agent/schemas.py) | `TOOL_SCHEMAS`, Pydantic arg models, `get_tool_schemas_for_role` |
| Tool Dispatcher | [`backend/app/agent/dispatcher.py`](../backend/app/agent/dispatcher.py) | Allowlist, RBAC gate, JSON/Pydantic validation, parallel read pool, error normalization |
| Agent Loop | [`backend/app/agent/loop.py`](../backend/app/agent/loop.py) | `AgentOrchestrator`, budgets, hop cap, retry/backoff, timeout handling, output quarantine |
| LLM Adapter | [`backend/app/agent/provider.py`](../backend/app/agent/provider.py) | `LLMProvider` protocol, `ModelTurn`, `OpenAIProvider` error mapping |
| Tool Envelopes | [`backend/app/agent/errors.py`](../backend/app/agent/errors.py) | `make_tool_success` and `make_tool_error` |
| CLI Runner | [`backend/cli_runner.py`](../backend/cli_runner.py) | Single-command deterministic demo for Tasks 1–4 generating `traces/*.json` |
| Frontend App | [`frontend/src/App.tsx`](../frontend/src/App.tsx) | Auth view, Quick Demo Logins, KPI strip, Task Board, AI Chat, Trace Inspector, Traces & Users tabs |
| Frontend Styles | [`frontend/src/styles.css`](../frontend/src/styles.css) | CSS design tokens, light theme, responsive layout, RBAC components |
| Frontend Icons | [`frontend/src/components/Icons.tsx`](../frontend/src/components/Icons.tsx) | Zero-dependency inline SVG icons |
| Docker & Proxy | [`docker-compose.yml`](../docker-compose.yml), [`backend/Dockerfile`](../backend/Dockerfile), [`frontend/Dockerfile`](../frontend/Dockerfile), [`frontend/nginx.conf`](../frontend/nginx.conf) | Containerized 3-service deployment with healthchecks and `/api/` reverse proxy |
| CI/CD | [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) | Unified 6-job pipeline |
| Vercel Config | [`vercel.json`](../vercel.json), [`.vercelignore`](../.vercelignore) | Vercel Services multi-service config (`frontend` + `backend`) |

### End-to-End Request & Data Flow
1. User authenticates via `/api/auth/login` or `/api/auth/register` (or one-click Demo Login on the UI) and receives a signed Bearer token stored in `localStorage` under `task_assistant_token`.
2. Direct task actions call `/api/tasks` with `Authorization: Bearer <token>`; FastAPI verifies token signature/expiry, loads the active DB `User`, checks `require_permission(...)`, and executes [`backend/app/services/tasks.py`](../backend/app/services/tasks.py).
3. AI chat requests call `POST /api/agent/chat`; FastAPI creates an `OpenAIProvider` and `AgentOrchestrator`, filters schemas to `user.role`, executes tool calls through `ToolDispatcher` using scoped SQLAlchemy sessions, records trace events, saves the trace JSON, and returns `{trace_id, actor_role, status, answer, tool_activity}`.
4. The UI appends the assistant reply and tool activity inspector card, then refreshes tasks (and traces if permitted).

---

## 5. Data Model and API

### Database Entities ([`backend/app/db/models.py`](../backend/app/db/models.py))

No explicit foreign-key relationship exists between `users` and `tasks` (tasks are workspace-scoped, not per-user owned).  
**Migrations:** `alembic==1.14.0` is pinned in [`backend/requirements.txt`](../backend/requirements.txt), but no Alembic configuration or revision scripts exist in the repository. Tables are initialized via `Base.metadata.create_all(bind=engine)` inside `lifespan()`.

#### `users`
| Field | Type | Constraints / Default |
| --- | --- | --- |
| `id` | `Integer` | PK, autoincrement |
| `email` | `String(255)` | `UNIQUE`, indexed, `NOT NULL` (lowercased/trimmed in service) |
| `full_name` | `String(120)` | `NOT NULL` |
| `password_hash` | `String(255)` | `NOT NULL` (`scrypt$<salt>$<digest>`) |
| `role` | `String(16)` | `NOT NULL`, default `"member"` (`admin`/`manager`/`member`/`viewer`) |
| `is_active` | `Boolean` | `NOT NULL`, default `True` |
| `created_at` | `DateTime(timezone=True)` | UTC timestamp default |

#### `tasks`
| Field | Type | Constraints / Default |
| --- | --- | --- |
| `id` | `Integer` | PK, autoincrement |
| `title` | `String(200)` | `NOT NULL` (validated `1..200` chars trimmed) |
| `priority` | `String(16)` | `NOT NULL`, default `"normal"` (`low`/`normal`/`high`) |
| `status` | `String(16)` | `NOT NULL`, default `"open"` (`open`/`completed`) |
| `created_at` | `DateTime(timezone=True)` | UTC timestamp default |

### Implemented API Endpoints ([`backend/app/main.py`](../backend/app/main.py))

| Method | Route | Permission | Request Shape | Success Response | Error Responses |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/health` | Public | — | `200 {status, database}` | — |
| `GET` | `/api/auth/roles` | Public | — | `200 {roles: [...]}` | — |
| `GET` | `/api/auth/demo-accounts` | Public (gated by `SEED_DEMO_USERS`) | — | `200 {enabled, accounts}` | — |
| `POST` | `/api/auth/register` | Public | `{email, full_name, password}` | `201 {access_token, token_type, user}` | `400 invalid_input`, `409 email_exists`, `422` |
| `POST` | `/api/auth/login` | Public | `{email, password}` | `200 {access_token, token_type, user}` | `401 invalid_credentials`, `422` |
| `GET` | `/api/auth/me` | Authenticated | Bearer token | `200 {user}` (incl. `permissions`, `allowed_tools`) | `401 unauthorized/invalid_token` |
| `GET` | `/api/tasks` | `tasks:read` | Query `status=all\|open\|completed` | `200 {tasks: [...]}` | `401`, `403`, `422` |
| `POST` | `/api/tasks` | `tasks:create` | `{title, priority?}` | `201 {id, title, priority, status}` | `401`, `403`, `422` |
| `PATCH` | `/api/tasks/{task_id}` | `tasks:update` | `{status}` | `200 {id, title, priority, status}` | `401`, `403`, `404 not_found`, `422` |
| `DELETE` | `/api/tasks/{task_id}` | `tasks:delete` | — | `200 {deleted: {...}}` | `401`, `403`, `404 not_found` |
| `POST` | `/api/agent/chat` | `agent:chat` | `{message}` (`1..2500` API field; `<=2000` agent budget) | `200 {trace_id, actor_role, status, answer, tool_activity}` | `401`, `403`, `422`, `503 provider_unconfigured` |
| `GET` | `/api/traces` | `traces:read` | — | `200 {traces: [...]}` (newest first, up to 50) | `401`, `403` |
| `GET` | `/api/users` | `users:manage` | — | `200 {users: [...]}` | `401`, `403` |
| `PATCH` | `/api/users/{user_id}/role` | `users:manage` | `{role?, is_active?}` | `200 {user}` | `401`, `403`, `404 not_found`, `409 last_admin_protection`, `422` |

---

## 6. Function Calling Implementation

### Registered Tools ([`backend/app/agent/schemas.py`](../backend/app/agent/schemas.py))

All 3 tools specify `type: "function"`, `strict: true`, `parameters.type: "object"`, and `additionalProperties: false`, mirrored by Pydantic v2 models with `ConfigDict(extra="forbid")`.

| Tool | Required Fields | Constraints / Enums | Permission | Execution Mode | Service Handler |
| --- | --- | --- | --- | --- | --- |
| `create_task` | `title`, `priority` | `title`: string `1..200`; `priority`: `["low", "normal", "high"]` | `tasks:create` | Serial | `task_service.create_task` |
| `list_tasks` | `status` | `status`: `["open", "completed", "all"]` | `tasks:read` | Parallel (when batch > 1 & all read-only) | `task_service.list_tasks` |
| `update_task` | `task_id`, `status` | `task_id`: integer `>= 1`; `status`: `["open", "completed"]` | `tasks:update` | Serial | `task_service.update_task` |

### Standardized Result Envelopes ([`backend/app/agent/errors.py`](../backend/app/agent/errors.py))
- **Success:** `{"ok": true, "data": <serialized task or list>}`
- **Error:** `{"ok": false, "error": {"code": "...", "message": "...", "recoverable": true|false}}`

### Conversation Message Appending ([`backend/app/agent/loop.py`](../backend/app/agent/loop.py))
On each hop containing tool calls, `AgentOrchestrator`:
1. Appends the assistant message with `role: "assistant"`, `content`, and `tool_calls` array (`id`, `type: "function"`, `function: {name, arguments}`).
2. Executes `dispatcher.dispatch_batch(turn.tool_calls, trace, actor_role=role)`.
3. For each returned `ToolCallResult` (in original submission order), appends `{"role": "tool", "tool_call_id": res.call_id, "content": json.dumps(res.payload)}`.
4. Loops to the next hop so the model sees every outcome and can synthesize a final answer or self-correct.

### Parallel Calls, Error Handling & Safety
- **Parallel calls:** If `len(calls) > 1` and all calls are in `READ_ONLY_TOOLS` (`{"list_tasks"}`), `dispatch_batch` submits them to `ThreadPoolExecutor(max_workers=min(len(calls), 4))` and returns `[f.result() for f in futures]`, preserving `call_id` ordering. Mixed read+write or multi-write batches execute sequentially. Each call opens its own SQLAlchemy session.
- **Error codes returned without raising:**
  - `unknown_tool` (`recoverable: true`) — tool not in `ToolDispatcher._registry`.
  - `forbidden` (`recoverable: false`) — caller role lacks `TOOL_REQUIRED_PERMISSION[call.name]`.
  - `malformed_json` (`recoverable: true`) — invalid JSON or non-object JSON (`[]`, string, number, `null`).
  - `invalid_arguments` (`recoverable: true`) — Pydantic `ValidationError` or `DomainValidationError` (e.g., whitespace title).
  - `not_found` (`recoverable: true`) — `update_task` target ID missing.
  - `tool_execution_error` (`recoverable: true`) — catch-all for unexpected exceptions; returns generic sanitized message.
- **Preventing unsafe dispatch & traceback leakage:** No `eval`, `exec`, or dynamic imports; strict allowlist dictionary; RBAC checked twice (schema filtering + dispatcher runtime check); broad `except Exception` inside `dispatch_one` returns generic text instead of raw exception messages or stack traces.

---

## 7. Reliability, Security, and Observability

| Control | Actual Configuration / Implementation | Status |
| --- | --- | --- |
| **Step / hop limit** | `AGENT_MAX_HOPS=5`; loop caps at `max_hops`, logs `hop_limit_reached`, returns `status="hop_limit"` | Implemented & Tested |
| **Per-call timeout** | `AGENT_TIMEOUT_SECONDS=15.0`; passed to OpenAI client `timeout=timeout`; logs `timeout`, returns `status="timeout"` (no retry) | Implemented & Tested |
| **Retry w/ exponential backoff** | `AGENT_MAX_RETRIES=3`; retries HTTP `429, 500, 502, 503, 504` with `min(0.5 * 2^(attempt-1), 4.0)` seconds; logs `retry` | Implemented & Tested |
| **Input / output budget** | `AGENT_MAX_INPUT_CHARS=2000`, `AGENT_MAX_OUTPUT_CHARS=4000`; rejects empty/oversized input (`budget_rejected`) | Partial (character proxy, not token count) |
| **Final-output validation** | Rejects `None`, empty, whitespace-only, or oversized text (`output_quarantined`, `status="quarantined"`) | Implemented & Tested |
| **Secret handling** | All keys loaded via env vars (`pydantic-settings`). Empty `AUTH_SECRET_KEY` falls back to 32-byte `secrets.token_urlsafe(32)` | Implemented & Tested |
| **Secret redaction** | `TraceRecorder` masks `sk-[A-Za-z0-9_-]{10,}` and `Bearer [A-Za-z0-9._-]+` with `[REDACTED]` | Implemented & Tested |
| **Password & token security** | `hashlib.scrypt` w/ 16-byte salt; HMAC-SHA256 tokens checking `alg == "HS256"`, signature (`compare_digest`), and `exp` | Implemented & Tested |
| **RBAC enforcement** | 4-role matrix checked at API (`require_permission`), schema filtering, and `ToolDispatcher` | Implemented & Tested |
| **Rate limiting / brute-force protection** | Not implemented on `/api/auth/login` or `/api/agent/chat` | Missing |
| **Persistent secrets/DB on Vercel** | `AUTH_SECRET_KEY` set as Vercel Secret; SQLite defaults to ephemeral `/tmp` without managed Postgres | Partial |

### Structured Trace Format & Examples
Each event recorded by [`backend/app/core/logging.py`](../backend/app/core/logging.py) includes: `timestamp` (UTC ISO-8601), `trace_id`, `event`, plus event-specific fields (`hop`, `attempt`, `actor_role`, `tool_call_count`, `call_id`, `tool_name`, `ok`, `error_code`, `duration_ms`, `backoff_seconds`, `reason`, `max_hops`, `input_chars`, `output_chars`).

Saved sanitized examples:
- [`traces/trace_01_success_loop.json`](../traces/trace_01_success_loop.json) (`trace_id`: `1023ab2ddb19`)
- [`traces/trace_02_parallel_calls.json`](../traces/trace_02_parallel_calls.json) (`trace_id`: `0c1607891ba1`)
- [`traces/trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) (`trace_id`: `55109cae7a06`)

---

## 8. Frontend Experience

Implemented in [`frontend/src/App.tsx`](../frontend/src/App.tsx), [`frontend/src/styles.css`](../frontend/src/styles.css), and [`frontend/src/components/Icons.tsx`](../frontend/src/components/Icons.tsx).

### Screens & User Flows
1. **Session Boot Screen:** Displays animated loading pill while validating any stored `localStorage` token via `GET /api/auth/me`.
2. **Sign In / Create Account Screen:**
   - Tabbed Login & Register form (first account becomes `admin`, others `member`).
   - **Quick Demo Login grid** (loaded from `GET /api/auth/demo-accounts`): 4 clickable role cards showing name, role badge, email, and password for one-click sign-in.
   - **RBAC Matrix reference table** loaded from `GET /api/auth/roles`.
3. **Top Navigation Bar:** Brand mark, role-conditional tabs (`Workspace`, `Traces` for `manager`/`admin`, `Users & Roles` for `admin`), live `API & DB` status pill, user chip with initials + role badge, refresh button, and sign-out button.
4. **Workspace Tab:**
   - 4-card KPI strip (`Total Tasks`, `Open`, `Completed` w/ progress bar, open `High Priority`).
   - **Task Board (left):** `All`/`Open`/`Completed` segmented filter, create task form (replaced by read-only banner for `viewer`), circular complete/reopen toggle, `#id`, priority/status badges, `Delete` button (`manager`/`admin` only), inline error banners, and differentiated empty states.
   - **AI Task Assistant (right):** Welcome card with 3 example prompt chips, multi-turn chat bubbles, animated thinking indicator, `Tool Activity` inspector card per reply (status badge, total latency `ms`, click-to-copy `trace_id`, per-call outcome), friendly `503` setup warning when `OPENAI_API_KEY` is unset, tool legend pills filtered by role, and live `0/2000` character counter.
5. **Traces Tab (`manager`/`admin`):** Grid of saved JSON traces showing filename, tool-call/error counts, event badges, and per-call latencies.
6. **Users & Roles Tab (`admin`):** Live table to reassign roles (`admin`/`manager`/`member`/`viewer`) and activate/deactivate users; includes automatic redirect to `Workspace` if a user demotes themselves out of tab access.

**Screenshots:** No screenshot image files exist in the repository; none are embedded or fabricated.

---

## 9. Setup and Execution

### Prerequisites
- Python 3.10+ (Docker uses `3.11-slim`; host verified on `3.13.15`)
- Node.js 20+ (Docker uses `node:20-alpine`; host verified on `24.13.0`)
- Docker & Docker Compose v2 (optional, for containerized full-stack execution)

### Environment Variables ([`.env.example`](../.env.example))
| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./task_assistant.db` (`/tmp/...` on Vercel) | SQLAlchemy DB connection string |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed browser origins |
| `OPENAI_API_KEY` | `""` | API key for live OpenAI-compatible provider (secret) |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model ID passed to provider |
| `OPENAI_BASE_URL` | `""` | Optional OpenAI-compatible base URL |
| `AUTH_SECRET_KEY` | Auto-generated 32-byte random if blank | HMAC-SHA256 token signing key (secret) |
| `AUTH_TOKEN_TTL_MINUTES` | `480` | Access token lifetime |
| `SEED_DEMO_USERS` | `true` | Seeds 4 demo accounts & enables `/api/auth/demo-accounts` |
| `AGENT_MAX_HOPS` | `5` | Max loop iterations per chat request |
| `AGENT_TIMEOUT_SECONDS` | `15.0` | Provider request timeout |
| `AGENT_MAX_RETRIES` | `3` | Max attempts for transient provider errors |
| `AGENT_MAX_INPUT_CHARS` | `2000` | Input character budget |
| `AGENT_MAX_OUTPUT_CHARS` | `4000` | Final output quarantine limit |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_PORT` | `postgres` / `postgres` / `task_assistant` / `5432` | Docker Compose Postgres config |
| `BACKEND_PORT` / `FRONTEND_PORT` | `8000` / `5173` | Docker Compose host port overrides |
| `VITE_API_URL` | `http://localhost:8000` (`""` in Docker/Vercel) | Frontend API base URL |

### Exact Supported Commands

**Docker Compose (recommended full-stack, no API key required for CRUD/RBAC):**
```bash
docker compose up -d --build --wait
# Optional alternate host ports:
POSTGRES_PORT=5444 BACKEND_PORT=8004 FRONTEND_PORT=5175 docker compose up -d --build --wait
```

**Local Backend (SQLite fallback, mocked deterministic runner & tests):**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest -v
python cli_runner.py
uvicorn app.main:app --reload --port 8000
```

**Local Frontend:**
```bash
cd frontend
npm ci
npm run dev
```

**Live OpenAI Provider Mode:**
Copy `.env.example` to `.env`, set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL` / `OPENAI_BASE_URL`), and restart the backend or Compose stack. Without `OPENAI_API_KEY`, `/api/agent/chat` returns HTTP `503` (`provider_unconfigured`).

**Database Migrations:** Not applicable — no Alembic migration scripts exist. Tables are created automatically at startup by `init_db()` (`Base.metadata.create_all`).

**Demo Login Credentials (when `SEED_DEMO_USERS=true`):**
- `admin@taskassistant.demo` / `AdminDemo!123`
- `manager@taskassistant.demo` / `ManagerDemo!123`
- `member@taskassistant.demo` / `MemberDemo!123`
- `viewer@taskassistant.demo` / `ViewerDemo!123`

---

## 10. Testing and Verification

### Test Suite Layout (`backend/tests/`)

| File | Tests | Verifies |
| --- | :---: | --- |
| [`conftest.py`](../backend/tests/conftest.py) | — | Shared `ScriptedProvider`, isolated file-backed temp SQLite `db_factory`, `dispatcher` fixture |
| [`unit/test_schemas.py`](../backend/tests/unit/test_schemas.py) | 14 | 3 strict schemas, `required`, `enum`, constraints, valid models, 11 invalid payload rejections |
| [`unit/test_dispatch_loop.py`](../backend/tests/unit/test_dispatch_loop.py) | 6 | Single-hop persistence & `tool_call_id` matching, multi-hop create→list, direct answer, provider failure safety, hop limit, JSON trace save |
| [`unit/test_parallel_calls.py`](../backend/tests/unit/test_parallel_calls.py) | 5 | `threading.Barrier(2)` concurrent reads, staggered ordering, partial failure isolation, sequential mixed read+write, multi-write persistence |
| [`unit/test_error_paths.py`](../backend/tests/unit/test_error_paths.py) | 8 | `unknown_tool`, `malformed_json`, `invalid_arguments`, `not_found`, non-object JSON args, whitespace title error, sanitized `tool_execution_error`, self-correction loop |
| [`unit/test_guardrails.py`](../backend/tests/unit/test_guardrails.py) | 12 | Empty/oversized input budgets, empty/oversized/`None` output quarantine, timeout without retry, retry recovery & exhaustion w/ backoff `[0.5, 1.0]`, secret redaction, mocked `OpenAIProvider` |
| [`unit/test_rbac.py`](../backend/tests/unit/test_rbac.py) | 10 | `scrypt` hashing, token sign/tamper/expiry/blank-key rejection, permission matrix, tool schema filtering, `ToolDispatcher` `forbidden` block, bootstrap admin & last-admin guard, idempotent demo seed, whitespace password rejection |
| [`unit/test_task_service.py`](../backend/tests/unit/test_task_service.py) | 2 | Service CRUD lifecycle and domain validation / `TaskNotFoundError` |
| [`integration/test_api.py`](../backend/tests/integration/test_api.py) | 8 | Public endpoints, `401` guards, bootstrap/login/me/`409`, full 4-role `403` matrix, `422`/`404` checks, `503` + mocked `/api/agent/chat`, CORS, demo-accounts flag |

### Automated Commands Executed & Observed Results
| Command | Environment | Observed Result |
| --- | --- | --- |
| `python -m compileall -q app tests cli_runner.py` | Host Python 3.13.15 | Exit `0` (`compileall OK`) |
| `python -m pytest -v` | Host Python 3.13.15 | **`65 passed, 1 warning in 7.17s`** |
| `docker compose run --rm --no-deps backend pytest -v` | Docker Python 3.11.18 (pinned deps) | **`65 passed, 1 warning in 4.05s`** |
| `python cli_runner.py` | Host Python 3.13.15 | Exit `0`; generated 3 valid JSON traces |
| `tsc && vite build` (inside Docker build) | `node:20-alpine` | Exit `0`; built in `979ms` |
| Secret scan (`sk-`, `ghp_`, `AKIA`, private keys) | PowerShell + GitHub Actions | `Clean: no secrets found` |
| GitHub Actions run [`52287305991`](https://github.com/pavan2002-veeraveni/function-Calling-/actions/runs/52287305991) | Ubuntu (`ed00ff2`) | `conclusion: success` (all 6 jobs) |

*(Note: Frontend has TypeScript compilation + Vite production build verification, and no Jest/Vitest/Playwright UI test suite.)*

### Live / Manual HTTP Smoke Checks Executed
- **Local Docker Compose (`http://127.0.0.1:5175/`):**
  - `Admin POST` (`201`), `Member DELETE` (`403`), `Viewer POST` (`403`), `Manager GET /api/traces` (`200`, 3 traces), `Manager GET /api/users` (`403`), `Admin GET /api/users` (`200`, 4 demo users), `Admin DELETE` cleanup (`200`).
  - Container `len(settings.auth_secret_key) >= 32` → `True`.
- **Live Vercel Production (`https://task-assistant-function-calling.vercel.app`):**
  - `GET /` → `200`, `GET /api/health` → `{"status":"ok","database":"connected"}`, `GET /api/auth/demo-accounts` → `enabled=True count=4`, unauth `GET /api/tasks` → `401`, `admin` `POST → PATCH → DELETE` → succeeded, `viewer` `POST /api/tasks` → `403`.
- **Not verified:** Visual browser screenshot inspection (Chrome remote debugging was unavailable) and live OpenAI API calls (no `OPENAI_API_KEY` provided).

---

## 11. Results and Evidence

### Observed Trace & Latency Summary ([`traces/`](../traces/))

All values below come directly from the latest `python cli_runner.py` execution using `ScriptedProvider` (so `model_call` durations reflect local stub overhead, not real LLM network latency):

| Trace File | `trace_id` | Call ID | Tool Name | `ok` | `error_code` | Measured `duration_ms` |
| --- | --- | --- | --- | :---: | --- | ---: |
| [`trace_01_success_loop.json`](../traces/trace_01_success_loop.json) | `1023ab2ddb19` | `call_1` | `create_task` | `true` | `null` | `14.62` |
| [`trace_02_parallel_calls.json`](../traces/trace_02_parallel_calls.json) | `0c1607891ba1` | `call_open` | `list_tasks` | `true` | `null` | `2.42` |
| [`trace_02_parallel_calls.json`](../traces/trace_02_parallel_calls.json) | `0c1607891ba1` | `call_done` | `list_tasks` | `true` | `null` | `3.81` |
| [`trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) | `55109cae7a06` | `err_1` | `drop_database` | `false` | `unknown_tool` | `0.00` |
| [`trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) | `55109cae7a06` | `err_2` | `create_task` | `false` | `malformed_json` | `0.04` |
| [`trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) | `55109cae7a06` | `err_3` | `create_task` | `false` | `invalid_arguments` | `0.03` |
| [`trace_03_error_recovery.json`](../traces/trace_03_error_recovery.json) | `55109cae7a06` | `err_4` | `update_task` | `false` | `not_found` | `2.71` |

### Build & Pipeline Measurements
- **Frontend production bundle (Docker build):** `dist/index.html` `0.74 kB`, `dist/assets/index-*.css` `26.67 kB` (`5.41 kB` gzip), `dist/assets/index-*.js` `180.84 kB` (`55.23 kB` gzip), built in `979ms`.
- **Automated tests:** `65/65` passed (`4.05s` Docker Python 3.11.18, `7.17s` host Python 3.13.15).
- **CI/CD run [`52286739446`](https://github.com/pavan2002-veeraveni/function-Calling-/actions/runs/52286739446):** Secret Hygiene `6s`, Backend CI `20s`, Frontend CI `14s`, Docker Smoke `1m22s`, GHCR Publish `46s`, Deploy Gate `3s`.
- **Not collected:** Real OpenAI token usage, USD cost per request, and live LLM end-to-end latency.

### Artifacts & Deployment Links
- GitHub Repository: https://github.com/pavan2002-veeraveni/function-Calling-
- Latest passing CI/CD run: https://github.com/pavan2002-veeraveni/function-Calling-/actions/runs/52287305991
- Live Vercel URL: https://task-assistant-function-calling.vercel.app
- Previous docs: [`docs/ARCHITECTURE.md`](./ARCHITECTURE.md), [`docs/SYSTEM_DESIGN.md`](./SYSTEM_DESIGN.md), [`docs/API_AND_SCHEMAS.md`](./API_AND_SCHEMAS.md), [`docs/RBAC.md`](./RBAC.md), [`docs/CICD_AND_DOCKER.md`](./CICD_AND_DOCKER.md), [`docs/REQUIREMENTS_EVALUATION.md`](./REQUIREMENTS_EVALUATION.md)

---

## 12. Limitations and Improvements

### Current Limitations & Risks
1. **Live LLM calls unverified:** No `OPENAI_API_KEY` is configured in CI or Vercel; real provider latency, token counts, and model recovery behavior against `gpt-4o-mini` remain untested in this environment.
2. **Ephemeral serverless storage on Vercel:** Without a remote Postgres `DATABASE_URL`, Vercel uses `/tmp/task_assistant.db` and `/tmp/traces`, which reset on cold starts.
3. **No Alembic migrations:** Schema evolution relies on `Base.metadata.create_all`; modifying columns on an existing database requires manual migration or recreation.
4. **Character-based budgets:** Budgets approximate rather than tokenize exact prompt/completion usage.
5. **No API rate limiting:** Login and `/api/agent/chat` endpoints lack per-IP/user rate limits.
6. **No automated frontend UI tests:** Only `tsc` and Vite build run automatically; no Vitest/Playwright tests exist.
7. **GitHub Actions deprecation notices:** `actions/checkout@v4`, `setup-python@v5`, `setup-node@v4`, and `upload-artifact@v4` target Node 20 and trigger runner notices (non-blocking).
8. **Stretch Task omitted:** Function calling is not yet wired into a Topic 1 goal-planning agent loop.

### Prioritized Next Steps
1. **Connect persistent Postgres (Neon)** on Vercel (`DATABASE_URL`) and disable `SEED_DEMO_USERS` for real production use.
2. **Add an opt-in live OpenAI eval suite** recording actual token usage, cost, latency, and recovery rate across representative prompts.
3. **Add Alembic migrations** (`alembic/versions/`) and execute `alembic upgrade head` in startup/CI.
4. **Implement exact token accounting** (`tiktoken` / OpenAI response `usage`) inside `AgentOrchestrator` and `TraceRecorder`.
5. **Add rate limiting** on `/api/auth/login` and `/api/agent/chat`.
6. **Add Playwright E2E + Vitest component tests** covering login, demo cards, role gating, and tool trace rendering.
7. **Upgrade GitHub Actions** to Node 24-native major versions when ready.
8. **Complete the Topic 4 Stretch Task** by integrating `AgentOrchestrator` into a multi-step Topic 1 agent loop.

---

## 13. Reflection

Building Task Assistant around native function calling reinforced one core principle: treat the language model as an untrusted caller. Supplying strict JSON Schemas with `strict: true`, `required` fields, `enum` constraints, and `additionalProperties: false` reduces bad calls, yet runtime enforcement remains mandatory. Every model-requested call passes through an allowlisted `ToolDispatcher` that checks caller RBAC permissions, parses JSON, rejects non-object payloads, validates arguments against Pydantic models, and invokes the exact same domain service functions used by the REST API.

Normalizing every failure mode—`unknown_tool`, `forbidden`, `malformed_json`, `invalid_arguments`, `not_found`, and unexpected `tool_execution_error`—into uniform envelopes tied to the originating `tool_call_id` prevents crashes and avoids leaking stack traces or secrets. Independent read-only calls (`list_tasks`) execute concurrently via a bounded thread pool while preserving original call-ID order, and write calls serialize to avoid races. Decoupling the model behind an `LLMProvider` protocol kept all 65 automated tests fast, deterministic, and network-free.

Real verification caught multiple subtle defects: an SQLite `:memory:` per-thread isolation bug during parallel reads (fixed using file-backed temporary databases), an empty `AUTH_SECRET_KEY` override when Compose passed `""` (fixed with a Pydantic validator generating a 32-byte fallback), a `VITE_API_URL=""` truthiness fallback in the frontend (fixed with `??`), and a GHCR trailing-hyphen image tag error in CI. Extending the app with 4-role RBAC, Docker Compose, GitHub Actions, and Vercel Services demonstrated how cleanly tool-level authorization integrates into the same dispatch boundary. The main limitations remain character-based budgets instead of exact token accounting, missing Alembic migrations, ephemeral `/tmp` storage on Vercel without managed Postgres, and the lack of live OpenAI traces in CI. Addressing those four items next would bring the application from assessment-grade to full production readiness.

---

## 14. Submission Checklist

| Deliverable | Status | Notes |
| --- | :---: | --- |
| Project folder with all source files | ✅ Verified | `task-assistant-fc/` (`backend/`, `frontend/`, `docs/`, `traces/`) |
| Pinned dependencies (`requirements.txt`, `package-lock.json`) | ✅ Verified | Exact `==` pins in [`backend/requirements.txt`](../backend/requirements.txt) + [`frontend/package-lock.json`](../frontend/package-lock.json) |
| `traces/` with >= 3 structured JSON traces | ✅ Verified | 3 sanitized traces (`1023ab2ddb19`, `0c1607891ba1`, `55109cae7a06`) |
| `tests/` with passing automated tests | ✅ Verified | **65/65 passed** in Docker Python 3.11.18 (`4.05s`) & local Python 3.13.15 (`7.17s`) |
| `README.md` with setup, commands, evidence & ~300-word reflection | ✅ Verified | [`README.md`](../README.md) |
| Complete project documentation | ✅ Verified | [`docs/`](./README.md) incl. this document |
| Secret hygiene clean (no keys/tokens in repo) | ✅ Verified | Host scan + CI job passed (`sk-`, `ghp_`, `AKIA`, private keys) |
| Public GitHub repository + passing CI/CD | ✅ Verified | https://github.com/pavan2002-veeraveni/function-Calling- (run [`52287305991`](https://github.com/pavan2002-veeraveni/function-Calling-/actions/runs/52287305991) `success`) |
| Live Vercel deployment | ✅ Verified | https://task-assistant-function-calling.vercel.app (demo/ephemeral `/tmp` DB) |
| Live OpenAI API trace | ⏳ Pending | Requires `OPENAI_API_KEY` |
| Stretch Task (Topic 1 integration, bonus) | ⏳ Pending | Not implemented |
| Loom / YouTube demo video | ⏳ Pending | External manual deliverable |

---

## Assessor Summary

- **What works:** Strict 3-tool function-calling schemas, multi-hop dispatch loop, truly concurrent parallel read-only calls with preserved `call_id` ordering, sanitized recoverable error envelopes (including tool exceptions and model self-correction), full guardrails, 4-role RBAC across API/tools/UI, one-click demo logins, Docker Compose, GitHub Actions CI/CD (6/6 passing), and live Vercel Services deployment.
- **What was verified:** `65/65` pytest tests in Python 3.11 (Docker) and 3.13 (host), `cli_runner.py` generating 3 valid traces, `tsc && vite build`, secret hygiene scans, live Docker Compose RBAC checks, GitHub Actions run `52287305991`, and live Vercel endpoint probes.
- **What remains incomplete:** Recording the Loom/YouTube demo video, running against a live `OPENAI_API_KEY` to collect real token/latency/cost metrics, attaching persistent Postgres on Vercel, adding Alembic migrations, and the optional Stretch Task.
