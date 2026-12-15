"""Кто я. Публичный маршрут: страницы и healthcheck спрашивают его всегда."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import current_user
from app.core.serialization import json_ready
from app.domain.users.actor import CurrentUser

router = APIRouter()


@router.get("/api/session")
def read_session(user: Annotated[CurrentUser | None, Depends(current_user)]) -> JSONResponse:
    return JSONResponse({"user": json_ready(user.to_dict()) if user else None})
