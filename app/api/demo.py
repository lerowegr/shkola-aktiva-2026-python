"""Демо-вход и сброс демо. На боевом сайте отвечают 404."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.core.config import get_settings
from app.core.security.sessions import start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.demo.scenario import DEMO_DOMAIN, demo_accounts, reset_demo
from app.models import Users

router = APIRouter()


class LoginBody(BaseModel):
    userId: str = Field(min_length=1)


class Empty(BaseModel):
    pass


def _not_found() -> JSONResponse:
    return JSONResponse({"statusCode": 404, "statusMessage": "Страница не найдена."}, status_code=404)


@router.get("/api/demo/accounts")
def demo_accounts_route(session: Annotated[Session, Depends(get_db)]) -> Any:
    if not get_settings().demo_mode:
        return _not_found()
    return JSONResponse({"accounts": demo_accounts(session)})


@router.post("/api/demo/login")
def demo_login_route(
    response: Response,
    payload: Annotated[ActionPayload[LoginBody], Depends(action(LoginBody))],
) -> Any:
    settings = get_settings()
    if not settings.demo_mode:
        return _not_found()
    user = payload.session.get(Users, payload.body.userId)
    if user is None or not (user.email or "").endswith(f"@{DEMO_DOMAIN}"):
        return {"ok": False, "message": "Такого демо-входа нет — нажмите «Сбросить демо»."}
    start_session(payload.session, user.id, response, secure=settings.secure_cookies)
    payload.session.commit()
    return {"ok": True}


@router.post("/api/demo/reset")
def demo_reset_route(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
) -> Any:
    if not get_settings().demo_mode:
        return _not_found()
    result = reset_demo(payload.session, utcnow())
    return {
        "ok": True,
        "message": (f"Демо пересоздано: организаторов {result['staff']}, кандидатов {result['candidates']}."),
    }
