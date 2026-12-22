"""Синтетические люди для нагрузочного тестирования.

Порт scripts/loadtest-seed.ts и scripts/loadtest-clean.ts. Все пользователи
имеют почту @loadtest.local; убираются только они, роль «Нагрузочный тест»
и просроченные коды входа. Настоящие данные не затрагиваются.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.legacy.errors import LegacyError
from app.models import (
    AuditLogs,
    Roles,
    Seasons,
    Sessions,
    Stages,
    TelegramLoginCodes,
    UserRoles,
    Users,
    Userstatus,
)

LOADTEST_DOMAIN = "loadtest.local"
SESSION_HOURS = 3
MAX_CANDIDATES = 30_000
MAX_STAFF = 200
LOCAL_URL_RE = re.compile(r"@(localhost|127\.0\.0\.1)[:/]")


def _database_url(session: Session, explicit: str | None) -> str:
    if explicit:
        return explicit
    bind = session.get_bind()
    url = getattr(bind, "url", None)
    if url is None:
        url = getattr(getattr(bind, "engine", None), "url", None)
    if url is None:
        return str(bind)
    render = getattr(url, "render_as_string", None)
    return str(render(hide_password=False)) if callable(render) else str(url)


def loadtest_seed(
    session: Session,
    *,
    candidates: int = 1000,
    staff: int = 20,
    open_application: bool = False,
    database_url: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Завести N кандидатов и M организаторов @loadtest.local с сессиями."""
    if not isinstance(candidates, int) or isinstance(candidates, bool) or candidates < 0:
        raise LegacyError("--candidates: нужно целое неотрицательное число")
    if not isinstance(staff, int) or isinstance(staff, bool) or staff < 0:
        raise LegacyError("--staff: нужно целое неотрицательное число")
    if candidates > MAX_CANDIDATES or staff > MAX_STAFF:
        raise LegacyError("Слишком много: до 30 000 кандидатов и 200 организаторов.")

    now = now or utcnow()
    expires = now + timedelta(hours=SESSION_HOURS)

    if open_application:
        if not LOCAL_URL_RE.search(_database_url(session, database_url)):
            raise LegacyError("--open-application — только для локальной базы.")
        season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
        if season is None:
            raise LegacyError("Нет текущего сезона — сначала выполните seed.")
        session.execute(
            update(Stages)
            .where(Stages.seasonId == season.id, Stages.kind == "APPLICATION")
            .values(
                mode="AUTO",
                opensAt=now - timedelta(hours=24),
                closesAt=now + timedelta(days=7),
                updatedAt=now,
            )
        )

    role = session.execute(select(Roles).where(Roles.slug == "loadtest")).scalar_one_or_none()
    if role is None:
        role = Roles(
            slug="loadtest",
            name="Нагрузочный тест",
            description=(
                "Тестовые организаторы @loadtest.local — только просмотр. Убираются scripts/loadtest-clean.ts."
            ),
            permissions=["applications.view_all"],
            isSystem=False,
            priority=0,
        )
        session.add(role)
        session.flush()
    else:
        role.permissions = ["applications.view_all"]
        session.flush()

    run = secrets.token_hex(3)

    def make(kind: str, count: int) -> list[str]:
        tokens: list[str] = []
        batch = 500
        for start in range(0, count, batch):
            size = min(batch, count - start)
            user_rows: list[Users] = []
            role_rows: list[UserRoles] = []
            session_rows: list[Sessions] = []
            for offset in range(size):
                number = start + offset
                user_id = f"lt{run}{kind}{number:05d}"
                email = f"lt-{run}-{kind}{number}@{LOADTEST_DOMAIN}"
                user = Users(
                    id=user_id,
                    email=email,
                    firstName="Нагрузка" if kind == "c" else "Оргнагрузка",
                    lastName=f"Тест{number}",
                    status=Userstatus.ACTIVE,
                    isOwner=False,
                    mustChangePassword=False,
                    createdAt=now,
                    updatedAt=now,
                )
                user_rows.append(user)
                if kind == "s":
                    role_rows.append(UserRoles(id=new_cuid(), userId=user_id, roleId=role.id, assignedAt=now))
                token = secrets.token_urlsafe(32)
                session_rows.append(
                    Sessions(
                        id=new_cuid(),
                        sessionToken=token,
                        userId=user_id,
                        expires=expires,
                        createdAt=now,
                    )
                )
                tokens.append(token)
            session.add_all(user_rows)
            if role_rows:
                session.add_all(role_rows)
            session.add_all(session_rows)
            session.flush()
        return tokens

    result = {
        "run": run,
        "candidates": make("c", candidates),
        "staff": make("s", staff),
    }
    write_audit(
        session,
        actor_id=None,
        action="loadtest.seed",
        meta={"run": run, "candidates": candidates, "staff": staff},
    )
    session.flush()
    return result


def loadtest_clean(session: Session, *, now: datetime | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Убрать людей @loadtest.local, роль нагрузки и просроченные коды входа."""
    now = now or utcnow()
    ids = list(session.execute(select(Users.id).where(Users.email.like(f"%@{LOADTEST_DOMAIN}"))).scalars().all())
    expired_codes = int(
        session.execute(
            select(func.count()).select_from(TelegramLoginCodes).where(TelegramLoginCodes.expiresAt < now)
        ).scalar_one()
    )
    if dry_run:
        return {"users": len(ids), "codes": expired_codes, "applied": 0}

    removed = 0
    batch = 1000
    for start in range(0, len(ids), batch):
        chunk = ids[start : start + batch]
        session.execute(delete(AuditLogs).where(AuditLogs.actorId.in_(chunk)))
        result = session.execute(delete(Users).where(Users.id.in_(chunk)))
        removed += int(getattr(result, "rowcount", 0) or 0)
    session.execute(delete(Roles).where(Roles.slug == "loadtest"))
    codes_result = session.execute(delete(TelegramLoginCodes).where(TelegramLoginCodes.expiresAt < now))
    codes_removed = int(getattr(codes_result, "rowcount", 0) or 0)
    write_audit(
        session,
        actor_id=None,
        action="loadtest.clean",
        meta={"users": removed, "codes": codes_removed},
    )
    session.flush()
    return {"users": removed, "codes": codes_removed, "applied": 1}
