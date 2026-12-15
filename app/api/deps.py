"""Зависимости доступа: кто вошёл и что ему можно."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError
from app.core.security.sessions import read_token
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser, load_user
from app.models import Sessions


def current_user(request: Request, session: Annotated[Session, Depends(get_db)]) -> CurrentUser | None:
    if hasattr(request.state, "app_user"):
        return request.state.app_user  # type: ignore[no-any-return]

    user: CurrentUser | None = None
    token = read_token(request)
    if token:
        row = session.execute(select(Sessions).where(Sessions.sessionToken == token)).scalar_one_or_none()
        if row is not None and row.expires > utcnow():
            user = load_user(session, row.userId)

    # Заблокированный не проходит дальше этой строки: здесь единственное место,
    # где сессия превращается в человека.
    if user is not None and user.status == "BLOCKED":
        user = None

    request.state.app_user = user
    return user


def require_signed_in(user: Annotated[CurrentUser | None, Depends(current_user)]) -> CurrentUser:
    if user is None:
        raise ForbiddenError("Нужно войти.")
    return user


def require_permission(permission: str) -> Callable[..., CurrentUser]:
    def dependency(user: Annotated[CurrentUser, Depends(require_signed_in)]) -> CurrentUser:
        if user.must_change_password:
            raise ForbiddenError("Сначала задайте свой пароль вместо временного.")
        if not can(user, permission):
            raise ForbiddenError()
        return user

    return dependency


def require_profile(user: Annotated[CurrentUser, Depends(require_signed_in)]) -> CurrentUser:
    if user.must_change_password:
        raise ForbiddenError("Сначала задайте свой пароль вместо временного.")
    if user.needs_profile:
        raise ForbiddenError("Сначала расскажите о себе: в кабинете откроется экран «Давай познакомимся».")
    return user


def require_user(user: Annotated[CurrentUser | None, Depends(current_user)]) -> CurrentUser:
    if user is None:
        raise HTTPException(status_code=401, detail="Нужно войти.")
    return user
