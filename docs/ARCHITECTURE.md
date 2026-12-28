# Architecture

## 1. High-Level Overview

Task Assistant is a three-tier full-stack application demonstrating **production-grade native LLM function calling** with strict schema validation, allowlisted dispatch, parallel read execution, recoverable error envelopes, layered guardrails, and structured JSON tracing.

```mermaid
flowchart LR
    User["User Browser"] -->|HTTP :5173| Nginx["Frontend Container<br/>(nginx:1.27-alpine + React SPA)"]
    Nginx -->|"Static assets /"| SPA["React 18 + Vite UI"]
    Nginx -->|"Reverse proxy /api/*"| API["FastAPI Backend<br/>(Python 3.11 / Uvicorn :8000)"]

    API -->|"REST CRUD"| Service["Task Domain Service<br/>(app/services/tasks.py)"]
    API -->|"POST /api/agent/chat"| Orch["AgentOrchestrator<br/>(app/agent/loop.py)"]

    Orch -->|"LLMProvider protocol"| OpenAI["OpenAI-Compatible API<br/>(gpt-4o-mini)"]
    Orch -->|"dispatch_batch()"| Disp["ToolDispatcher<br/>(app/agent/dispatcher.py)"]
    Disp -->|"Allowlist + Pydantic"| Service

    Service -->|"SQLAlchemy 2.0"| DB[("PostgreSQL 16<br/>(or SQLite local)")]
    Orch -->|"Redacted events"| Traces[("Structured JSON Traces<br/>(traces/*.json)")]
    Disp -->|"Per-call telemetry"| Traces
```

## 2. Layered Backend Architecture

The backend isolates HTTP transport, LLM orchestration, tool dispatch, domain logic, and persistence so that **both the REST API and AI tool calls execute the exact same validated service functions**.

| Layer | Directory / File | Responsibility |
| --- | --- | --- |
| API Transport | `backend/app/main.py` | FastAPI routes, CORS middleware, lifespan DB initialization, HTTP status mapping |
| Orchestration | `backend/app/agent/loop.py` | Bounded hop loop, input/output budgets, timeouts, exponential-backoff retries, output quarantine |
| Provider Abstraction | `backend/app/agent/provider.py` | `LLMProvider` protocol + `OpenAIProvider` adapter mapping transient HTTP errors & timeouts |
| Tool Dispatch | `backend/app/agent/dispatcher.py` | Allowlisted registry, JSON parsing, Pydantic validation, parallel read execution, error normalization |
| Tool Contracts | `backend/app/agent/schemas.py` | Strict JSON Schemas (`strict: true`, `additionalProperties: false`) and Pydantic argument models |
| Error Envelope | `backend/app/agent/errors.py` | Uniform `{"ok": true, "data": ...}` and `{"ok": false, "error": {...}}` constructors |
| Domain Service | `backend/app/services/tasks.py` | Single source of truth for `create_task`, `list_tasks`, and `update_task` |
| Persistence | `backend/app/db/` | SQLAlchemy declarative `Task` model, engine, and session factory |
| Config & Observability | `backend/app/core/` | Env-based `Settings` and thread-safe, secret-redacting `TraceRecorder` |

## 3. Function-Calling Control Flow

```mermaid
sequenceDiagram
    participant U as User / UI
    participant A as FastAPI (/api/agent/chat)
    participant O as AgentOrchestrator
    participant L as LLMProvider
    participant D as ToolDispatcher
    participant S as TaskService / DB
    participant T as TraceRecorder

    U->>A: POST { message }
    A->>O: run(message, save_trace=True)
    O->>O: Validate input budget (1..2000 chars)
    loop hop = 1 .. max_hops (5)
        O->>L: complete(messages, TOOL_SCHEMAS, timeout=15s)
        alt Transient error (429/5xx)
            O->>T: record("retry", backoff)
            O->>O: Exponential backoff (capped at 4s)
        else Timeout
            O->>T: record("timeout")
            O-->>A: status="timeout"
        end
        O->>T: record("model_call", hop, tool_call_count, duration_ms)
        alt No tool_calls
            O->>O: Validate final output (non-empty, <= 4000 chars)
            O->>T: save("traces/trace_<id>.json")
            O-->>A: AgentResponse(status="ok" | "quarantined")
        else Has tool_calls
            O->>D: dispatch_batch(tool_calls, trace)
            alt All read-only & count > 1
                D->>S: Execute concurrently (ThreadPoolExecutor, max 4)
            else Write or single call
                D->>S: Execute sequentially
            end
            D->>T: record("tool_call", call_id, ok, error_code, duration_ms)
            D-->>O: Ordered ToolCallResults (preserving call_id)
            O->>O: Append role="tool" messages
        end
    end
    O->>T: record("hop_limit_reached")
    O-->>A: status="hop_limit"
```

## 4. Deployment & Network Topology

- **Local development:** FastAPI serves on `127.0.0.1:8000` (SQLite default) and Vite dev server serves on `localhost:5173` (configurable via `VITE_API_URL` and `CORS_ORIGINS`).
- **Docker Compose:**
  - `frontend` (`nginx:1.27-alpine`) exposes `${FRONTEND_PORT:-5173}:80` and reverse-proxies `/api/*` to `http://backend:8000/api/*` on the internal bridge network (same-origin, no CORS friction).
  - `backend` (`python:3.11-slim`, non-root `appuser`) exposes `${BACKEND_PORT:-8000}:8000`, persists traces to `./traces:/traces`, and connects to PostgreSQL `db:5432`.
  - `db` (`postgres:16-alpine`) persists data in the named `pgdata` volume with `pg_isready` healthchecks.
- **CI/CD:** Single GitHub Actions workflow (`.github/workflows/ci-cd.yml`) validates secret hygiene, backend tests & traces, frontend typecheck & build, full-stack Compose smoke tests, GHCR image publishing, and gated production deployment.

## 5. Key Architectural Decisions

1. **Treat the model as an untrusted caller:** Provider-side `strict: true` schemas are paired with runtime Pydantic validation (`ConfigDict(extra="forbid")`) and domain service checks.
2. **Protocol-based LLM boundary:** `LLMProvider` decouples orchestration from the OpenAI SDK, enabling fast, deterministic, zero-network testing via `ScriptedProvider`.
3. **Shared service layer:** Eliminates logic drift between REST CRUD endpoints and LLM tool calls.
4. **Same-origin nginx proxy in Docker:** Eliminates hardcoded host URLs in production bundles while keeping `VITE_API_URL` configurable for local dev.
