"""«Анкета открылась» — тем, кто зарегистрировался заранее.

Ключ stage-open:<этап> не даёт прислать второе. Кому: кандидатам (без ролей,
не владельцу, с открытым доступом), пришедшим до открытия и ещё не начавшим
анкету.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.time import msk_format, utcnow
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.stages import stage_state
from app.models import Applications, Notifications, Seasons, Stagekind, Stages, UserRoles, Users, Userstatus


def materialize_stage_open(session: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    stage = session.execute(
        select(Stages)
        .join(Seasons, Seasons.id == Stages.seasonId)
        .where(Stages.kind == Stagekind.APPLICATION, Seasons.isCurrent.is_(True))
        .limit(1)
    ).scalar_one_or_none()
    if stage is None or stage_state(stage, now) != "open":
        return 0

    opened_at = stage.opensAt if stage.opensAt and stage.opensAt <= now else stage.updatedAt
    key = f"stage-open:{stage.id}"

    user_ids = (
        session.execute(
            select(Users.id).where(
                Users.status == Userstatus.ACTIVE,
                Users.isOwner.is_(False),
                ~exists().where(UserRoles.userId == Users.id),
                Users.createdAt < opened_at,
                ~exists().where(Applications.userId == Users.id, Applications.seasonId == stage.seasonId),
                ~exists().where(Notifications.userId == Users.id, Notifications.key == key),
            )
        )
        .scalars()
        .all()
    )

    until = msk_format(stage.closesAt, "d MMMM, HH:mm") if stage.closesAt else None
    return notify(
        session,
        [
            NotifyInput(
                user_id=user_id,
                category="SELECTION",
                title="Анкета открылась",
                body=f"Заполнить и отправить можно до {until} по Москве." if until else "Заполните её в кабинете.",
                url="/cabinet/application",
                key=key,
            )
            for user_id in user_ids
        ],
        NotifyOptions(now=now),
    )
