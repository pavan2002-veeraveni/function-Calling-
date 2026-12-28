"""Role-Based Access Control (RBAC) definitions, permissions, and tool mappings."""
from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    MEMBER = "member"
    VIEWER = "viewer"


class Permission(str, Enum):
    TASKS_READ = "tasks:read"
    TASKS_CREATE = "tasks:create"
    TASKS_UPDATE = "tasks:update"
    TASKS_DELETE = "tasks:delete"
    AGENT_CHAT = "agent:chat"
    TRACES_READ = "traces:read"
    USERS_MANAGE = "users:manage"


ROLE_DESCRIPTIONS: dict[Role, str] = {
    Role.ADMIN: "Full access to tasks, AI assistant, execution traces, and user/role management.",
    Role.MANAGER: "Full task CRUD (including delete), AI assistant, and execution trace inspection.",
    Role.MEMBER: "Can view, create, and update tasks and run the AI assistant.",
    Role.VIEWER: "Read-only access to view tasks; mutations and AI assistant are disabled.",
}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.MANAGER: frozenset({
        Permission.TASKS_READ,
        Permission.TASKS_CREATE,
        Permission.TASKS_UPDATE,
        Permission.TASKS_DELETE,
        Permission.AGENT_CHAT,
        Permission.TRACES_READ,
    }),
    Role.MEMBER: frozenset({
        Permission.TASKS_READ,
        Permission.TASKS_CREATE,
        Permission.TASKS_UPDATE,
        Permission.AGENT_CHAT,
    }),
    Role.VIEWER: frozenset({
        Permission.TASKS_READ,
    }),
}

TOOL_REQUIRED_PERMISSION: dict[str, Permission] = {
    "list_tasks": Permission.TASKS_READ,
    "create_task": Permission.TASKS_CREATE,
    "update_task": Permission.TASKS_UPDATE,
}


def parse_role(value: str | Role) -> Role:
    if isinstance(value, Role):
        return value
    return Role(value.strip().lower())


def get_permissions(role: str | Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS[parse_role(role)]


def has_permission(role: str | Role, permission: Permission) -> bool:
    return permission in get_permissions(role)


def allowed_tool_names(role: str | Role) -> list[str]:
    perms = get_permissions(role)
    return [name for name, req in TOOL_REQUIRED_PERMISSION.items() if req in perms]


def role_metadata() -> list[dict]:
    return [
        {
            "role": r.value,
            "description": ROLE_DESCRIPTIONS[r],
            "permissions": sorted(p.value for p in ROLE_PERMISSIONS[r]),
            "allowed_tools": allowed_tool_names(r),
        }
        for r in Role
    ]
