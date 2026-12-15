"""Текущий человек вместе с правами.

Здесь только сборка объекта по идентификатору. Откуда взялся id — из cookie,
из теста или из бота — этот модуль не знает.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError
from app.models import Roles, UserRoles, Users


def display_name(user: object) -> str:
    first = getattr(user, "firstName", None)
    last = getattr(user, "lastName", None)
    full = " ".join(part for part in (first, last) if part).strip()
    if full:
        return full
    username = getattr(user, "telegramUsername", None)
    if username:
        return f"@{username}"
    return getattr(user, "email", None) or "Без имени"


@dataclass
class CurrentUser:
    id: str
    email: str | None
    first_name: str | None
    last_name: str | None
    name: str
    telegram_username: str | None
    has_telegram: bool
    avatar: str | None
    status: str
    is_owner: bool
    is_active: bool
    permissions: list[str] = field(default_factory=list)
    is_staff: bool = False
    needs_profile: bool = False
    must_change_password: bool = False

    def to_dict(self) -> dict[str, object]:
        """Ровно те поля и в том же порядке, что отдавал старый /api/session."""
        return {
            "id": self.id,
            "email": self.email,
            "firstName": self.first_name,
            "lastName": self.last_name,
            "name": self.name,
            "telegramUsername": self.telegram_username,
            "hasTelegram": self.has_telegram,
            "avatar": self.avatar,
            "status": self.status,
            "isOwner": self.is_owner,
            "isActive": self.is_active,
            "permissions": self.permissions,
            "isStaff": self.is_staff,
            "needsProfile": self.needs_profile,
            "mustChangePassword": self.must_change_password,
        }


def load_user(session: Session, user_id: str | None) -> CurrentUser | None:
    if not user_id:
        return None
    user = session.get(Users, user_id)
    if user is None:
        return None

    role_rows = session.execute(
        select(UserRoles, Roles)
        .join(Roles, Roles.id == UserRoles.roleId)
        .where(UserRoles.userId == user_id)
        .order_by(UserRoles.id)
    ).all()
    permissions: list[str] = []
    seen: set[str] = set()
    for _user_role, role in role_rows:
        for permission in role.permissions or []:
            if permission not in seen:
                seen.add(permission)
                permissions.append(permission)

    is_staff = user.isOwner or bool(permissions)
    return CurrentUser(
        id=user.id,
        email=user.email,
        first_name=user.firstName,
        last_name=user.lastName,
        name=display_name(user),
        telegram_username=user.telegramUsername,
        has_telegram=user.telegramId is not None,
        avatar=f"/api/avatars/{user.avatarKey}" if user.avatarKey else None,
        status=user.status.value if hasattr(user.status, "value") else str(user.status),
        is_owner=user.isOwner,
        is_active=(user.status.value if hasattr(user.status, "value") else user.status) == "ACTIVE",
        permissions=permissions,
        is_staff=is_staff,
        needs_profile=not is_staff and user.onboardedAt is None,
        must_change_password=user.mustChangePassword,
    )


__all__ = ["CurrentUser", "ForbiddenError", "display_name", "load_user"]
