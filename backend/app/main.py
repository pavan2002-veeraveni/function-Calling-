from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.dispatcher import ToolDispatcher
from app.agent.loop import AgentOrchestrator
from app.agent.provider import OpenAIProvider
from app.api.deps import get_current_user, require_permission
from app.core.config import settings
from app.core.rbac import Permission, role_metadata
from app.core.security import create_access_token
from app.db.models import User
from app.db.session import SessionLocal, get_db, init_db
from app.services import tasks as task_service
from app.services import users as user_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if settings.seed_demo_users:
        with SessionLocal() as db:
            user_service.seed_demo_users(db)
    yield


app = FastAPI(title="Task Assistant Function Calling API (RBAC)", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error_detail(code: str, message: str, recoverable: bool = True) -> dict:
    return {
        "error": {"code": code, "message": message, "recoverable": recoverable},
        "request_id": uuid.uuid4().hex[:12],
    }


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UpdateUserRoleRequest(BaseModel):
    role: Literal["admin", "manager", "member", "viewer"] | None = None
    is_active: bool | None = None


class CreateTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["low", "normal", "high"] = "normal"


class UpdateTaskRequest(BaseModel):
    status: Literal["open", "completed"]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2500)


# ─── Public Health & Role Metadata ──────────────────────────────────────────

@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/api/auth/roles")
def get_roles():
    return {"roles": role_metadata()}


@app.get("/api/auth/demo-accounts")
def get_demo_accounts():
    if not settings.seed_demo_users:
        return {"enabled": False, "accounts": []}
    return {"enabled": True, "accounts": user_service.DEMO_ACCOUNTS}


# ─── Authentication ─────────────────────────────────────────────────────────

@app.post("/api/auth/register", status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    try:
        user = user_service.register_user(
            db,
            email=body.email,
            full_name=body.full_name,
            password=body.password,
        )
    except user_service.UserAlreadyExistsError as exc:
        raise HTTPException(status_code=409, detail=_error_detail("email_exists", str(exc)))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_error_detail("invalid_input", str(exc)))

    token = create_access_token(subject=user["id"], email=user["email"], role=user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    try:
        user = user_service.authenticate_user(db, email=body.email, password=body.password)
    except user_service.InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=_error_detail("invalid_credentials", str(exc)))

    serialized = user_service.serialize_user(user, include_permissions=True)
    token = create_access_token(subject=user.id, email=user.email, role=user.role)
    return {"access_token": token, "token_type": "bearer", "user": serialized}


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"user": user_service.serialize_user(user, include_permissions=True)}


# ─── Tasks (RBAC Protected) ─────────────────────────────────────────────────

@app.get("/api/tasks")
def get_tasks(
    status: Literal["open", "completed", "all"] = Query("all"),
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.TASKS_READ)),
):
    return {"tasks": task_service.list_tasks(db, status=status)}


@app.post("/api/tasks", status_code=201)
def post_task(
    body: CreateTaskRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.TASKS_CREATE)),
):
    return task_service.create_task(db, title=body.title, priority=body.priority)


@app.patch("/api/tasks/{task_id}")
def patch_task(
    task_id: int,
    body: UpdateTaskRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.TASKS_UPDATE)),
):
    try:
        return task_service.update_task(db, task_id=task_id, status=body.status)
    except task_service.TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_error_detail("not_found", str(exc)))


@app.delete("/api/tasks/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.TASKS_DELETE)),
):
    try:
        return {"deleted": task_service.delete_task(db, task_id=task_id)}
    except task_service.TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_error_detail("not_found", str(exc)))


# ─── AI Function-Calling Agent (RBAC Protected + Tool-Level RBAC) ───────────

@app.post("/api/agent/chat")
def agent_chat(
    body: ChatRequest,
    user: User = Depends(require_permission(Permission.AGENT_CHAT)),
):
    if not settings.openai_api_key:
        raise HTTPException(
            status_code=503,
            detail=_error_detail(
                "provider_unconfigured",
                "OPENAI_API_KEY is not configured in the environment.",
            ),
        )
    provider = OpenAIProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        base_url=settings.openai_base_url,
    )
    orchestrator = AgentOrchestrator(provider=provider, dispatcher=ToolDispatcher(SessionLocal))
    res = orchestrator.run(body.message, save_trace=True, actor_role=user.role)
    return {
        "trace_id": res.trace_id,
        "actor_role": user.role,
        "status": res.status,
        "answer": res.answer,
        "tool_activity": res.tool_activity,
    }


# ─── Traces Inspector (Manager & Admin) ─────────────────────────────────────

@app.get("/api/traces")
def list_traces(_: User = Depends(require_permission(Permission.TRACES_READ))):
    candidate_dirs = [Path(__file__).resolve().parents[2] / "traces"]
    if os.getenv("VERCEL"):
        candidate_dirs.append(Path("/tmp/traces"))

    all_paths: list[Path] = []
    for d in candidate_dirs:
        if d.exists():
            all_paths.extend(d.glob("trace_*.json"))
    if not all_paths:
        return {"traces": []}

    items = []
    trace_paths = sorted(all_paths, key=lambda p: p.stat().st_mtime, reverse=True)
    for path in trace_paths[:50]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            events = payload.get("events", [])
            items.append({
                "filename": path.name,
                "trace_id": payload.get("trace_id", ""),
                "event_count": len(events),
                "tool_calls": sum(1 for e in events if e.get("event") == "tool_call"),
                "errors": sum(1 for e in events if e.get("event") == "tool_call" and not e.get("ok")),
                "events": events,
            })
        except Exception:
            continue
    return {"traces": items}


# ─── User & Role Management (Admin Only) ────────────────────────────────────

@app.get("/api/users")
def get_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.USERS_MANAGE)),
):
    return {"users": user_service.list_users(db)}


@app.patch("/api/users/{user_id}/role")
def patch_user_role(
    user_id: int,
    body: UpdateUserRoleRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission(Permission.USERS_MANAGE)),
):
    try:
        return {
            "user": user_service.update_user_role(
                db,
                user_id=user_id,
                role=body.role,
                is_active=body.is_active,
            )
        }
    except user_service.UserNotFoundError as exc:
        raise HTTPException(status_code=404, detail=_error_detail("not_found", str(exc)))
    except user_service.LastAdminProtectionError as exc:
        raise HTTPException(
            status_code=409,
            detail=_error_detail("last_admin_protection", str(exc), recoverable=False),
        )
