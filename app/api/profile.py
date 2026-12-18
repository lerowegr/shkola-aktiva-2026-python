"""Профиль, знакомство, ник и аватар."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.actions import ActionPayload, action
from app.api.deps import current_user, require_signed_in, require_user
from app.core.audit import audit
from app.core.config import get_settings
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.profile.avatar import (
    AVATAR_MAX_BYTES,
    TOO_BIG,
    delete_avatar_files,
    process_avatar,
)
from app.domain.profile.display import display_name
from app.domain.profile.nickname import set_nickname
from app.domain.profile.onboarding import CredentialsInput, OnboardingInput
from app.domain.profile.onboarding_store import load_onboarding, save_onboarding
from app.domain.users.actor import CurrentUser
from app.models import Users

router = APIRouter()


class Empty(BaseModel):
    pass


class OnboardingBody(BaseModel):
    """Граница HTTP: имена полей совпадают с JSON старого API."""

    lastName: str = Field("", max_length=60)
    firstName: str = Field("", max_length=60)
    middleName: str = Field("", max_length=60)
    course: str = Field("", max_length=4)
    faculty: str = Field("", max_length=20)
    studentId: str = Field("", max_length=30)
    phone: str = Field("", max_length=30)
    login: str = Field("", max_length=64)
    email: str = Field("", max_length=160)
    password: str = Field("", max_length=256)
    repeat: str = Field("", max_length=256)


class NicknameBody(BaseModel):
    nickname: str = Field(max_length=40)


@router.get("/api/cabinet/onboarding")
def onboarding_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> dict[str, object]:
    return load_onboarding(session, user.id).to_dict()


@router.post("/api/cabinet/onboarding")
def onboarding_post(
    payload: Annotated[ActionPayload[OnboardingBody], Depends(action(OnboardingBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    body = payload.body
    result = save_onboarding(
        payload.session,
        user.id,
        OnboardingInput(
            last_name=body.lastName,
            first_name=body.firstName,
            middle_name=body.middleName,
            course=body.course,
            faculty=body.faculty,
            student_id=body.studentId,
            phone=body.phone,
        ),
        CredentialsInput(login=body.login, email=body.email, password=body.password, repeat=body.repeat),
    )
    if not result.ok:
        first = result.problems[0]
        return {
            "ok": False,
            "message": first.message,
            "problems": [{"field": problem.field, "message": problem.message} for problem in result.problems],
        }

    audit(
        payload.request,
        payload.session,
        actor_id=user.id,
        action="profile.onboarding",
        entity_type="user",
        entity_id=user.id,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Готово, добро пожаловать!"}


@router.get("/api/cabinet/profile")
def profile_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    row = session.get(Users, user.id)
    if row is None:
        return JSONResponse({"statusCode": 401, "statusMessage": "Нужно войти."}, status_code=401)
    return JSONResponse(
        json_ready(
            {
                "nickname": row.nickname,
                "avatar": f"/api/avatars/{row.avatarKey}" if row.avatarKey else None,
                "displayName": display_name(row),
                "nicknameChangedAt": row.nicknameChangedAt,
            }
        )
    )


@router.post("/api/cabinet/profile/nickname")
def nickname_post(
    payload: Annotated[ActionPayload[NicknameBody], Depends(action(NicknameBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    result = set_nickname(payload.session, user.id, payload.body.nickname)
    payload.session.commit()
    if not result.ok:
        return {"ok": False, "message": result.message}
    return {"ok": True}


@router.post("/api/cabinet/profile/avatar")
async def avatar_post(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> JSONResponse:
    """Multipart мимо обёртки действия, как в исходнике."""
    user = current_user(request, session)
    if user is None:
        return JSONResponse({"ok": False, "message": "Нужно войти."}, status_code=403)

    length = int(request.headers.get("content-length") or 0)
    if length > AVATAR_MAX_BYTES + 64 * 1024:
        return JSONResponse({"ok": False, "message": TOO_BIG})

    form = await request.form()
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        return JSONResponse({"ok": False, "message": "Выберите фото."})
    data = await upload.read()
    if not data:
        return JSONResponse({"ok": False, "message": "Выберите фото."})

    result = await run_in_threadpool(process_avatar, data)
    if not result.ok:
        return JSONResponse({"ok": False, "message": result.message})

    row = session.get(Users, user.id)
    assert row is not None
    previous = row.avatarKey
    row.avatarKey = result.storage_key
    session.commit()
    if previous:
        delete_avatar_files(previous)
    return JSONResponse({"ok": True, "avatar": f"/api/avatars/{result.storage_key}"})


@router.post("/api/cabinet/profile/avatar-delete")
def avatar_delete(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    row = payload.session.get(Users, user.id)
    assert row is not None
    previous = row.avatarKey
    if not previous:
        return {"ok": True}
    row.avatarKey = None
    payload.session.commit()
    delete_avatar_files(previous)
    return {"ok": True}
