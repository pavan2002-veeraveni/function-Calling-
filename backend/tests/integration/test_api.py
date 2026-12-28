"""Integration tests for FastAPI REST endpoints, authentication & RBAC enforcement."""
from __future__ import annotations

import json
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
    monkeypatch.setattr(settings, "seed_demo_users", False)
    main_module.app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(main_module.app) as client:
            yield client
    finally:
        main_module.app.dependency_overrides.clear()


def _register(client: TestClient, email: str, name: str = "Test User", password: str = "Password123!"):
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": password},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["user"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_public_roles_endpoints(api_client):
    assert api_client.get("/api/health").json() == {"status": "ok", "database": "connected"}
    roles_resp = api_client.get("/api/auth/roles")
    assert roles_resp.status_code == 200
    assert {r["role"] for r in roles_resp.json()["roles"]} == {"admin", "manager", "member", "viewer"}


def test_unauthenticated_requests_return_401(api_client):
    assert api_client.get("/api/tasks").status_code == 401
    assert api_client.post("/api/tasks", json={"title": "No Auth", "priority": "low"}).status_code == 401
    assert api_client.post("/api/agent/chat", json={"message": "hi"}).status_code == 401
    assert api_client.get("/api/traces").status_code == 401
    assert api_client.get("/api/users").status_code == 401


def test_auth_bootstrap_login_me_and_duplicate_conflict(api_client):
    admin_tok, admin = _register(api_client, "admin@example.com", "Admin")
    assert admin["role"] == "admin"

    member_tok, member = _register(api_client, "member@example.com", "Member")
    assert member["role"] == "member"

    dup = api_client.post(
        "/api/auth/register",
        json={"email": "admin@example.com", "full_name": "Dup", "password": "Password123!"},
    )
    assert dup.status_code == 409

    bad_login = api_client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "WrongPassword!"}
    )
    assert bad_login.status_code == 401

    good_login = api_client.post(
        "/api/auth/login", json={"email": "member@example.com", "password": "Password123!"}
    )
    assert good_login.status_code == 200
    assert good_login.json()["user"]["role"] == "member"

    me = api_client.get("/api/auth/me", headers=_headers(admin_tok))
    assert me.status_code == 200
    assert "users:manage" in me.json()["user"]["permissions"]

    me_member = api_client.get("/api/auth/me", headers=_headers(member_tok))
    assert "users:manage" not in me_member.json()["user"]["permissions"]


def test_full_rbac_matrix_enforcement_across_all_roles(api_client):
    admin_tok, admin = _register(api_client, "admin@example.com", "Admin")
    member_tok, member = _register(api_client, "member@example.com", "Member")
    manager_tok, manager = _register(api_client, "manager@example.com", "Manager")
    viewer_tok, viewer = _register(api_client, "viewer@example.com", "Viewer")

    # Admin assigns manager and viewer roles
    assert api_client.patch(
        f"/api/users/{manager['id']}/role", json={"role": "manager"}, headers=_headers(admin_tok)
    ).status_code == 200
    assert api_client.patch(
        f"/api/users/{viewer['id']}/role", json={"role": "viewer"}, headers=_headers(admin_tok)
    ).status_code == 200

    # Admin cannot demote last active admin
    last_admin = api_client.patch(
        f"/api/users/{admin['id']}/role", json={"role": "viewer"}, headers=_headers(admin_tok)
    )
    assert last_admin.status_code == 409

    # Member can create/read/update, cannot delete/read traces/manage users
    created = api_client.post(
        "/api/tasks", json={"title": "Member task", "priority": "normal"}, headers=_headers(member_tok)
    )
    assert created.status_code == 201
    task_id = created.json()["id"]
    assert api_client.patch(
        f"/api/tasks/{task_id}", json={"status": "completed"}, headers=_headers(member_tok)
    ).status_code == 200
    assert api_client.delete(f"/api/tasks/{task_id}", headers=_headers(member_tok)).status_code == 403
    assert api_client.get("/api/traces", headers=_headers(member_tok)).status_code == 403
    assert api_client.get("/api/users", headers=_headers(member_tok)).status_code == 403

    # Viewer is strictly read-only
    assert api_client.get("/api/tasks", headers=_headers(viewer_tok)).status_code == 200
    assert api_client.post(
        "/api/tasks", json={"title": "Nope", "priority": "low"}, headers=_headers(viewer_tok)
    ).status_code == 403
    assert api_client.patch(
        f"/api/tasks/{task_id}", json={"status": "open"}, headers=_headers(viewer_tok)
    ).status_code == 403
    assert api_client.delete(f"/api/tasks/{task_id}", headers=_headers(viewer_tok)).status_code == 403
    assert api_client.post(
        "/api/agent/chat", json={"message": "list"}, headers=_headers(viewer_tok)
    ).status_code == 403
    assert api_client.get("/api/traces", headers=_headers(viewer_tok)).status_code == 403
    assert api_client.get("/api/users", headers=_headers(viewer_tok)).status_code == 403

    # Manager can inspect traces & delete tasks, cannot manage users
    assert api_client.get("/api/traces", headers=_headers(manager_tok)).status_code == 200
    assert api_client.get("/api/users", headers=_headers(manager_tok)).status_code == 403
    assert api_client.delete(f"/api/tasks/{task_id}", headers=_headers(manager_tok)).status_code == 200


