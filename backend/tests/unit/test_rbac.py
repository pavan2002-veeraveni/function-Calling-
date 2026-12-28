"""Unit tests for RBAC policy, scrypt/HMAC security, user service, and tool-level enforcement."""
from __future__ import annotations

import pytest

from app.agent.dispatcher import ToolCallRequest
from app.agent.loop import AgentOrchestrator
from app.agent.provider import ModelTurn
from app.agent.schemas import get_tool_schemas_for_role
from app.core.logging import TraceRecorder
from app.core.rbac import (
    Permission,
    Role,
    allowed_tool_names,
    has_permission,
    role_metadata,
)
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services import tasks as task_service
from app.services import users as user_service
from tests.conftest import ScriptedProvider


def test_password_hash_and_verify():
    hashed = hash_password("StrongPass123!")
    assert hashed.startswith("scrypt$")
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False
    assert verify_password("StrongPass123!", "corrupt-hash") is False


def test_access_token_sign_verify_tamper_and_expiry():
    secret = "unit-test-signing-key-value"
    token = create_access_token(
        subject=42,
        email="alice@example.com",
        role=Role.MANAGER.value,
        ttl_minutes=5,
        secret_key=secret,
    )
    payload = decode_access_token(token, secret_key=secret)
    assert payload["sub"] == "42"
    assert payload["email"] == "alice@example.com"
    assert payload["role"] == "manager"

    # Tampered signature rejected
    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered, secret_key=secret)

    # Wrong signing secret rejected
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, secret_key="different-secret")

    # Expired token rejected
    expired = create_access_token(
        subject=1,
        email="old@example.com",
        role=Role.VIEWER.value,
        ttl_minutes=-1,
        secret_key=secret,
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(expired, secret_key=secret)


def test_role_permission_matrix():
    assert has_permission(Role.ADMIN, Permission.USERS_MANAGE)
    assert has_permission(Role.ADMIN, Permission.TRACES_READ)
    assert has_permission(Role.ADMIN, Permission.TASKS_DELETE)

    assert not has_permission(Role.MANAGER, Permission.USERS_MANAGE)
    assert has_permission(Role.MANAGER, Permission.TRACES_READ)
    assert has_permission(Role.MANAGER, Permission.TASKS_DELETE)

    assert not has_permission(Role.MEMBER, Permission.TASKS_DELETE)
    assert not has_permission(Role.MEMBER, Permission.TRACES_READ)
    assert has_permission(Role.MEMBER, Permission.AGENT_CHAT)
    assert has_permission(Role.MEMBER, Permission.TASKS_CREATE)

    assert has_permission(Role.VIEWER, Permission.TASKS_READ)
    assert not has_permission(Role.VIEWER, Permission.TASKS_CREATE)
    assert not has_permission(Role.VIEWER, Permission.TASKS_UPDATE)
    assert not has_permission(Role.VIEWER, Permission.AGENT_CHAT)

    assert len(role_metadata()) == 4


def test_tool_schemas_filtered_by_role():
    assert allowed_tool_names(Role.VIEWER) == ["list_tasks"]
    assert [s["function"]["name"] for s in get_tool_schemas_for_role(Role.VIEWER)] == ["list_tasks"]
    assert set(allowed_tool_names(Role.MEMBER)) == {"list_tasks", "create_task", "update_task"}
    assert len(get_tool_schemas_for_role(Role.ADMIN)) == 3


def test_dispatcher_blocks_unauthorized_tool_call_for_viewer(db_factory, dispatcher):
    trace = TraceRecorder("rbac-deny")
    result = dispatcher.dispatch_one(
        ToolCallRequest("c_deny", "create_task", '{"title": "Blocked", "priority": "high"}'),
        trace,
        actor_role=Role.VIEWER,
    )
    assert result.payload["ok"] is False
    assert result.payload["error"]["code"] == "forbidden"
    assert result.payload["error"]["recoverable"] is False
    assert trace.events[0]["actor_role"] == "viewer"
    assert trace.events[0]["error_code"] == "forbidden"

    # Confirm nothing was written to DB
    with db_factory() as db:
        assert task_service.list_tasks(db) == []


def test_orchestrator_exposes_only_role_permitted_tools(dispatcher):
    provider = ScriptedProvider([ModelTurn("Read-only view completed.")])
    res = AgentOrchestrator(provider, dispatcher).run("Help", actor_role=Role.VIEWER)

    assert res.status == "ok"
    sent_tool_names = [s["function"]["name"] for s in provider.received_tools[0]]
    assert sent_tool_names == ["list_tasks"]


def test_user_service_bootstrap_admin_and_last_admin_protection(db_factory):
    with db_factory() as db:
        first = user_service.register_user(
            db, email="admin@example.com", full_name="First Admin", password="Password123!"
        )
        assert first["role"] == "admin"

        second = user_service.register_user(
            db, email="member@example.com", full_name="Second Member", password="Password123!"
        )
        assert second["role"] == "member"

        with pytest.raises(user_service.UserAlreadyExistsError):
            user_service.register_user(
                db, email="ADMIN@example.com", full_name="Duplicate", password="Password123!"
            )

        with pytest.raises(user_service.LastAdminProtectionError):
            user_service.update_user_role(db, user_id=first["id"], role="viewer")

        with pytest.raises(user_service.LastAdminProtectionError):
            user_service.update_user_role(db, user_id=first["id"], is_active=False)

        deactivated = user_service.update_user_role(db, user_id=second["id"], is_active=False)
        assert deactivated["is_active"] is False

        with pytest.raises(user_service.InvalidCredentialsError):
            user_service.authenticate_user(db, email="member@example.com", password="Password123!")


def test_seed_demo_users_is_idempotent_and_all_four_authenticate(db_factory):
    with db_factory() as db:
        first_run = user_service.seed_demo_users(db)
        assert first_run == 4
        second_run = user_service.seed_demo_users(db)
        assert second_run == 0

        for acct in user_service.DEMO_ACCOUNTS:
            user = user_service.authenticate_user(
                db, email=acct["email"], password=acct["password"]
            )
            assert user.role == acct["role"]
            assert user.is_active is True


def test_empty_auth_secret_env_generates_strong_fallback_and_rejects_blank_key():
    from app.core.config import Settings

    s = Settings(auth_secret_key="")
    assert len(s.auth_secret_key) >= 32

    s_ws = Settings(auth_secret_key="   ")
    assert len(s_ws.auth_secret_key) >= 32

    with pytest.raises(ValueError):
        create_access_token(subject=1, email="a@b.com", role="admin", secret_key="")

    with pytest.raises(InvalidTokenError):
        decode_access_token("a.b.c", secret_key="   ")


def test_whitespace_only_password_rejected(db_factory):
    with db_factory() as db:
        with pytest.raises(ValueError):
            user_service.register_user(
                db, email="ws@example.com", full_name="WS User", password="        "
            )
