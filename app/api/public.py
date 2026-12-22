"""Публичные API сезона и лендинга: /api/season и /api/site."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.site.content import DEFAULT_CONTENT, content_dict
from app.domain.site.store import load_site_content
from app.domain.stages import current_season

router = APIRouter()


@router.get("/api/season")
def season_get(session: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    season = current_season(session, utcnow())
    return JSONResponse(json_ready({"season": season}))


@router.get("/api/site")
def site_get(session: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    season = current_season(session, utcnow())
    if season is not None:
        content = content_dict(load_site_content(session, str(season["id"])))
    else:
        content = content_dict(DEFAULT_CONTENT)
    return JSONResponse(json_ready({"season": season, "content": content}))
