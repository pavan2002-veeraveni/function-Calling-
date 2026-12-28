from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.agent.errors import make_tool_error, make_tool_success
from app.agent.schemas import CreateTaskArgs, ListTasksArgs, UpdateTaskArgs
from app.core.logging import TraceRecorder
from app.core.rbac import Role, TOOL_REQUIRED_PERMISSION, has_permission, parse_role
from app.services import tasks as task_service


@dataclass(frozen=True)
class ToolCallRequest:
    call_id: str
    name: str
    raw_arguments: str


@dataclass(frozen=True)
class ToolCallResult:
    call_id: str
    name: str
    payload: dict[str, Any]
    duration_ms: float


READ_ONLY_TOOLS = {"list_tasks"}


class ToolDispatcher:
    def __init__(self, db_factory: Callable[[], Session]) -> None:
        self._db_factory = db_factory
        self._registry: dict[str, tuple[type, Callable[..., Any]]] = {
            "create_task": (CreateTaskArgs, self._run_create_task),
            "list_tasks": (ListTasksArgs, self._run_list_tasks),
            "update_task": (UpdateTaskArgs, self._run_update_task),
        }

    def _run_create_task(self, args: CreateTaskArgs) -> Any:
        with self._db_factory() as db:
            return task_service.create_task(db, title=args.title, priority=args.priority)

    def _run_list_tasks(self, args: ListTasksArgs) -> Any:
        with self._db_factory() as db:
            return task_service.list_tasks(db, status=args.status)

    def _run_update_task(self, args: UpdateTaskArgs) -> Any:
        with self._db_factory() as db:
            return task_service.update_task(db, task_id=args.task_id, status=args.status)

    def dispatch_one(
        self,
        call: ToolCallRequest,
        trace: TraceRecorder,
        actor_role: str | Role = Role.ADMIN,
    ) -> ToolCallResult:
        start = time.perf_counter()
        role = parse_role(actor_role)
        if call.name not in self._registry:
            payload = make_tool_error(
                "unknown_tool",
                f"Tool '{call.name}' is not allowlisted.",
                recoverable=True,
            )
            return self._finish(call, payload, start, trace, role)

        required_perm = TOOL_REQUIRED_PERMISSION.get(call.name)
        if required_perm is not None and not has_permission(role, required_perm):
            payload = make_tool_error(
                "forbidden",
                f"Role '{role.value}' lacks permission '{required_perm.value}' to execute '{call.name}'.",
                recoverable=False,
            )
            return self._finish(call, payload, start, trace, role)

        try:
            parsed = json.loads(call.raw_arguments)
            if not isinstance(parsed, dict):
                raise ValueError("Arguments must be a JSON object.")
        except Exception:
            payload = make_tool_error(
                "malformed_json",
                "Tool arguments could not be parsed as a valid JSON object.",
                recoverable=True,
            )
            return self._finish(call, payload, start, trace, role)

        schema_cls, handler = self._registry[call.name]
        try:
            validated = schema_cls.model_validate(parsed)
        except ValidationError:
            payload = make_tool_error(
                "invalid_arguments",
                f"Arguments for '{call.name}' failed schema validation.",
                recoverable=True,
            )
            return self._finish(call, payload, start, trace, role)

        try:
            result = handler(validated)
            payload = make_tool_success(result)
        except task_service.TaskNotFoundError as exc:
            payload = make_tool_error("not_found", str(exc), recoverable=True)
        except task_service.DomainValidationError as exc:
            payload = make_tool_error("invalid_arguments", str(exc), recoverable=True)
        except Exception:
            payload = make_tool_error(
                "tool_execution_error",
                f"Tool '{call.name}' failed due to an internal execution error.",
                recoverable=True,
            )

        return self._finish(call, payload, start, trace, role)

    def dispatch_batch(
        self,
        calls: list[ToolCallRequest],
        trace: TraceRecorder,
        actor_role: str | Role = Role.ADMIN,
    ) -> list[ToolCallResult]:
        if len(calls) > 1 and all(c.name in READ_ONLY_TOOLS for c in calls):
            with ThreadPoolExecutor(max_workers=min(len(calls), 4)) as pool:
                futures = [pool.submit(self.dispatch_one, c, trace, actor_role) for c in calls]
                return [f.result() for f in futures]
        return [self.dispatch_one(c, trace, actor_role) for c in calls]

    def _finish(
        self,
        call: ToolCallRequest,
        payload: dict[str, Any],
        start: float,
        trace: TraceRecorder,
        role: Role,
    ) -> ToolCallResult:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        trace.record(
            "tool_call",
            call_id=call.call_id,
            tool_name=call.name,
            actor_role=role.value,
            ok=payload["ok"],
            error_code=None if payload["ok"] else payload["error"]["code"],
            duration_ms=duration_ms,
        )
        return ToolCallResult(call_id=call.call_id, name=call.name, payload=payload, duration_ms=duration_ms)
