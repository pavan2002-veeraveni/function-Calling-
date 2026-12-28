# System Design

## 1. Design Goals & Non-Goals

### Goals
- Execute native OpenAI-compatible function calling end-to-end with zero stubbing in the production path.
- Never crash or leak stack traces/secrets when the model hallucinates tools, emits malformed JSON, violates schemas, or triggers runtime exceptions.
- Support parallel execution for independent read-only calls while keeping original `tool_call_id` ordering intact.
- Enforce deterministic safety guardrails on every request (budgets, hop cap, timeout, retries, output quarantine, secret redaction).
- Emit structured, redacted JSON traces for every model call, retry, timeout, tool call, budget rejection, and quarantine event.

### Non-Goals
- Multi-tenant authentication/RBAC (single workspace assessment scope).
- Exact provider token counting (approximated via character budgets; noted as future enhancement).
- Alembic migration pipeline execution in CI (schema created via SQLAlchemy `Base.metadata.create_all` at lifespan startup).

## 2. Function-Calling Engine

### 2.1 Allowlisted Registry (`ToolDispatcher`)
Tools are resolved strictly from an explicit dictionary mapping:

```python
self._registry = {
    "create_task": (CreateTaskArgs, self._run_create_task),
    "list_tasks": (ListTasksArgs, self._run_list_tasks),
    "update_task": (UpdateTaskArgs, self._run_update_task),
}
```

No dynamic `eval`, `getattr`, or arbitrary module import is permitted.

### 2.2 Validation Pipeline (Per Tool Call)
Every `ToolCallRequest(call_id, name, raw_arguments)` passes through five sequential gates:
1. **Allowlist check:** Unknown names return `error.code = "unknown_tool"`.
2. **JSON parse & type check:** Invalid JSON or non-object JSON (e.g., list/string/number) returns `error.code = "malformed_json"`.
3. **Pydantic strict schema check:** Extra properties (`extra="forbid"`), missing required fields, wrong types, or invalid enums return `error.code = "invalid_arguments"`.
4. **Domain execution:** Runs inside a fresh scoped SQLAlchemy session (`with self._db_factory() as db:`).
5. **Normalized exception mapping:**
   - `TaskNotFoundError` → `not_found` (recoverable)
   - `DomainValidationError` → `invalid_arguments` (recoverable)
   - Any unexpected `Exception` → `tool_execution_error` (generic message; **no traceback or raw exception text leaked**).

### 2.3 Parallel Execution Strategy
In `dispatch_batch()`:
- When `len(calls) > 1` **and** every call in the batch is in `READ_ONLY_TOOLS` (`{"list_tasks"}`), calls run concurrently via `ThreadPoolExecutor(max_workers=min(len(calls), 4))`.
- Futures are collected in submission order (`[f.result() for f in futures]`), guaranteeing deterministic `call_id` alignment in the `role: "tool"` messages sent back to the model.
- Batches containing any write tool (`create_task`, `update_task`) execute sequentially to avoid SQLite write contention and preserve causal ordering.
- Each tool call opens and closes its own DB session, avoiding cross-thread session sharing.
- Failures inside one parallel call are caught and converted into an error envelope inside `dispatch_one()`, isolating siblings from failing.

## 3. Guardrails Matrix

| Control | Default | Implementation | Outcome / Trace Event |
| --- | --- | --- | --- |
| Input budget | `AGENT_MAX_INPUT_CHARS=2000` | Rejects empty/whitespace or oversized prompts before calling LLM | `status="budget_rejected"`, event `budget_rejected` |
| Step / hop limit | `AGENT_MAX_HOPS=5` | Hard `for hop in range(1, max_hops + 1)` cap | `status="hop_limit"`, event `hop_limit_reached` |
| Per-call timeout | `AGENT_TIMEOUT_SECONDS=15.0` | Passed directly to `chat.completions.create(..., timeout=timeout)` | `status="timeout"`, event `timeout` |
| Retries with backoff | `AGENT_MAX_RETRIES=3` | Retries `429, 500, 502, 503, 504` with `min(0.5 * 2^(attempt-1), 4.0)` seconds | Event `retry`; `status="provider_error"` if exhausted |
| Output validation & quarantine | `AGENT_MAX_OUTPUT_CHARS=4000` | Rejects empty/whitespace or oversized final model content | `status="quarantined"`, event `output_quarantined` |
| Secret hygiene & redaction | Always on | Keys loaded solely via env vars (`pydantic-settings`); `TraceRecorder` masks `sk-*` and `Bearer *` tokens | Values replaced with `[REDACTED]` |

## 4. Data Model

Single relational table `tasks` defined in `backend/app/db/models.py`:

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `id` | `INTEGER` | Primary key, auto-increment | Exposed to UI & LLM as `#id` / `task_id` |
| `title` | `VARCHAR(200)` | `NOT NULL` | Validated `1..200` chars (trimmed) |
| `priority` | `VARCHAR(16)` | `NOT NULL`, default `'normal'` | Domain enum: `low`, `normal`, `high` |
| `status` | `VARCHAR(16)` | `NOT NULL`, default `'open'` | Domain enum: `open`, `completed` |
| `created_at` | `TIMESTAMPTZ` | Default UTC now | Stored timezone-aware |

Database engines supported:
- **PostgreSQL 16** (`postgresql+psycopg://...`) — default in Docker Compose.
- **SQLite** (`sqlite:///./task_assistant.db`) — zero-config local fallback.

## 5. Thread Safety & Concurrency Notes

- `TraceRecorder` guards `self.events.append(...)` with a `threading.Lock()` so concurrent `ThreadPoolExecutor` workers record events safely.
- `ToolDispatcher` creates a fresh SQLAlchemy `Session` per invocation inside `with self._db_factory() as db:`.
- `cli_runner.py` and unit tests use a file-backed temporary SQLite database (instead of `sqlite:///:memory:` without `StaticPool`) so worker threads share the same schema and data via independent connections, matching PostgreSQL's multi-connection behavior.

## 6. Security Design

- **No secrets in source:** `OPENAI_API_KEY` read only from environment / ignored `.env`.
- **Container hardening:** Backend container runs as non-root `appuser`; frontend nginx adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.
- **CI secret scanning:** Automated pipeline fails immediately if any `.env` file is tracked or secret regex matches source/docs/traces.
- **Graceful unconfigured state:** Without `OPENAI_API_KEY`, `/api/agent/chat` returns a structured HTTP `503` (`provider_unconfigured`) while task CRUD continues operating normally.
