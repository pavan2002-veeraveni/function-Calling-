from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from app.agent.dispatcher import ToolDispatcher
from app.agent.provider import LLMProvider, ProviderTimeoutError, TransientProviderError
from app.agent.schemas import get_tool_schemas_for_role
from app.core.config import settings
from app.core.logging import TraceRecorder
from app.core.rbac import Role, parse_role


@dataclass
class AgentResponse:
    trace_id: str
    answer: str
    tool_activity: list[dict[str, Any]]
    status: str


class AgentOrchestrator:
    def __init__(
        self,
        provider: LLMProvider,
        dispatcher: ToolDispatcher,
        max_hops: int = settings.agent_max_hops,
        timeout_seconds: float = settings.agent_timeout_seconds,
        max_retries: int = settings.agent_max_retries,
        max_input_chars: int = settings.agent_max_input_chars,
        max_output_chars: int = settings.agent_max_output_chars,
    ) -> None:
        self.provider = provider
        self.dispatcher = dispatcher
        self.max_hops = max_hops
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.max_input_chars = max_input_chars
        self.max_output_chars = max_output_chars

    def run(
        self,
        user_message: str,
        save_trace: bool = False,
        trace_filename: str | None = None,
        actor_role: str | Role = Role.ADMIN,
    ) -> AgentResponse:
        trace_id = uuid.uuid4().hex[:12]
        trace = TraceRecorder(trace_id)
        activity: list[dict[str, Any]] = []
        role = parse_role(actor_role)
        tools = get_tool_schemas_for_role(role)

        if not user_message.strip() or len(user_message) > self.max_input_chars:
            trace.record("budget_rejected", reason="input_budget_exceeded", actor_role=role.value, input_chars=len(user_message))
            if save_trace:
                trace.save(filename=trace_filename)
            return AgentResponse(
                trace_id=trace_id,
                answer="Request rejected: input must be non-empty and within the character budget.",
                tool_activity=[],
                status="budget_rejected",
            )

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are a Task Assistant. Use the provided tools to create, list, or update tasks. "
                    "If a tool returns a recoverable error, correct your arguments or inform the user clearly."
                ),
            },
            {"role": "user", "content": user_message},
        ]

        for hop in range(1, self.max_hops + 1):
            turn, err_status = self._call_with_retry(messages, tools, trace, hop, role)
            if err_status is not None or turn is None:
                if save_trace:
                    trace.save(filename=trace_filename)
                return AgentResponse(
                    trace_id=trace_id,
                    answer="The assistant could not complete your request right now. Please try again.",
                    tool_activity=activity,
                    status=err_status or "provider_error",
                )

            if not turn.tool_calls:
                validated, ok = self._validate_final_output(turn.content, trace)
                if save_trace:
                    trace.save(filename=trace_filename)
                return AgentResponse(
                    trace_id=trace_id,
                    answer=validated,
                    tool_activity=activity,
                    status="ok" if ok else "quarantined",
                )

            messages.append({
                "role": "assistant",
                "content": turn.content,
                "tool_calls": [
                    {
                        "id": tc.call_id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": tc.raw_arguments},
                    }
                    for tc in turn.tool_calls
                ],
            })

            results = self.dispatcher.dispatch_batch(turn.tool_calls, trace, actor_role=role)
            for res in results:
                activity.append({
                    "call_id": res.call_id,
                    "tool": res.name,
                    "ok": res.payload["ok"],
                    "error_code": None if res.payload["ok"] else res.payload["error"]["code"],
                    "duration_ms": res.duration_ms,
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": res.call_id,
                    "content": json.dumps(res.payload),
                })

        trace.record("hop_limit_reached", max_hops=self.max_hops)
        if save_trace:
            trace.save(filename=trace_filename)
        return AgentResponse(
            trace_id=trace_id,
            answer="Stopped because the maximum tool-calling step limit was reached.",
            tool_activity=activity,
            status="hop_limit",
        )

    def _call_with_retry(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        trace: TraceRecorder,
        hop: int,
        role: Role,
    ):
        for attempt in range(1, self.max_retries + 1):
            start = time.perf_counter()
            try:
                turn = self.provider.complete(messages, tools, timeout=self.timeout_seconds)
                trace.record(
                    "model_call",
                    hop=hop,
                    attempt=attempt,
                    actor_role=role.value,
                    tool_call_count=len(turn.tool_calls),
                    duration_ms=round((time.perf_counter() - start) * 1000, 2),
                )
                return turn, None
            except ProviderTimeoutError:
                trace.record("timeout", hop=hop, attempt=attempt, timeout_seconds=self.timeout_seconds)
                return None, "timeout"
            except TransientProviderError as exc:
                backoff = min(0.5 * (2 ** (attempt - 1)), 4.0)
                trace.record("retry", hop=hop, attempt=attempt, backoff_seconds=backoff, reason=str(exc))
                if attempt == self.max_retries:
                    return None, "provider_error"
                time.sleep(backoff)
            except Exception:
                trace.record("provider_error", hop=hop, attempt=attempt)
                return None, "provider_error"
        return None, "provider_error"

    def _validate_final_output(self, content: str | None, trace: TraceRecorder) -> tuple[str, bool]:
        if not content or not content.strip():
            trace.record("output_quarantined", reason="empty_output")
            return "The assistant returned an empty response. Please try again.", False
        if len(content) > self.max_output_chars:
            trace.record("output_quarantined", reason="output_budget_exceeded", output_chars=len(content))
            return "The assistant response exceeded the safe output length limit.", False
        return content.strip(), True
