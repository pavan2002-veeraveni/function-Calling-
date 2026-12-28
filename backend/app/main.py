from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agent.dispatcher import ToolDispatcher
from app.agent.loop import AgentOrchestrator
from app.agent.provider import OpenAIProvider
from app.core.config import settings
from app.db.session import SessionLocal, get_db, init_db
from app.services import tasks as task_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Task Assistant Function Calling API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


class CreateTaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["low", "normal", "high"] = "normal"


class UpdateTaskRequest(BaseModel):
    status: Literal["open", "completed"]


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2500)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/api/tasks")
def get_tasks(status: Literal["open", "completed", "all"] = Query("all"), db: Session = Depends(get_db)):
    return {"tasks": task_service.list_tasks(db, status=status)}


@app.post("/api/tasks", status_code=201)
def post_task(body: CreateTaskRequest, db: Session = Depends(get_db)):
    return task_service.create_task(db, title=body.title, priority=body.priority)


@app.patch("/api/tasks/{task_id}")
def patch_task(task_id: int, body: UpdateTaskRequest, db: Session = Depends(get_db)):
    try:
        return task_service.update_task(db, task_id=task_id, status=body.status)
    except task_service.TaskNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {"code": "not_found", "message": str(exc), "recoverable": True},
                "request_id": uuid.uuid4().hex[:12],
            },
        )


@app.post("/api/agent/chat")
def agent_chat(body: ChatRequest):
    if not settings.openai_api_key:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "code": "provider_unconfigured",
                    "message": "OPENAI_API_KEY is not configured in the environment.",
                    "recoverable": True,
                },
                "request_id": uuid.uuid4().hex[:12],
            },
        )
    provider = OpenAIProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        base_url=settings.openai_base_url,
    )
    orchestrator = AgentOrchestrator(provider=provider, dispatcher=ToolDispatcher(SessionLocal))
    res = orchestrator.run(body.message, save_trace=True)
    return {
        "trace_id": res.trace_id,
        "status": res.status,
        "answer": res.answer,
        "tool_activity": res.tool_activity,
    }
