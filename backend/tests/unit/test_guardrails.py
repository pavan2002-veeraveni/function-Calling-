"""Guardrails, secret hygiene, and OpenAIProvider adapter unit tests."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.agent.loop import AgentOrchestrator
from app.agent.provider import (
    ModelTurn,
    OpenAIProvider,
    ProviderTimeoutError,
    TransientProviderError,
)
from app.core.logging import TraceRecorder, redact_text
from tests.conftest import ScriptedProvider


@pytest.mark.parametrize("bad_input", ["", "   \n\t  ", "A" * 21])
def test_guardrail_input_budget_rejects_empty_and_oversized(dispatcher, bad_input):
    provider = ScriptedProvider([])
    res = AgentOrchestrator(provider, dispatcher, max_input_chars=20).run(bad_input)

    assert res.status == "budget_rejected"
    assert provider.calls == 0
    assert res.tool_activity == []


@pytest.mark.parametrize("bad_output", [None, "", "   ", "B" * 25])
def test_guardrail_output_quarantines_empty_and_oversized(dispatcher, bad_output):
    provider = ScriptedProvider([ModelTurn(bad_output)])
    res = AgentOrchestrator(provider, dispatcher, max_output_chars=20).run("Hello")

    assert res.status == "quarantined"
    assert bad_output not in res.answer if bad_output and bad_output.strip() else True


def test_guardrail_timeout_returns_timeout_without_retry(dispatcher):
    provider = ScriptedProvider([ProviderTimeoutError("timed out")])
    res = AgentOrchestrator(provider, dispatcher, max_retries=3, timeout_seconds=5.0).run("Hello")

    assert res.status == "timeout"
    assert provider.calls == 1
    assert provider.received_timeouts == [5.0]


def test_guardrail_retry_recovers_with_exponential_backoff(dispatcher, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("app.agent.loop.time.sleep", sleeps.append)

    provider = ScriptedProvider([
        TransientProviderError("429"),
        TransientProviderError("503"),
        ModelTurn("Recovered on attempt 3."),
    ])
    res = AgentOrchestrator(provider, dispatcher, max_retries=3).run("Hello")

    assert res.status == "ok"
    assert provider.calls == 3
    assert sleeps == [0.5, 1.0]


def test_guardrail_retry_exhausted_returns_provider_error(dispatcher, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("app.agent.loop.time.sleep", sleeps.append)

    provider = ScriptedProvider([
        TransientProviderError("429"),
        TransientProviderError("500"),
        TransientProviderError("502"),
    ])
    res = AgentOrchestrator(provider, dispatcher, max_retries=3).run("Hello")

    assert res.status == "provider_error"
    assert provider.calls == 3
    assert sleeps == [0.5, 1.0]


def test_guardrail_secret_redaction_in_trace_recorder():
    trace = TraceRecorder("redact-test")
    trace.record("error", detail="leaked sk-1234567890abcdef and Bearer eyJhbGciOiJIUzI1NiJ9.abc")

    detail = trace.events[0]["detail"]
    assert "sk-" not in detail
    assert "eyJhbGci" not in detail
    assert detail.count("[REDACTED]") == 2
    assert redact_text("key=sk-abcdefghijklmnop") == "key=[REDACTED]"


def test_openai_provider_maps_tool_calls_and_errors(monkeypatch):
    fake_client = MagicMock()
    monkeypatch.setattr("app.agent.provider.OpenAI", lambda **_: fake_client)
    provider = OpenAIProvider(api_key="test-placeholder", model="gpt-4o-mini")

    fake_tc = SimpleNamespace(
        id="tc_1",
        function=SimpleNamespace(name="list_tasks", arguments='{"status":"open"}'),
    )
    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[fake_tc]))]
    )
    fake_client.chat.completions.create.return_value = fake_resp

    turn = provider.complete([], [], timeout=10.0)
    assert len(turn.tool_calls) == 1
    assert turn.tool_calls[0].call_id == "tc_1"
    assert turn.tool_calls[0].name == "list_tasks"

    fake_client.chat.completions.create.side_effect = TimeoutError("hung")
    with pytest.raises(ProviderTimeoutError):
        provider.complete([], [], timeout=1.0)

    class HttpError(Exception):
        def __init__(self, status_code: int):
            self.status_code = status_code

    fake_client.chat.completions.create.side_effect = HttpError(429)
    with pytest.raises(TransientProviderError):
        provider.complete([], [], timeout=1.0)

    fake_client.chat.completions.create.side_effect = HttpError(400)
    with pytest.raises(HttpError):
        provider.complete([], [], timeout=1.0)
