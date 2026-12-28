"""Task 3 — Parallel read-only tool call execution & ordering tests."""
from __future__ import annotations

import json
import threading
import time

from app.agent.dispatcher import ToolCallRequest
from app.agent.loop import AgentOrchestrator
from app.agent.provider import ModelTurn
from app.agent.schemas import ListTasksArgs
from app.services import tasks as task_service
from tests.conftest import ScriptedProvider


def test_task3_read_only_calls_execute_concurrently(dispatcher):
    barrier = threading.Barrier(2, timeout=2.0)

    def synchronized_read(_args):
        # Raises BrokenBarrierError if executed sequentially.
        barrier.wait()
        return []

    dispatcher._registry["list_tasks"] = (ListTasksArgs, synchronized_read)
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("read_open", "list_tasks", '{"status": "open"}'),
            ToolCallRequest("read_done", "list_tasks", '{"status": "completed"}'),
        ]),
        ModelTurn("Checked open and completed tasks in parallel."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Check both lists")

    assert res.status == "ok"
    assert [a["call_id"] for a in res.tool_activity] == ["read_open", "read_done"]
    assert all(a["ok"] for a in res.tool_activity)


def test_task3_parallel_results_preserve_original_call_id_order(dispatcher):
    def staggered_read(args: ListTasksArgs):
        if args.status == "open":
            time.sleep(0.06)
        else:
            time.sleep(0.01)
        return [{"status": args.status}]

    dispatcher._registry["list_tasks"] = (ListTasksArgs, staggered_read)
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("slow_first", "list_tasks", '{"status": "open"}'),
            ToolCallRequest("fast_second", "list_tasks", '{"status": "completed"}'),
        ]),
        ModelTurn("Ordered correctly."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Staggered parallel reads")

    assert res.status == "ok"
    assert [a["call_id"] for a in res.tool_activity] == ["slow_first", "fast_second"]

    tool_msgs = [m for m in provider.received_messages[1] if m.get("role") == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["slow_first", "fast_second"]
    assert json.loads(tool_msgs[0]["content"])["data"][0]["status"] == "open"
    assert json.loads(tool_msgs[1]["content"])["data"][0]["status"] == "completed"


def test_task3_parallel_partial_failure_is_isolated(dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("p_ok", "list_tasks", '{"status": "open"}'),
            ToolCallRequest("p_bad", "list_tasks", '{"status": "invalid_status"}'),
        ]),
        ModelTurn("Handled partial failure in parallel batch."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Parallel batch with one invalid arg")

    assert res.status == "ok"
    assert [a["call_id"] for a in res.tool_activity] == ["p_ok", "p_bad"]
    assert res.tool_activity[0]["ok"] is True
    assert res.tool_activity[1]["ok"] is False
    assert res.tool_activity[1]["error_code"] == "invalid_arguments"


def test_task3_mixed_write_and_read_batch_runs_sequentially(db_factory, dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("w1", "create_task", '{"title": "Visible immediately", "priority": "high"}'),
            ToolCallRequest("r1", "list_tasks", '{"status": "open"}'),
        ]),
        ModelTurn("Created task and saw it in the list."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Create and list")

    assert res.status == "ok"
    tool_msgs = [m for m in provider.received_messages[1] if m.get("role") == "tool"]
    assert json.loads(tool_msgs[0]["content"])["ok"] is True
    listed = json.loads(tool_msgs[1]["content"])
    assert listed["ok"] is True
    assert any(t["title"] == "Visible immediately" for t in listed["data"])

    with db_factory() as db:
        assert len(task_service.list_tasks(db)) == 1


def test_task3_multiple_write_calls_all_persist(db_factory, dispatcher):
    provider = ScriptedProvider([
        ModelTurn(None, [
            ToolCallRequest("w1", "create_task", '{"title": "Task A", "priority": "low"}'),
            ToolCallRequest("w2", "create_task", '{"title": "Task B", "priority": "high"}'),
        ]),
        ModelTurn("Created both Task A and Task B."),
    ])
    res = AgentOrchestrator(provider, dispatcher).run("Create two tasks")

    assert res.status == "ok"
    assert [a["call_id"] for a in res.tool_activity] == ["w1", "w2"]
    assert all(a["ok"] for a in res.tool_activity)
    with db_factory() as db:
        titles = [t["title"] for t in task_service.list_tasks(db)]
    assert titles == ["Task A", "Task B"]
