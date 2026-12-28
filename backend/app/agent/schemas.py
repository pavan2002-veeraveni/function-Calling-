from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from app.core.rbac import Role, allowed_tool_names


class CreateTaskArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["low", "normal", "high"]


class ListTasksArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "completed", "all"] = "all"


class UpdateTaskArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: int = Field(ge=1)
    status: Literal["open", "completed"]


TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "Create a new task with a title and priority.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "priority": {"type": "string", "enum": ["low", "normal", "high"]},
                },
                "required": ["title", "priority"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List existing tasks filtered by status.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["open", "completed", "all"]},
                },
                "required": ["status"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_task",
            "description": "Update the status of an existing task by its numeric ID.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "minimum": 1},
                    "status": {"type": "string", "enum": ["open", "completed"]},
                },
                "required": ["task_id", "status"],
                "additionalProperties": False,
            },
        },
    },
]


def get_tool_schemas_for_role(role: str | Role) -> list[dict]:
    """Return strict JSON Schemas filtered to tools permitted for the given RBAC role."""
    permitted = set(allowed_tool_names(role))
    return [schema for schema in TOOL_SCHEMAS if schema["function"]["name"] in permitted]
