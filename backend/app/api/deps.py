"""FastAPI authentication and RBAC permission-enforcement dependencies."""
from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends, HTTPException, Header
from sqlalchemy.orm import Session

from app.core.rbac import Permission, has_permission
from app.core.security import InvalidTokenError, decode_access_token
from app.db.models import User
from app.db.session import get_db


def _error_detail(code: str, message: str, recoverable: bool = True) -> dict:
    return {
        "error": {"code": code, "message": message, "recoverable": recoverable},
        "request_id": uuid.uuid4().hex[:12],
    }


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail=_error_detail("unauthorized", "Missing or malformed Authorization Bearer token."),
        )
    token = authorization[7:].strip()
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (InvalidTokenError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=401,
            detail=_error_detail("invalid_token", str(exc) or "Invalid authentication token."),
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail=_error_detail("unauthorized", "User account is inactive or no longer exists."),
        )
    return user


def require_permission(permission: Permission) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, permission):
            raise HTTPException(
                status_code=403,
                detail=_error_detail(
                    "forbidden",
                    f"Role '{user.role}' lacks required permission '{permission.value}'.",
                    recoverable=False,
                ),
            )
        return user

    return dependency
