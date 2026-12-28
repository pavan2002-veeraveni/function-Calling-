"""Task 2 — Multi-hop dispatch loop, message formatting, and tracing tests."""
from __future__ import annotations

import json
from pathlib import Path

from app.agent.dispatcher import ToolCallRequest
from app.agent.loop import AgentOrchestrator
from app.agent.provider import ModelTurn
from app.agent.schemas import TOOL_SCHEMAS
from app.services import tasks as task_service
from tests.conftest import ScriptedProvider


def test_task2_single_tool_call_loop_persists_and_matches_call_id(db_factory, dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("c1", "create_task", '{"title": "Ship Topic 4", "priority": "high"}')]),
        ModelTurn("Created task 'Ship Topic 4' with high priority."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Create a high priority task to Ship Topic 4")

    assert res.status == "ok"
    assert provider.calls == 2
    assert provider.received_tools[0] == TOOL_SCHEMAS
    assert res.tool_activity[0]["call_id"] == "c1"
    assert res.tool_activity[0]["ok"] is True
    assert "Ship Topic 4" in res.answer

    tool_msgs = [m for m in provider.received_messages[1] if m.get("role") == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0]["tool_call_id"] == "c1"
    assert json.loads(tool_msgs[0]["content"])["ok"] is True

    with db_factory() as db:
        rows = task_service.list_tasks(db, status="all")
    assert len(rows) == 1
    assert rows[0]["title"] == "Ship Topic 4"
    assert rows[0]["priority"] == "high"


def test_task2_multi_hop_loop_executes_create_then_list(dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("hop1_create", "create_task", '{"title": "Demo", "priority": "normal"}')]),
        ModelTurn(None, [ToolCallRequest("hop2_list", "list_tasks", '{"status": "open"}')]),
        ModelTurn("Created 'Demo' and confirmed it is open."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Create Demo and verify open list")

    assert res.status == "ok"
    assert provider.calls == 3
    assert [a["call_id"] for a in res.tool_activity] == ["hop1_create", "hop2_list"]

    third_turn_tools = [m for m in provider.received_messages[2] if m.get("role") == "tool"]
    assert len(third_turn_tools) == 2
    listed_payload = json.loads(third_turn_tools[1]["content"])
    assert listed_payload["ok"] is True
    assert len(listed_payload["data"]) == 1
    assert listed_payload["data"][0]["title"] == "Demo"


def test_task2_direct_response_without_tool_calls(dispatcher):
    provider = ScriptedProvider([ModelTurn("I can help you manage tasks.")])
    res = AgentOrchestrator(provider, dispatcher).run("What can you do?")

    assert res.status == "ok"
    assert provider.calls == 1
    assert res.tool_activity == []
    assert res.answer == "I can help you manage tasks."


def test_task2_non_retryable_provider_failure_returns_safe_status(dispatcher):
    provider = ScriptedProvider([RuntimeError("fatal provider crash")])
    res = AgentOrchestrator(provider, dispatcher).run("Create a task")

    assert res.status == "provider_error"
    assert "Traceback" not in res.answer
    assert "fatal provider crash" not in res.answer


def test_task2_hop_limit_stops_runaway_loop(dispatcher):
    loop_turns = [
        ModelTurn(None, [ToolCallRequest(f"c{i}", "list_tasks", '{"status": "all"}')])
        for i in range(4)
    ]
    provider = ScriptedProvider(loop_turns)
    res = AgentOrchestrator(provider, dispatcher, max_hops=2).run("Loop forever")

    assert res.status == "hop_limit"
    assert provider.calls == 2
    assert "step limit" in res.answer.lower()


def test_task2_saves_valid_structured_json_trace(dispatcher, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "app.core.logging.TraceRecorder.save",
        lambda self, directory=None, filename=None: _save_to(self, tmp_path, filename),
    )
    provider = ScriptedProvider([
        ModelTurn(None, [ToolCallRequest("t1", "list_tasks", '{"status": "all"}')]),
        ModelTurn("No tasks found."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("List tasks", save_trace=True)

    trace_path = tmp_path / f"trace_{res.trace_id}.json"
    assert trace_path.exists()
    data = json.loads(trace_path.read_text(encoding="utf-8"))
    assert data["trace_id"] == res.trace_id
    event_types = [e["event"] for e in data["events"]]
    assert event_types == ["model_call", "tool_call", "model_call"]
    assert all("timestamp" in e and e["trace_id"] == res.trace_id for e in data["events"])


def _save_to(recorder, out_dir: Path, filename: str | None) -> Path:
    path = out_dir / (filename or f"trace_{recorder.trace_id}.json")
    path.write_text(
        json.dumps({"trace_id": recorder.trace_id, "events": recorder.events}, indent=2),
        encoding="utf-8",
    )
    return path
