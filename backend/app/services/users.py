"""User registration, authentication, and RBAC administration service."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.rbac import Role, allowed_tool_names, get_permissions, parse_role
from app.core.security import hash_password, verify_password
from app.db.models import User


class UserAlreadyExistsError(ValueError):
    pass


class InvalidCredentialsError(PermissionError):
    pass


class UserNotFoundError(LookupError):
    pass


class LastAdminProtectionError(ValueError):
    pass


DEMO_ACCOUNTS: list[dict[str, str]] = [
    {
        "email": "admin@taskassistant.demo",
        "full_name": "Alex Rivera",
        "role": Role.ADMIN.value,
        "password": "AdminDemo!123",
    },
    {
        "email": "manager@taskassistant.demo",
        "full_name": "Maya Chen",
        "role": Role.MANAGER.value,
        "password": "ManagerDemo!123",
    },
    {
        "email": "member@taskassistant.demo",
        "full_name": "Jordan Patel",
        "role": Role.MEMBER.value,
        "password": "MemberDemo!123",
    },
    {
        "email": "viewer@taskassistant.demo",
        "full_name": "Samira Khan",
        "role": Role.VIEWER.value,
        "password": "ViewerDemo!123",
    },
]


def seed_demo_users(db: Session) -> int:
    """Idempotently seed the 4 RBAC demo accounts (one per role)."""
    created = 0
    for acct in DEMO_ACCOUNTS:
        existing = db.scalar(select(User).where(User.email == acct["email"]))
        if existing is not None:
            continue
        db.add(
            User(
                email=acct["email"],
                full_name=acct["full_name"],
                password_hash=hash_password(acct["password"]),
                role=acct["role"],
                is_active=True,
            )
        )
        created += 1
    if created:
        db.commit()
    return created


def serialize_user(user: User, include_permissions: bool = False) -> dict:
    data = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if include_permissions:
        data["permissions"] = sorted(p.value for p in get_permissions(user.role))
        data["allowed_tools"] = allowed_tool_names(user.role)
    return data


def register_user(db: Session, *, email: str, full_name: str, password: str) -> dict:
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    if not clean_email or "@" not in clean_email:
        raise ValueError("A valid email address is required.")
    if not clean_name:
        raise ValueError("Full name is required.")
    if len(password) < 8 or not password.strip():
        raise ValueError("Password must be at least 8 non-whitespace characters long.")

    existing = db.scalar(select(User).where(User.email == clean_email))
    if existing is not None:
        raise UserAlreadyExistsError("An account with this email already exists.")

    total_users = db.scalar(select(func.count(User.id))) or 0
    # First registered user bootstraps the workspace as admin; others default to least-privilege member.
    initial_role = Role.ADMIN.value if total_users == 0 else Role.MEMBER.value

    user = User(
        email=clean_email,
        full_name=clean_name,
        password_hash=hash_password(password),
        role=initial_role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return serialize_user(user, include_permissions=True)


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    clean_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == clean_email))
    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentialsError("Invalid email or password.")
    if not user.is_active:
        raise InvalidCredentialsError("This user account has been deactivated.")
    return user


def list_users(db: Session) -> list[dict]:
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [serialize_user(u, include_permissions=False) for u in users]


def update_user_role(
    db: Session,
    *,
    user_id: int,
    role: str | None = None,
    is_active: bool | None = None,
) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise UserNotFoundError(f"User {user_id} does not exist.")

    next_role = parse_role(role).value if role is not None else user.role
    next_active = is_active if is_active is not None else user.is_active

    was_active_admin = user.role == Role.ADMIN.value and user.is_active
    will_be_active_admin = next_role == Role.ADMIN.value and next_active
    if was_active_admin and not will_be_active_admin:
        active_admin_count = (
            db.scalar(
                select(func.count(User.id)).where(
                    User.role == Role.ADMIN.value,
                    User.is_active.is_(True),
                )
            )
            or 0
        )
        if active_admin_count <= 1:
            raise LastAdminProtectionError("Cannot demote or deactivate the last active admin.")

    user.role = next_role
    user.is_active = next_active
    db.commit()
    db.refresh(user)
    return serialize_user(user, include_permissions=True)
