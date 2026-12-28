from __future__ import annotations
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import Task

VALID_PRIORITIES = {"low", "normal", "high"}
VALID_STATUSES = {"open", "completed"}


class TaskNotFoundError(LookupError):
    pass


class DomainValidationError(ValueError):
    pass


def serialize_task(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "priority": task.priority,
        "status": task.status,
    }


def create_task(db: Session, title: str, priority: str = "normal") -> dict:
    clean_title = title.strip()
    if not clean_title or len(clean_title) > 200:
        raise DomainValidationError("Task title must be between 1 and 200 characters.")
    if priority not in VALID_PRIORITIES:
        raise DomainValidationError(f"Priority must be one of: {sorted(VALID_PRIORITIES)}.")

    task = Task(title=clean_title, priority=priority, status="open")
    db.add(task)
    db.commit()
    db.refresh(task)
    return serialize_task(task)


def list_tasks(db: Session, status: str = "all") -> list[dict]:
    if status not in {"open", "completed", "all"}:
        raise DomainValidationError("Status filter must be 'open', 'completed', or 'all'.")
    stmt = select(Task).order_by(Task.id.asc())
    if status != "all":
        stmt = stmt.where(Task.status == status)
    return [serialize_task(t) for t in db.scalars(stmt).all()]


def update_task(db: Session, task_id: int, status: str) -> dict:
    if status not in VALID_STATUSES:
        raise DomainValidationError("Status must be 'open' or 'completed'.")
    task = db.get(Task, task_id)
    if task is None:
        raise TaskNotFoundError(f"Task {task_id} does not exist.")
    task.status = status
    db.commit()
    db.refresh(task)
    return serialize_task(task)


def delete_task(db: Session, task_id: int) -> dict:
    task = db.get(Task, task_id)
    if task is None:
        raise TaskNotFoundError(f"Task {task_id} does not exist.")
    data = serialize_task(task)
    db.delete(task)
    db.commit()
    return data
