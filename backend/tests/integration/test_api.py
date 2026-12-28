"""Integration tests for FastAPI REST endpoints & /api/agent/chat."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.agent.dispatcher import ToolCallRequest
from app.agent.provider import ModelTurn
from app.core.config import settings
from app.db.session import get_db
from tests.conftest import ScriptedProvider


@pytest.fixture
def api_client(db_factory, monkeypatch):
    def override_get_db():
        with db_factory() as db:
            yield db

    monkeypatch.setattr(main_module, "init_db", lambda: None)
    monkeypatch.setattr(main_module, "SessionLocal", db_factory)
    main_module.app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(main_module.app) as client:
            yield client
    finally:
        main_module.app.dependency_overrides.clear()


def test_health_endpoint(api_client):
    resp = api_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "connected"}


def test_task_crud_roundtrip_and_filtering(api_client):
    created = api_client.post("/api/tasks", json={"title": "Verify API", "priority": "high"})
    assert created.status_code == 201
    task = created.json()
    assert task["title"] == "Verify API"
    assert task["priority"] == "high"
    assert task["status"] == "open"

    open_list = api_client.get("/api/tasks?status=open")
    assert open_list.status_code == 200
    assert any(t["id"] == task["id"] for t in open_list.json()["tasks"])

    completed = api_client.patch(f"/api/tasks/{task['id']}", json={"status": "completed"})
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    done_list = api_client.get("/api/tasks?status=completed")
    assert done_list.status_code == 200
    assert any(t["id"] == task["id"] for t in done_list.json()["tasks"])

    reopened = api_client.patch(f"/api/tasks/{task['id']}", json={"status": "open"})
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"


@pytest.mark.parametrize(
    "bad_body",
    [
        {"title": "", "priority": "normal"},
        {"title": "Valid", "priority": "critical"},
        {"priority": "high"},
    ],
)
def test_post_task_validation_errors_return_422(api_client, bad_body):
    assert api_client.post("/api/tasks", json=bad_body).status_code == 422


def test_get_tasks_invalid_status_filter_returns_422(api_client):
    assert api_client.get("/api/tasks?status=archived").status_code == 422


def test_patch_missing_task_returns_structured_404(api_client):
    resp = api_client.patch("/api/tasks/999999", json={"status": "completed"})
    assert resp.status_code == 404
    detail = resp.json()["detail"]
    assert detail["error"]["code"] == "not_found"
    assert detail["error"]["recoverable"] is True
    assert detail["request_id"]


def test_agent_chat_unconfigured_returns_structured_503(api_client, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")
    resp = api_client.post("/api/agent/chat", json={"message": "List my tasks"})
    assert resp.status_code == 503
    detail = resp.json()["detail"]
    assert detail["error"]["code"] == "provider_unconfigured"
    assert detail["error"]["recoverable"] is True
    assert detail["request_id"]


def test_agent_chat_end_to_end_creates_task_and_saves_trace(api_client, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "test-key-not-real")
    fake_provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("api_c1", "create_task", '{"title": "From AI", "priority": "high"}')]),
        ModelTurn("Created high-priority task 'From AI'."),
    ])
    monkeypatch.setattr(main_module, "OpenAIProvider", lambda **_: fake_provider)

    def save_to_tmp(self, directory=None, filename=None):
        import json
        p = tmp_path / (filename or f"trace_{self.trace_id}.json")
        p.write_text(json.dumps({"trace_id": self.trace_id, "events": self.events}), encoding="utf-8")
        return p

    monkeypatch.setattr("app.core.logging.TraceRecorder.save", save_to_tmp)

    resp = api_client.post("/api/agent/chat", json={"message": "Create high priority task From AI"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["trace_id"]
    assert body["tool_activity"][0]["tool"] == "create_task"
    assert body["tool_activity"][0]["ok"] is True
    assert (tmp_path / f"trace_{body['trace_id']}.json").exists()

    tasks = api_client.get("/api/tasks?status=open").json()["tasks"]
    assert any(t["title"] == "From AI" and t["priority"] == "high" for t in tasks)


def test_cors_allows_configured_origin_and_blocks_unknown(api_client):
    allowed = api_client.options(
        "/api/tasks",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = api_client.options(
        "/api/tasks",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in blocked.headers
