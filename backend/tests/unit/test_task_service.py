"""Domain service unit tests for app.services.tasks."""
from __future__ import annotations

import pytest

from app.services import tasks as task_service


def test_create_list_and_update_task_lifecycle(db_factory):
    with db_factory() as db:
        t1 = task_service.create_task(db, title="  Trimmed task  ")
        assert t1["title"] == "Trimmed task"
        assert t1["priority"] == "normal"
        assert t1["status"] == "open"

        t2 = task_service.create_task(db, title="Urgent item", priority="high")
        assert [t["id"] for t in task_service.list_tasks(db, "all")] == [t1["id"], t2["id"]]

        updated = task_service.update_task(db, t1["id"], "completed")
        assert updated["status"] == "completed"
        assert [t["id"] for t in task_service.list_tasks(db, "open")] == [t2["id"]]
        assert [t["id"] for t in task_service.list_tasks(db, "completed")] == [t1["id"]]


def test_domain_validation_and_not_found_errors(db_factory):
    with db_factory() as db:
        with pytest.raises(task_service.DomainValidationError):
            task_service.create_task(db, title="   ", priority="low")
        with pytest.raises(task_service.DomainValidationError):
            task_service.create_task(db, title="Valid", priority="invalid")
        with pytest.raises(task_service.DomainValidationError):
            task_service.list_tasks(db, status="archived")
        with pytest.raises(task_service.DomainValidationError):
            task_service.update_task(db, task_id=1, status="paused")
        with pytest.raises(task_service.TaskNotFoundError):
            task_service.update_task(db, task_id=999, status="completed")
