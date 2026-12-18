"""Журнал действий.

Пишется при каждом изменении организатора. Запись называет автора, действие и
сущность так, чтобы через год было понятно, кто что сделал.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.request import RequestMeta, request_meta
from app.core.serialization import json_ready
from app.models import AuditLogs


def write_audit(
    session: Session,
    *,
    actor_id: str | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    meta: dict[str, Any] | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    # JSON-нормализация как JSON.stringify: даты и enum становятся строками,
    # undefined-поля отсутствуют.
    normalized = json.loads(json.dumps(json_ready(meta))) if meta is not None else None
    session.add(
        AuditLogs(
            id=new_cuid(),
            actorId=actor_id,
            action=action,
            entityType=entity_type,
            entityId=entity_id,
            meta=normalized,
            ip=ip,
            userAgent=user_agent,
        )
    )
    session.flush()


@dataclass(frozen=True)
class AuditContext:
    ip: str | None
    user_agent: str | None

    @classmethod
    def from_request(cls, request: Request, trusted: list[str] | None = None) -> AuditContext:
        meta: RequestMeta = request_meta(request, trusted)
        return cls(ip=meta.ip, user_agent=meta.user_agent)


def audit(
    request: Request,
    session: Session,
    *,
    actor_id: str | None,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    meta: dict[str, Any] | None = None,
    trusted: list[str] | None = None,
) -> None:
    context = AuditContext.from_request(request, trusted)
    write_audit(
        session,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        meta=meta,
        ip=context.ip,
        user_agent=context.user_agent,
    )
