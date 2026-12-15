"""Текущий сезон."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Seasons


def require_current_season_id(session: Session) -> str:
    season = session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True))).scalar_one_or_none()
    if not season:
        raise HTTPException(status_code=404, detail="Сезон ещё не заведён.")
    return season
