"""Этапы отбора и их замки.

Состояние не хранится, а вычисляется по датам: хранимое «открыт» однажды
забудут переключить в полночь дедлайна. Ручной режим остаётся для
«продлим на день» и «закрываем досрочно».
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import Seasons, Stages

StageState = Literal["upcoming", "open", "closed"]


class StageTiming(Protocol):
    mode: Any
    opensAt: datetime | None
    closesAt: datetime | None


def stage_state(stage: StageTiming, now: datetime | None = None) -> StageState:
    now = now or utcnow()
    mode = stage.mode.value if hasattr(stage.mode, "value") else str(stage.mode)
    if mode == "OPEN":
        return "open"
    if mode == "CLOSED":
        return "closed"
    if stage.opensAt is None or now < stage.opensAt:
        return "upcoming"
    if stage.closesAt is not None and now >= stage.closesAt:
        return "closed"
    return "open"


def current_season(session: Session, now: datetime | None = None) -> dict[str, object] | None:
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return None
    stages = session.execute(select(Stages).where(Stages.seasonId == season.id).order_by(Stages.order)).scalars().all()
    return {
        "id": season.id,
        "slug": season.slug,
        "title": season.title,
        "year": season.year,
        "stages": [
            {
                "id": stage.id,
                "kind": stage.kind,
                "title": stage.title,
                "order": stage.order,
                "opensAt": stage.opensAt,
                "closesAt": stage.closesAt,
                "mode": stage.mode,
                "description": stage.description,
                "state": stage_state(stage, now),
            }
            for stage in stages
        ],
    }
