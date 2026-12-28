# API & Tool Schemas Reference

## 1. REST API Endpoints

Base URL:
- Local dev: `http://127.0.0.1:8000` (configurable via `VITE_API_URL`)
- Docker Compose (via nginx): `/api/*` (same-origin proxy to `http://backend:8000/api/*`)

### `GET /api/health`
Verifies database connectivity with `SELECT 1`.

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "database": "connected"
}
```

---

### `GET /api/tasks?status={all|open|completed}`
Lists tasks ordered by ascending `id`.

**Response (`200 OK`):**
```json
{
  "tasks": [
    {
      "id": 1,
      "title": "Prepare Topic 4 demo",
      "priority": "high",
      "status": "open"
    }
  ]
}
```

---

### `POST /api/tasks`
Creates a new task.

**Request Body:**
```json
{
  "title": "Review open pull requests",
  "priority": "high"
}
```
- `title`: string, `1..200` chars
- `priority`: enum `["low", "normal", "high"]` (default `"normal"`)

**Response (`201 Created`):**
```json
{
  "id": 2,
  "title": "Review open pull requests",
  "priority": "high",
  "status": "open"
}
```

---

### `PATCH /api/tasks/{task_id}`
Updates an existing task's status.

**Request Body:**
```json
{
  "status": "completed"
}
```
- `status`: enum `["open", "completed"]`

**Response (`200 OK`):** updated task object.

**Response (`404 Not Found`):**
```json
{
  "detail": {
    "error": {
      "code": "not_found",
      "message": "Task 999 does not exist.",
      "recoverable": true
    },
    "request_id": "a1b2c3d4e5f6"
  }
}
```

---

### `POST /api/agent/chat`
Runs `AgentOrchestrator` with native function calling and saves a structured JSON trace to `traces/`.

**Request Body:**
```json
{
  "message": "Add a high priority task to review PRs"
}
```

**Response (`200 OK`):**
```json
{
  "trace_id": "8f632c8017b3",
  "status": "ok",
  "answer": "Created high-priority task: review PRs.",
  "tool_activity": [
    {
      "call_id": "call_1",
      "tool": "create_task",
      "ok": true,
      "error_code": null,
      "duration_ms": 19.46
    }
  ]
}
```

Possible `status` values: `ok`, `budget_rejected`, `timeout`, `provider_error`, `quarantined`, `hop_limit`.

**Response (`503 Service Unavailable` when `OPENAI_API_KEY` is unset):**
```json
{
  "detail": {
    "error": {
      "code": "provider_unconfigured",
      "message": "OPENAI_API_KEY is not configured in the environment.",
      "recoverable": true
    },
    "request_id": "f6e5d4c3b2a1"
  }
}
```

## 2. Strict Function-Calling Tool Schemas

Defined in `backend/app/agent/schemas.py`. Every tool uses `strict: true`, explicit `required` fields, enum constraints where applicable, and `additionalProperties: false`, mirrored by Pydantic models with `ConfigDict(extra="forbid")`.

| Tool | Required Fields | Enum Constraints | Access Type |
| --- | --- | --- | --- |
| `create_task` | `title`, `priority` | `priority ∈ {"low", "normal", "high"}` | Write (serial) |
| `list_tasks` | `status` | `status ∈ {"open", "completed", "all"}` | Read-only (parallel) |
| `update_task` | `task_id`, `status` | `status ∈ {"open", "completed"}` | Write (serial) |

## 3. Normalized Tool Result Envelopes

**Success:**
```json
{ "ok": true, "data": { "id": 1, "title": "...", "priority": "high", "status": "open" } }
```

**Recoverable Error:**
```json
{
  "ok": false,
  "error": {
    "code": "invalid_arguments",
    "message": "Arguments for 'create_task' failed schema validation.",
    "recoverable": true
  }
}
```

| Error Code | Trigger | Recoverable |
| --- | --- | --- |
| `unknown_tool` | Tool name not in `ToolDispatcher._registry` | `true` |
| `malformed_json` | Raw arguments invalid JSON or non-object | `true` |
| `invalid_arguments` | Pydantic validation or domain rule failure | `true` |
| `not_found` | `update_task` target ID does not exist | `true` |
| `tool_execution_error` | Unexpected internal handler exception (sanitized) | `true` |

## 4. Trace Event Schema (`traces/*.json`)

```json
{
  "trace_id": "2f4073761f65",
  "events": [
    {
      "timestamp": "2026-12-28T10:58:14.426711+00:00",
      "trace_id": "2f4073761f65",
      "event": "model_call",
      "hop": 1,
      "attempt": 1,
      "tool_call_count": 2,
      "duration_ms": 0.0
    },
    {
      "timestamp": "2026-12-28T10:58:14.433703+00:00",
      "trace_id": "2f4073761f65",
      "event": "tool_call",
      "call_id": "call_open",
      "tool_name": "list_tasks",
      "ok": true,
      "error_code": null,
      "duration_ms": 6.17
    }
  ]
}
```

Event types emitted: `model_call`, `tool_call`, `retry`, `timeout`, `provider_error`, `budget_rejected`, `output_quarantined`, `hop_limit_reached`.