def test_task_validation_and_not_found_errors(api_client):
    tok, _ = _register(api_client, "admin@example.com")
    assert api_client.post("/api/tasks", json={"title": "", "priority": "normal"}, headers=_headers(tok)).status_code == 422
    assert api_client.post("/api/tasks", json={"title": "X", "priority": "critical"}, headers=_headers(tok)).status_code == 422
    assert api_client.get("/api/tasks?status=archived", headers=_headers(tok)).status_code == 422

    missing = api_client.patch("/api/tasks/999999", json={"status": "completed"}, headers=_headers(tok))
    assert missing.status_code == 404
    assert missing.json()["detail"]["error"]["code"] == "not_found"

    missing_del = api_client.delete("/api/tasks/999999", headers=_headers(tok))
    assert missing_del.status_code == 404
    assert missing_del.json()["detail"]["error"]["code"] == "not_found"

    missing_user = api_client.patch("/api/users/999999/role", json={"role": "viewer"}, headers=_headers(tok))
    assert missing_user.status_code == 404
    assert missing_user.json()["detail"]["error"]["code"] == "not_found"


def test_agent_chat_unconfigured_returns_503_and_mocked_succeeds(api_client, tmp_path: Path, monkeypatch):
    tok, _ = _register(api_client, "admin@example.com")
    monkeypatch.setattr(settings, "openai_api_key", "")
    unconf = api_client.post("/api/agent/chat", json={"message": "List tasks"}, headers=_headers(tok))
    assert unconf.status_code == 503
    assert unconf.json()["detail"]["error"]["code"] == "provider_unconfigured"

    monkeypatch.setattr(settings, "openai_api_key", "test-key-not-real")
    fake_provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("api_c1", "create_task", '{"title": "From AI", "priority": "high"}')]),
        ModelTurn("Created high-priority task 'From AI'."),
    ])
    monkeypatch.setattr(main_module, "OpenAIProvider", lambda **_: fake_provider)

    def save_to_tmp(self, directory=None, filename=None):
        p = tmp_path / (filename or f"trace_{self.trace_id}.json")
        p.write_text(json.dumps({"trace_id": self.trace_id, "events": self.events}), encoding="utf-8")
        return p

    monkeypatch.setattr("app.core.logging.TraceRecorder.save", save_to_tmp)

    resp = api_client.post(
        "/api/agent/chat",
        json={"message": "Create high priority task From AI"},
        headers=_headers(tok),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["actor_role"] == "admin"
    assert body["tool_activity"][0]["ok"] is True
    assert (tmp_path / f"trace_{body['trace_id']}.json").exists()


def test_cors_allows_configured_origin_and_blocks_unknown(api_client):
    allowed_origin = [o.strip() for o in settings.cors_origins.split(",") if o.strip()][0]
    allowed = api_client.options(
        "/api/tasks",
        headers={"Origin": allowed_origin, "Access-Control-Request-Method": "GET"},
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == allowed_origin

    blocked = api_client.options(
        "/api/tasks",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_demo_accounts_endpoint_respects_flag(api_client, monkeypatch):
    monkeypatch.setattr(settings, "seed_demo_users", True)
    enabled = api_client.get("/api/auth/demo-accounts")
    assert enabled.status_code == 200
    body = enabled.json()
    assert body["enabled"] is True
    assert {a["role"] for a in body["accounts"]} == {"admin", "manager", "member", "viewer"}

    monkeypatch.setattr(settings, "seed_demo_users", False)
    disabled = api_client.get("/api/auth/demo-accounts")
    assert disabled.status_code == 200
    assert disabled.json() == {"enabled": False, "accounts": []}
