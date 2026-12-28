# Role-Based Access Control (RBAC)

Task Assistant enforces Role-Based Access Control across **every layer**: REST API routes, LLM schema filtering, runtime `ToolDispatcher` checks, audit traces, and the React UI.

## 1. Role & Permission Matrix

Defined in `backend/app/core/rbac.py`.

| Permission | Description | `admin` | `manager` | `member` | `viewer` |
| --- | --- | :---: | :---: | :---: | :---: |
| `tasks:read` | `GET /api/tasks`, `list_tasks` tool | Yes | Yes | Yes | Yes |
| `tasks:create` | `POST /api/tasks`, `create_task` tool | Yes | Yes | Yes | No |
| `tasks:update` | `PATCH /api/tasks/{id}`, `update_task` tool | Yes | Yes | Yes | No |
| `tasks:delete` | `DELETE /api/tasks/{id}` | Yes | Yes | No | No |
| `agent:chat` | `POST /api/agent/chat` | Yes | Yes | Yes | No |
| `traces:read` | `GET /api/traces` (Traces UI tab) | Yes | Yes | No | No |
| `users:manage` | `GET /api/users`, `PATCH /api/users/{id}/role` | Yes | No | No | No |

## 2. Defense-in-Depth for Function Calling

1. **API Gate:** `require_permission(Permission.AGENT_CHAT)` rejects `viewer` accounts with HTTP `403` before invoking the agent.
2. **Schema Filtering:** `AgentOrchestrator.run(..., actor_role=user.role)` calls `get_tool_schemas_for_role(role)` so the model only sees tools permitted for the caller.
3. **Runtime Tool Enforcement:** `ToolDispatcher.dispatch_one(..., actor_role=role)` independently verifies `TOOL_REQUIRED_PERMISSION[tool_name]` before parsing/executing. Even under prompt injection, unauthorized tool calls return:
   ```json
   {
     "ok": false,
     "error": {
       "code": "forbidden",
       "message": "Role 'viewer' lacks permission 'tasks:create' to execute 'create_task'.",
       "recoverable": false
     }
   }
   ```
4. **Trace Attribution:** Every `model_call`, `tool_call`, and `budget_rejected` trace event records `actor_role`.

## 3. Authentication Design

- **Password hashing:** Standard-library `hashlib.scrypt` with random 16-byte per-user salt, verified via constant-time `hmac.compare_digest`.
- **Access tokens:** HMAC-SHA256 signed JWT-format tokens (`sub`, `email`, `role`, `iat`, `exp`) with configurable `AUTH_SECRET_KEY` and `AUTH_TOKEN_TTL_MINUTES` (default `480`).
- **Bootstrap admin:** The **first registered account** automatically receives role `admin`; subsequent self-registered accounts receive least-privilege `member`.
- **Last-admin protection:** `update_user_role()` blocks demoting or deactivating the last active admin (`HTTP 409 last_admin_protection`).
- **Zero hardcoded credentials:** No default passwords or tokens exist in source code.

## 4. Module Updates

- `backend/app/core/rbac.py` — `Role`, `Permission`, `ROLE_PERMISSIONS`, `TOOL_REQUIRED_PERMISSION`, helpers
- `backend/app/core/security.py` — `scrypt` password hashing + HMAC-SHA256 access tokens
- `backend/app/db/models.py` — added `users` table
- `backend/app/services/users.py` — registration, auth, listing, role/status updates
- `backend/app/api/deps.py` — `get_current_user` & `require_permission` dependencies
- `backend/app/agent/schemas.py` — added `get_tool_schemas_for_role`
- `backend/app/agent/dispatcher.py` — runtime permission check + `actor_role` trace logging
- `backend/app/agent/loop.py` — forwards `actor_role` and filters tool schemas per run
- `backend/app/services/tasks.py` — added `delete_task`
- `backend/app/main.py` — auth, RBAC-protected tasks, agent, traces & user-admin endpoints
- `frontend/src/App.tsx` — Sign In / Register screen, role badges, conditional controls, Traces tab (`manager`/`admin`), Users & Roles tab (`admin`)

## 5. Demo Login Credentials (Local / Assessment)

When `SEED_DEMO_USERS=true` (default in local and Docker Compose dev), startup idempotently seeds one account per role and exposes them on the Sign In UI via `GET /api/auth/demo-accounts` for one-click testing:

| Role | Name | Email | Password |
| --- | --- | --- | --- |
| `admin` | Alex Rivera | `admin@taskassistant.demo` | `AdminDemo!123` |
| `manager` | Maya Chen | `manager@taskassistant.demo` | `ManagerDemo!123` |
| `member` | Jordan Patel | `member@taskassistant.demo` | `MemberDemo!123` |
| `viewer` | Samira Khan | `viewer@taskassistant.demo` | `ViewerDemo!123` |

> Set `SEED_DEMO_USERS=false` in production deployments to disable demo seeding and hide `/api/auth/demo-accounts`.
