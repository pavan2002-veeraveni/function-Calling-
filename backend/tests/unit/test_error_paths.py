"""Task 4 — Structured recoverable error paths & self-correction tests."""
from __future__ import annotations

import json

import pytest

from app.agent.dispatcher import ToolCallRequest
from app.agent.loop import AgentOrchestrator
from app.agent.provider import ModelTurn
from app.agent.schemas import ListTasksArgs
from app.core.logging import TraceRecorder
from tests.conftest import ScriptedProvider


def test_task4_all_standard_error_paths_return_recoverable_envelopes(dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("e1", "delete_all_tasks", "{}"),
            ToolCallRequest("e2", "create_task", "{bad json"),
            ToolCallRequest("e3", "create_task", '{"title": "X", "priority": "urgent"}'),
            ToolCallRequest("e4", "update_task", '{"task_id": 999, "status": "completed"}'),
        ]),
        ModelTurn("Recovered from all tool errors cleanly."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Trigger all error paths")

    assert res.status == "ok"
    assert [a["error_code"] for a in res.tool_activity] == [
        "unknown_tool",
        "malformed_json",
        "invalid_arguments",
        "not_found",
    ]
    tool_msgs = [m for m in provider.received_messages[1] if m.get("role") == "tool"]
    assert len(tool_msgs) == 4
    for msg in tool_msgs:
        payload = json.loads(msg["content"])
        assert payload["ok"] is False
        assert payload["error"]["recoverable"] is True
        assert "Traceback" not in msg["content"]


@pytest.mark.parametrize("raw_args", ["[]", '"just a string"', "123", "null"])
def test_task4_non_object_json_arguments_rejected(dispatcher, raw_args):
    trace = TraceRecorder("non-obj")
    result = dispatcher.dispatch_one(ToolCallRequest("e_obj", "list_tasks", raw_args), trace)

    assert result.payload["ok"] is False
    assert result.payload["error"]["code"] == "malformed_json"
    assert result.payload["error"]["recoverable"] is True


def test_task4_whitespace_title_triggers_domain_validation_error(dispatcher):
    trace = TraceRecorder("ws-title")
    result = dispatcher.dispatch_one(
        ToolCallRequest("e_ws", "create_task", '{"title": "   ", "priority": "low"}'),
        trace,
    )
    assert result.payload["ok"] is False
    assert result.payload["error"]["code"] == "invalid_arguments"
    assert result.payload["error"]["recoverable"] is True


def test_task4_tool_exception_is_sanitized_without_traceback_or_secret(dispatcher):
    def exploding_handler(_args):
        raise RuntimeError("simulated deadlock token=sk-fake1234567890")

    dispatcher._registry["list_tasks"] = (ListTasksArgs, exploding_handler)
    trace = TraceRecorder("exc-test")
    result = dispatcher.dispatch_one(
        ToolCallRequest("e_exc", "list_tasks", '{"status": "all"}'),
        trace,
    )
    serialized = json.dumps(result.payload)
    assert result.payload["ok"] is False
    assert result.payload["error"]["code"] == "tool_execution_error"
    assert result.payload["error"]["recoverable"] is True
    assert "Traceback" not in serialized
    assert "deadlock" not in serialized
    assert "sk-" not in serialized


def test_task4_model_self_corrects_after_recoverable_error(dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("attempt1", "create_task", '{"title": "Fix bug", "priority": "urgent"}')]),
        ModelTurn(None, [ToolCallRequest("attempt2", "create_task", '{"title": "Fix bug", "priority": "high"}')]),
        ModelTurn("Corrected priority to high and created 'Fix bug'."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Create urgent task Fix bug")

    assert res.status == "ok"
    assert provider.calls == 3
    assert res.tool_activity[0]["ok"] is False
    assert res.tool_activity[0]["error_code"] == "invalid_arguments"
    assert res.tool_activity[1]["ok"] is True
    assert res.tool_activity[1]["error_code"] is None
