"""Админка: люди, роли, приглашения, журнал, личный кабинет организатора."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_signed_in
from app.core.audit import audit
from app.core.config import get_settings
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain import admin_access as service
from app.domain.users.actor import CurrentUser
from app.models import Users

router = APIRouter()


class Empty(BaseModel):
    pass


class RoleBody(BaseModel):
    id: str | None = None
    name: str = Field(max_length=80)
    description: str | None = None
    color: str | None = None
    priority: int = 0
    permissions: list[str] = Field(default_factory=list)


class IdBody(BaseModel):
    id: str = Field(min_length=1)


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


@router.get("/api/admin/roles")
def roles_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> JSONResponse:
    return JSONResponse(json_ready({"roles": service.list_roles(session)}))


@router.post("/api/admin/roles/save")
def roles_save(
    payload: Annotated[ActionPayload[RoleBody], Depends(action(RoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> dict[str, object]:
    result = service.save_role(payload.session, actor, payload.body.model_dump())
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="role.save",
            meta={"name": payload.body.name},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/roles/delete")
def roles_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("roles.manage"))],
) -> dict[str, object]:
    result = service.delete_role(payload.session, actor, payload.body.id)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="role.delete",
            entity_type="role",
            entity_id=payload.body.id,
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.get("/api/admin/people")
def people_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
    q: Annotated[str, Query()] = "",
) -> JSONResponse:
    return JSONResponse(json_ready({"people": service.search_people(session, q)}))


@router.post("/api/admin/people/grant")
def people_grant(
    payload: Annotated[ActionPayload[UserRoleBody], Depends(action(UserRoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.grant_role(payload.session, actor, payload.body.userId, payload.body.roleId)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="role.grant",
            entity_type="user",
            entity_id=payload.body.userId,
            meta={"roleId": payload.body.roleId},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/people/revoke")
def people_revoke(
    payload: Annotated[ActionPayload[UserRoleBody], Depends(action(UserRoleBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.revoke_role(payload.session, actor, payload.body.userId, payload.body.roleId)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="role.revoke",
            entity_type="user",
            entity_id=payload.body.userId,
            meta={"roleId": payload.body.roleId},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/people/block")
def people_block(
    payload: Annotated[ActionPayload[BlockBody], Depends(action(BlockBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.set_blocked(payload.session, actor, payload.body.userId, payload.body.blocked)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="user.block",
            entity_type="user",
            entity_id=payload.body.userId,
            meta={"blocked": payload.body.blocked},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/people/invite")
def people_invite(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.invite_person(payload.session, actor.id, payload.body.id)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="invite.create",
            entity_type="user",
            entity_id=payload.body.id,
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/people/telegram")
def people_telegram(
    payload: Annotated[ActionPayload[TelegramBody], Depends(action(TelegramBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.set_telegram(payload.session, payload.body.id, payload.body.telegram)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="user.telegram",
            entity_type="user",
            entity_id=payload.body.id,
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.post("/api/admin/people/reset-nick")
def people_reset_nick(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("users.manage"))],
) -> dict[str, object]:
    result = service.reset_nick(payload.session, payload.body.id)
    if result["ok"]:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="profile.reset_nick",
            entity_type="user",
            entity_id=payload.body.id,
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return result


@router.get("/api/admin/audit")
def audit_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("audit.view"))],
    action: Annotated[str, Query()] = "",
    actorId: Annotated[str, Query()] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JSONResponse:
    return JSONResponse(json_ready(service.list_audit(session, action, actorId, offset=offset)))


@router.get("/api/staff/roles")
def staff_roles(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    return JSONResponse(json_ready({"roles": service.list_roles(session)}))


@router.get("/api/staff/nav")
def staff_nav(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    return JSONResponse(json_ready({"user": actor.to_dict(), **service.nav_counts(session, actor)}))


@router.get("/api/staff/me")
def staff_me(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    if not actor.is_staff:
        return JSONResponse({"statusCode": 403, "statusMessage": "Кабинет только для организаторов."}, status_code=403)
    user = session.get(Users, actor.id)
    if user is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Человек не найден."}, status_code=404)
    roles: list[str] = []
    return JSONResponse(
        json_ready(
            {
                "id": user.id,
                "email": user.email,
                "firstName": user.firstName,
                "lastName": user.lastName,
                "name": actor.name,
                "avatar": actor.avatar,
                "isOwner": user.isOwner,
                "roles": roles,
                "telegram": {"linked": user.telegramId is not None, "username": user.telegramUsername},
                "passwordSetAt": user.passwordSetAt,
                "hasPassword": user.passwordHash is not None,
            }
        )
    )


@router.post("/api/staff/me/profile")
def staff_me_profile(
    payload: Annotated[ActionPayload[MeBody], Depends(action(MeBody))],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    if not actor.is_staff:
        return {"ok": False, "message": "Это для организаторов."}
    result = service.update_me(payload.session, actor, payload.body.firstName, payload.body.lastName)
    if result["ok"]:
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
