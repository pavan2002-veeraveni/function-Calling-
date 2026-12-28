"""Single-command deterministic runner for Topic 4 Tasks 1-4 & trace generation."""
from pathlib import Path
import tempfile

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.agent.dispatcher import ToolCallRequest, ToolDispatcher
from app.agent.loop import AgentOrchestrator
from app.agent.provider import ModelTurn
from app.agent.schemas import TOOL_SCHEMAS
from app.db.models import Base


class ScriptedProvider:
    def __init__(self, turns):
        self._turns = list(turns)

    def complete(self, messages, tools, timeout):
        return self._turns.pop(0)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "cli_demo.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        try:
            Base.metadata.create_all(bind=engine)
            db_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            dispatcher = ToolDispatcher(db_factory)

            print("=== Task 1: Strict Schemas ===")
            for schema in TOOL_SCHEMAS:
                fn = schema["function"]
                params = fn["parameters"]
                print(
                    f"- {fn['name']} (strict={fn['strict']}, "
                    f"required={params['required']}, "
                    f"additionalProperties={params['additionalProperties']})"
                )

            print("\n=== Task 2: Dispatch Loop ===")
            p2 = ScriptedProvider([
                ModelTurn(None, [ToolCallRequest("call_1", "create_task", '{"title": "Prepare Topic 4 demo", "priority": "high"}')]),
                ModelTurn("Created high-priority task: Prepare Topic 4 demo."),
            ])
            r2 = AgentOrchestrator(p2, dispatcher).run("Create a high priority task", save_trace=True, trace_filename="trace_01_success_loop.json")
            print(r2)

            print("\n=== Task 3: Parallel Tool Calls ===")
            p3 = ScriptedProvider([
                ModelTurn(None, [
                    ToolCallRequest("call_open", "list_tasks", '{"status": "open"}'),
                    ToolCallRequest("call_done", "list_tasks", '{"status": "completed"}'),
                ]),
                ModelTurn("Listed both open and completed tasks in parallel."),
            ])
            r3 = AgentOrchestrator(p3, dispatcher).run("List open and completed tasks", save_trace=True, trace_filename="trace_02_parallel_calls.json")
            print(r3)

            print("\n=== Task 4: Structured Recoverable Error Paths ===")
            p4 = ScriptedProvider([
                ModelTurn(None, [
                    ToolCallRequest("err_1", "drop_database", "{}"),
                    ToolCallRequest("err_2", "create_task", "{malformed"),
                    ToolCallRequest("err_3", "create_task", '{"title": "Bad", "priority": "critical"}'),
                    ToolCallRequest("err_4", "update_task", '{"task_id": 999, "status": "completed"}'),
                ]),
                ModelTurn("Handled all 4 recoverable errors without crashing."),
            ])
            r4 = AgentOrchestrator(p4, dispatcher).run("Trigger error recovery", save_trace=True, trace_filename="trace_03_error_recovery.json")
            print(r4)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
