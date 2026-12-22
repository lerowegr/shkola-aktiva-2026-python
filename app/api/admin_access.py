"""Админка: люди, роли, приглашения, команда, кабинет организатора и журнал."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_signed_in
from app.core.audit import AuditContext, audit
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain import admin_access as service
from app.domain.applications.accept import accept_application_by_staff
from app.domain.permissions import can_grant_role
from app.domain.users.actor import CurrentUser
from app.models import Users

router = APIRouter()


class RoleBody(BaseModel):
    id: str | None = None
    name: str = Field(max_length=60)
    description: str | None = Field(None, max_length=300)
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    priority: int = 0
    permissions: list[str] = Field(default_factory=list, max_length=50)


class IdBody(BaseModel):
    id: str = Field(min_length=1)


class InviteBody(BaseModel):
    userId: str = Field(min_length=1, validation_alias=AliasChoices("userId", "id"))


class UserRoleBody(BaseModel):
    userId: str = Field(min_length=1)
    roleId: str = Field(min_length=1)


class BlockBody(BaseModel):
    userId: str = Field(min_length=1)
    blocked: bool


class TelegramBody(BaseModel):
    id: str = Field(min_length=1)
    telegram: str = Field(max_length=64)


class MeBody(BaseModel):
    firstName: str = Field("", max_length=60)
    lastName: str = Field("", max_length=60)


class AcceptApplicationBody(BaseModel):
    userId: str = Field(min_length=1)
    sessionId: str = Field(min_length=1)


class DeleteBody(BaseModel):
    userId: str = Field(min_length=1)
    successorId: str | None = None


class InviteOrganizerBody(BaseModel):
    email: str = Field(max_length=254)
    firstName: str = Field(max_length=60)
    lastName: str | None = Field(None, max_length=60)
    roleId: str = Field(min_length=1)
    telegram: str | None = Field(None, max_length=64)


def _naive(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


@router.get("/api/admin/roles")
def roles_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    if not (
        actor.is_staff
        and (actor.is_owner or "roles.manage" in actor.permissions or "users.manage" in actor.permissions)
    ):
        raise ForbiddenError("Роли вам недоступны.")
    roles = [{**role, "grantable": can_grant_role(actor, role["permissions"])} for role in service.list_roles(session)]
    return JSONResponse(json_ready({"groups": service.roles_catalog(), "roles": roles}))


@router.post("/api/admin/roles/save")
def roles_save(
    payload: Annotated[ActionPayload[RoleBody], Depends(action(RoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> dict[str, object]:
    result = service.save_role(payload.session, actor, payload.body.model_dump())
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="role.save",
        entity_type="role",
        entity_id=str(result.get("id") or payload.body.id or ""),
        meta={"name": payload.body.name, "permissions": payload.body.permissions},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Роль сохранена."}


@router.post("/api/admin/roles/delete")
def roles_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> dict[str, object]:
    name = service.role_name(payload.session, payload.body.id)
    result = service.delete_role(payload.session, actor, payload.body.id)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="role.delete",
        entity_type="role",
        entity_id=payload.body.id,
        meta={"name": name},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Роль удалена."}


@router.get("/api/admin/people")
def people_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
    q: Annotated[str, Query(max_length=100)] = "",
    scope: Annotated[str, Query()] = "staff",
) -> JSONResponse:
    normalized_scope = scope if scope in ("staff", "all") else "staff"
    return JSONResponse(json_ready({"people": service.search_people(session, q, normalized_scope)}))


@router.post("/api/admin/people/grant")
def people_grant(
    payload: Annotated[ActionPayload[UserRoleBody], Depends(action(UserRoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.grant_role(payload.session, actor, payload.body.userId, payload.body.roleId)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="role.grant",
        entity_type="user",
        entity_id=payload.body.userId,
        meta={"roleId": payload.body.roleId, "name": service.role_name(payload.session, payload.body.roleId)},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True}


@router.post("/api/admin/people/revoke")
def people_revoke(
    payload: Annotated[ActionPayload[UserRoleBody], Depends(action(UserRoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.revoke_role(payload.session, actor, payload.body.userId, payload.body.roleId)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="role.revoke",
        entity_type="user",
        entity_id=payload.body.userId,
        meta={"roleId": payload.body.roleId, "name": service.role_name(payload.session, payload.body.roleId)},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True}


@router.post("/api/admin/people/block")
def people_block(
    payload: Annotated[ActionPayload[BlockBody], Depends(action(BlockBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.set_blocked(payload.session, actor, payload.body.userId, payload.body.blocked)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="user.block" if payload.body.blocked else "user.unblock",
        entity_type="user",
        entity_id=payload.body.userId,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "message": "Доступ закрыт." if payload.body.blocked else "Доступ возвращён.",
    }


@router.get("/api/admin/people/delete-check")
def people_delete_check(
    session: Annotated[Session, Depends(get_db)],
    _users: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
    _roles: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
    userId: Annotated[str, Query(min_length=1)],
) -> JSONResponse:
    check = service.delete_check(session, userId)
    if check is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Человек не найден."}, status_code=404)
    return JSONResponse(json_ready(check))


@router.post("/api/admin/people/delete")
def people_delete(
    payload: Annotated[ActionPayload[DeleteBody], Depends(action(DeleteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
    _roles: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> dict[str, object]:
    successor = payload.body.successorId or None
    before = service.delete_check(payload.session, payload.body.userId)
    result = service.delete_organizer(payload.session, actor, payload.body.userId, successor)
    if not result.get("ok"):
        payload.session.rollback()
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="user.delete",
        entity_type="user",
        entity_id=payload.body.userId,
        meta={
            "name": result.get("name"),
            "successorId": successor,
            "moved": result.get("moved"),
            "work": before,
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    name = result.get("name")
    moved = result.get("moved")
    return {
        "ok": True,
        "message": (f"{name} удалён(а). Работа передана: {moved}." if moved else f"{name} удалён(а)."),
    }


@router.post("/api/admin/people/accept-application")
def people_accept_application(
    payload: Annotated[ActionPayload[AcceptApplicationBody], Depends(action(AcceptApplicationBody))],
    _users: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
    _assign: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    actor = _users
    context = AuditContext.from_request(payload.request, get_settings().trusted_proxy_list)
    return accept_application_by_staff(
        payload.session,
        require_current_season_id(payload.session),
        payload.body.userId,
        actor.id,
        payload.body.sessionId,
        ip=context.ip,
        user_agent=context.user_agent,
    )


@router.post("/api/admin/people/invite")
def people_invite(
    payload: Annotated[ActionPayload[InviteBody], Depends(action(InviteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.invite_person(payload.session, actor.id, payload.body.userId, get_settings().app_url)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="invite.create",
        entity_type="user",
        entity_id=payload.body.userId,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return result


@router.post("/api/admin/people/telegram")
def people_telegram(
    payload: Annotated[ActionPayload[TelegramBody], Depends(action(TelegramBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    target = payload.session.get(Users, payload.body.id)
    old = target.telegramUsername if target is not None else None
    result = service.set_telegram(payload.session, payload.body.id, payload.body.telegram)
    if not result.get("ok"):
        return result
    to = result.pop("_to", None)
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="user.telegram",
        entity_type="user",
        entity_id=payload.body.id,
        meta={"from": old, "to": to},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return result


@router.post("/api/admin/people/reset-nick")
def people_reset_nick(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    target = payload.session.get(Users, payload.body.id)
    old = target.nickname if target is not None else None
    result = service.reset_nick(payload.session, payload.body.id)
    if not result.get("ok"):
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="profile.reset_nick",
        entity_type="user",
        entity_id=payload.body.id,
        meta={"nickname": old},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return result


@router.get("/api/admin/audit")
def audit_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("audit.view"))],
    action: Annotated[str, Query()] = "",
    group: Annotated[str, Query()] = "",
    actorId: Annotated[str, Query()] = "",
    before: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JSONResponse:
    if group:
        action = ""
    try:
        before_dt = _naive(before)
    except ValueError:
        before_dt = None
    return JSONResponse(
        json_ready(
            service.list_audit(
                session,
                action=action,
                actor_id=actorId,
                offset=offset,
                group=group,
                before=before_dt,
            )
        )
    )


@router.get("/api/staff/roles")
def staff_roles(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> JSONResponse:
    roles = service.list_roles(session)
    roles.sort(key=lambda role: role["priority"])
    result = [
        {
            "id": role["id"],
            "name": role["name"],
            "description": role["description"],
        }
        for role in roles
        if can_grant_role(actor, role["permissions"])
    ]
    return JSONResponse(json_ready({"roles": result}))


@router.get("/api/staff/nav")
def staff_nav(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    if not actor.is_staff:
        return JSONResponse({"statusCode": 403, "statusMessage": "Кабинет только для организаторов."}, status_code=403)
    return JSONResponse(json_ready(service.staff_nav(session, actor)))


@router.get("/api/staff/team")
def staff_team(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> JSONResponse:
    return JSONResponse(json_ready({"people": service.team_people(session)}))


@router.get("/api/staff/colleagues")
def staff_colleagues(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    return JSONResponse(json_ready({"colleagues": service.colleagues(session, season_id)}))


@router.post("/api/staff/invites")
def staff_invites(
    payload: Annotated[ActionPayload[InviteOrganizerBody], Depends(action(InviteOrganizerBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.invite_organizer(payload.session, actor, payload.body.model_dump(), get_settings().app_url)
    if not result.get("ok"):
        payload.session.rollback()
        return result
    user_id = result.pop("_userId")
    role_id = result.pop("_roleId")
    role_name = result.pop("_roleName")
    telegram = result.pop("_telegram", None)
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="invite.create",
        entity_type="user",
        entity_id=str(user_id),
        meta={"roleId": role_id, "roleName": role_name, "telegram": telegram},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return result


@router.get("/api/staff/me")
def staff_me(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    if not actor.is_staff:
        return JSONResponse({"statusCode": 403, "statusMessage": "Кабинет только для организаторов."}, status_code=403)
    data = service.staff_me(session, actor)
    if data is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Человек не найден."}, status_code=404)
    return JSONResponse(json_ready(data))


@router.post("/api/staff/me/profile")
def staff_me_profile(
    payload: Annotated[ActionPayload[MeBody], Depends(action(MeBody))],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    if not actor.is_staff:
        return {"ok": False, "message": "Это для организаторов."}
    result = service.update_me(payload.session, actor, payload.body.firstName, payload.body.lastName)
    if result.get("ok"):
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="staff.profile",
            entity_type="user",
            entity_id=actor.id,
            meta={"firstName": payload.body.firstName, "lastName": payload.body.lastName},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result
