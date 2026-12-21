"""Люди, роли, приглашения и журнал действий."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.auth.invites import create_invite
from app.domain.permissions import can_grant_role, sanitize_permissions
from app.domain.profile.nickname import reset_nickname
from app.domain.users.actor import CurrentUser, display_name
from app.models import AuditLogs, Roles, Sessions, UserRoles, Users, Userstatus

AUDIT_PAGE = 50


def list_roles(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(select(Roles).order_by(Roles.priority.desc(), Roles.name)).scalars().all()
    counts = dict(session.execute(select(UserRoles.roleId, func.count()).group_by(UserRoles.roleId)).all())
    return [
        {
            "id": r.id,
            "name": r.name,
            "slug": r.slug,
            "description": r.description,
            "color": r.color,
            "permissions": r.permissions or [],
            "isSystem": r.isSystem,
            "priority": r.priority,
            "users": int(counts.get(r.id, 0)),
        }
        for r in rows
    ]


def save_role(session: Session, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        return {"ok": False, "message": "Назовите роль."}
    permissions = sanitize_permissions([str(p) for p in (data.get("permissions") or [])])
    if not can_grant_role(actor, permissions):
        return {"ok": False, "message": "Нельзя выдать права, которых нет у вас."}
    role_id = data.get("id")
    if role_id:
        role = session.get(Roles, role_id)
        if role is None:
            return {"ok": False, "message": "Роль не найдена."}
        if role.isSystem and actor.id and not actor.is_owner and "roles.manage" not in actor.permissions:
            return {"ok": False, "message": "Недостаточно прав."}
        role.name, role.description = name, data.get("description")
        role.color, role.priority = data.get("color"), int(data.get("priority") or 0)
        role.permissions = permissions
        role.updatedAt = utcnow()
    else:
        slug = f"role-{new_cuid()[-8:]}"
        session.add(
            Roles(
                id=new_cuid(),
                name=name,
                slug=slug,
                description=data.get("description"),
                color=data.get("color"),
                permissions=permissions,
                isSystem=False,
                priority=int(data.get("priority") or 0),
                createdAt=utcnow(),
                updatedAt=utcnow(),
            )
        )
    session.commit()
    return {"ok": True, "message": "Роль сохранена."}


def delete_role(session: Session, actor: CurrentUser, role_id: str) -> dict[str, Any]:
    role = session.get(Roles, role_id)
    if role is None:
        return {"ok": False, "message": "Роль не найдена."}
    if role.isSystem:
        return {"ok": False, "message": "Системную роль удалить нельзя."}
    assigned = session.execute(
        select(func.count()).select_from(UserRoles).where(UserRoles.roleId == role_id)
    ).scalar_one()
    if assigned:
        return {"ok": False, "message": "Роль ещё назначена людям."}
    session.delete(role)
    session.commit()
    return {"ok": True, "message": "Роль удалена."}


def search_people(session: Session, query: str = "", limit: int = 100) -> list[dict[str, Any]]:
    rows = session.execute(select(Users).order_by(Users.lastName, Users.firstName).limit(limit)).scalars().all()
    needle = query.strip().casefold()
    result = []
    for user in rows:
        name = display_name(user)
        if (
            needle
            and needle not in name.casefold()
            and needle not in (user.email or "").casefold()
            and needle not in (user.login or "").casefold()
        ):
            continue
        roles = (
            session.execute(
                select(Roles).join(UserRoles, UserRoles.roleId == Roles.id).where(UserRoles.userId == user.id)
            )
            .scalars()
            .all()
        )
        result.append(
            {
                "id": user.id,
                "name": name,
                "email": user.email,
                "login": user.login,
                "telegramId": user.telegramId,
                "telegramUsername": user.telegramUsername,
                "status": getattr(user.status, "value", user.status),
                "isOwner": user.isOwner,
                "banned": False,
                "roles": [{"id": r.id, "name": r.name, "color": r.color} for r in roles],
            }
        )
    return result


def _target(session: Session, user_id: str) -> Users | None:
    return session.get(Users, user_id)


def grant_role(session: Session, actor: CurrentUser, user_id: str, role_id: str) -> dict[str, Any]:
    user, role = _target(session, user_id), session.get(Roles, role_id)
    if user is None or role is None:
        return {"ok": False, "message": "Человек или роль не найдены."}
    if not can_grant_role(actor, role.permissions or []):
        return {"ok": False, "message": "Нельзя выдать роль с правами шире ваших."}
    exists_row = session.execute(
        select(UserRoles).where(UserRoles.userId == user_id, UserRoles.roleId == role_id)
    ).scalar_one_or_none()
    if exists_row is None:
        session.add(
            UserRoles(id=new_cuid(), userId=user_id, roleId=role_id, assignedById=actor.id, assignedAt=utcnow())
        )
        session.commit()
    return {"ok": True, "message": "Роль выдана."}


def revoke_role(session: Session, actor: CurrentUser, user_id: str, role_id: str) -> dict[str, Any]:
    user, role = _target(session, user_id), session.get(Roles, role_id)
    if user is None or role is None:
        return {"ok": False, "message": "Человек или роль не найдены."}
    if user.isOwner:
        return {"ok": False, "message": "У владельца роль не отзывается."}
    if not can_grant_role(actor, role.permissions or []):
        return {"ok": False, "message": "Нельзя отозвать роль с правами шире ваших."}
    row = session.execute(
        select(UserRoles).where(UserRoles.userId == user_id, UserRoles.roleId == role_id)
    ).scalar_one_or_none()
    if row is not None:
        session.delete(row)
        session.commit()
    return {"ok": True, "message": "Роль отозвана."}


def set_blocked(session: Session, actor: CurrentUser, user_id: str, blocked: bool) -> dict[str, Any]:
    user = _target(session, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    if user.isOwner:
        return {"ok": False, "message": "Владельца заблокировать нельзя."}
    if user.id == actor.id:
        return {"ok": False, "message": "Нельзя заблокировать себя."}
    user.status = Userstatus.BLOCKED if blocked else Userstatus.ACTIVE
    user.updatedAt = utcnow()
    if blocked:
        from sqlalchemy import delete

        session.execute(delete(Sessions).where(Sessions.userId == user.id))
    session.commit()
    return {"ok": True, "message": "Доступ закрыт." if blocked else "Доступ открыт."}


def invite_person(session: Session, actor_id: str, user_id: str) -> dict[str, Any]:
    user = _target(session, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    if user.status == Userstatus.BLOCKED:
        return {"ok": False, "message": "Человек заблокирован."}
    token = create_invite(session, user.id, actor_id)
    session.commit()
    return {"ok": True, "message": "Приглашение создано.", "token": token}


def set_telegram(session: Session, user_id: str, telegram: str) -> dict[str, Any]:
    user = _target(session, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    value = telegram.strip().replace("@", "")
    if value.isdigit():
        taken = session.execute(
            select(Users.id).where(Users.telegramId == value, Users.id != user_id)
        ).scalar_one_or_none()
        if taken:
            return {"ok": False, "message": "Этот Telegram уже привязан к другому человеку."}
        user.telegramId = value
    else:
        user.telegramUsername = value or None
    session.commit()
    return {"ok": True, "message": "Telegram сохранён."}


def reset_nick(session: Session, user_id: str) -> dict[str, Any]:
    result = reset_nickname(session, user_id)
    if result.ok:
        session.commit()
        return {"ok": True}
    session.rollback()
    return {"ok": False, "message": result.message}


def list_audit(
    session: Session, action: str = "", actor_id: str = "", limit: int = AUDIT_PAGE, offset: int = 0
) -> dict[str, Any]:
    query = select(AuditLogs).order_by(AuditLogs.createdAt.desc())
    if action:
        query = query.where(AuditLogs.action.like(f"{action}%"))
    if actor_id:
        query = query.where(AuditLogs.actorId == actor_id)
    rows = session.execute(query.offset(offset).limit(limit)).scalars().all()
    actors = {
        u.id: u
        for u in session.execute(select(Users).where(Users.id.in_([r.actorId for r in rows if r.actorId] or [""])))
        .scalars()
        .all()
    }
    return {
        "rows": [
            {
                "id": r.id,
                "actorId": r.actorId,
                "actor": display_name(actors[r.actorId]) if r.actorId in actors else "Система",
                "action": r.action,
                "entityType": r.entityType,
                "entityId": r.entityId,
                "meta": r.meta,
                "ip": r.ip,
                "userAgent": r.userAgent,
                "createdAt": r.createdAt,
            }
            for r in rows
        ],
        "nextOffset": offset + limit if len(rows) == limit else None,
        "limit": limit,
    }


def nav_counts(session: Session, actor: CurrentUser) -> dict[str, Any]:
    review_count = 0
    message_count = 0
    if "applications.review" in actor.permissions or actor.is_owner:
        from app.models import Reviews

        review_count = int(
            session.execute(
                select(func.count())
                .select_from(Reviews)
                .where(Reviews.reviewerId == actor.id, Reviews.releasedAt.is_(None))
            ).scalar_one()
        )
    if "messages.reply" in actor.permissions or actor.is_owner:
        from app.domain.messages import staff_threads
        from app.models import Applications

        season = session.execute(select(Applications.seasonId).limit(1)).scalar_one_or_none()
        if season:
            message_count = sum(1 for thread in staff_threads(session, season) if thread["unread"])
    return {"review": review_count, "messages": message_count}


def update_me(session: Session, actor: CurrentUser, first_name: str, last_name: str) -> dict[str, Any]:
    user = session.get(Users, actor.id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    user.firstName = first_name.strip() or None
    user.lastName = last_name.strip() or None
    user.updatedAt = utcnow()
    session.commit()
    return {"ok": True, "message": "Сохранено."}
