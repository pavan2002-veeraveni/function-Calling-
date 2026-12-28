"""Task 1 — Strict JSON Schema & Pydantic argument contract tests."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.agent.schemas import CreateTaskArgs, ListTasksArgs, TOOL_SCHEMAS, UpdateTaskArgs


def test_task1_defines_three_strict_schemas_with_required_and_enums():
    expected = {
        "create_task": {
            "required": {"title", "priority"},
            "enums": {"priority": {"low", "normal", "high"}},
        },
        "list_tasks": {
            "required": {"status"},
            "enums": {"status": {"open", "completed", "all"}},
        },
        "update_task": {
            "required": {"task_id", "status"},
            "enums": {"status": {"open", "completed"}},
        },
    }
    assert len(TOOL_SCHEMAS) == 3
    assert {entry["function"]["name"] for entry in TOOL_SCHEMAS} == set(expected)

    for entry in TOOL_SCHEMAS:
        assert entry["type"] == "function"
        fn = entry["function"]
        spec = expected[fn["name"]]
        params = fn["parameters"]

        assert fn["description"].strip()
        assert fn["strict"] is True
        assert params["type"] == "object"
        assert params["additionalProperties"] is False
        assert set(params["required"]) == spec["required"]

        for field, allowed in spec["enums"].items():
            assert params["properties"][field]["type"] == "string"
            assert set(params["properties"][field]["enum"]) == allowed


def test_task1_schema_property_constraints():
    by_name = {entry["function"]["name"]: entry["function"]["parameters"]["properties"] for entry in TOOL_SCHEMAS}

    assert by_name["create_task"]["title"]["minLength"] == 1
    assert by_name["create_task"]["title"]["maxLength"] == 200
    assert by_name["update_task"]["task_id"]["type"] == "integer"
    assert by_name["update_task"]["task_id"]["minimum"] == 1


def test_task1_pydantic_models_accept_valid_inputs():
    created = CreateTaskArgs.model_validate({"title": "Write tests", "priority": "high"})
    assert created.title == "Write tests"
    assert created.priority == "high"

    assert ListTasksArgs.model_validate({}).status == "all"
    assert ListTasksArgs.model_validate({"status": "open"}).status == "open"

    updated = UpdateTaskArgs.model_validate({"task_id": 1, "status": "completed"})
    assert updated.task_id == 1
    assert updated.status == "completed"


@pytest.mark.parametrize(
    ("model_cls", "bad_payload"),
    [
        (CreateTaskArgs, {"title": "Bad priority", "priority": "critical"}),
        (CreateTaskArgs, {"title": "", "priority": "low"}),
        (CreateTaskArgs, {"title": "x" * 201, "priority": "normal"}),
        (CreateTaskArgs, {"title": "Missing priority"}),
        (CreateTaskArgs, {"title": "Extra", "priority": "low", "unexpected": True}),
        (ListTasksArgs, {"status": "archived"}),
        (ListTasksArgs, {"status": "open", "extra": 1}),
        (UpdateTaskArgs, {"task_id": 0, "status": "completed"}),
        (UpdateTaskArgs, {"task_id": -3, "status": "open"}),
        (UpdateTaskArgs, {"task_id": 1, "status": "done"}),
        (UpdateTaskArgs, {"task_id": 1, "status": "completed", "force": True}),
    ],
)
def test_task1_pydantic_models_reject_invalid_inputs(model_cls, bad_payload):
    with pytest.raises(ValidationError):
        model_cls.model_validate(bad_payload)
