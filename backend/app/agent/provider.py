from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol
from openai import OpenAI
from app.agent.dispatcher import ToolCallRequest


class TransientProviderError(RuntimeError):
    pass


class ProviderTimeoutError(TimeoutError):
    pass


@dataclass
class ModelTurn:
    content: str | None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)


class LLMProvider(Protocol):
    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout: float) -> ModelTurn:
        ...


class OpenAIProvider:
    def __init__(self, api_key: str, model: str, base_url: str | None = None) -> None:
        self._client = OpenAI(api_key=api_key, base_url=base_url or None)
        self._model = model

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout: float) -> ModelTurn:
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                tools=tools,
                timeout=timeout,
            )
        except TimeoutError as exc:
            raise ProviderTimeoutError("Provider request timed out.") from exc
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if status in {429, 500, 502, 503, 504}:
                raise TransientProviderError(f"Transient provider status {status}") from exc
            raise

        msg = resp.choices[0].message
        calls = [
            ToolCallRequest(
                call_id=tc.id,
                name=tc.function.name,
                raw_arguments=tc.function.arguments or "{}",
            )
            for tc in (msg.tool_calls or [])
        ]
        return ModelTurn(content=msg.content, tool_calls=calls)
