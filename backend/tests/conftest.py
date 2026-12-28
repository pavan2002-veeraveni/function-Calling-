from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agent.dispatcher import ToolDispatcher
from app.db.models import Base


class ScriptedProvider:
    """Deterministic zero-network LLMProvider double for unit & integration tests."""

    def __init__(self, turns: list[Any]) -> None:
        self._turns = list(turns)
        self.calls = 0
        self.received_messages: list[list[dict[str, Any]]] = []
        self.received_tools: list[list[dict[str, Any]]] = []
        self.received_timeouts: list[float] = []

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], timeout: float):
        self.calls += 1
        self.received_messages.append([dict(m) for m in messages])
        self.received_tools.append(list(tools))
        self.received_timeouts.append(timeout)
        item = self._turns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def db_factory(tmp_path: Path):
    """File-backed temp SQLite session factory supporting multi-thread reads."""
    db_path = tmp_path / "test_tasks.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def dispatcher(db_factory):
    return ToolDispatcher(db_factory)
