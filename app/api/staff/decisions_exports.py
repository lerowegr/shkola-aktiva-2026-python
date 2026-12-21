"""Выгрузки решений: XLSX итоговых списков, CSV выборок и скан согласия."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.db.session import get_db
from app.domain.users.actor import CurrentUser
from app.models import Applications, Participation
from app.services.exports.final_lists import final_decision_export_file
from app.services.exports.selection import selection_csv

router = APIRouter()


@router.get("/api/staff/decisions/export")
def decisions_export(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> Response:
    season_id = require_current_season_id(session)
    file = final_decision_export_file(session, season_id)
    audit(
        request,
        session,
        actor_id=actor.id,
        action="decision.export",
        entity_type="season",
        entity_id=season_id,
        meta={"passed": file["passed"], "reserve": file["reserve"]},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return Response(
        content=file["bytes"],
        headers={
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "content-disposition": 'attachment; filename="sha-final-lists.xlsx"',
            "cache-control": "private, no-store",
        },
    )


@router.get("/api/staff/decisions/selection.csv")
def selection_csv_get(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> Response:
    season_id = require_current_season_id(session)
    values = request.query_params.getlist("kind")
    kind = values[0] if len(values) == 1 else ""
    if kind not in ("completed", "participation"):
        raise HTTPException(status_code=400, detail="Выберите тип выгрузки.")
    file = selection_csv(session, season_id, kind)
    audit(
        request,
        session,
        actor_id=actor.id,
        action="decision.export",
        entity_type="season",
        entity_id=season_id,
        meta={"kind": kind, "count": file["count"]},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return Response(
        content=file["text"].encode("utf-8"),
        headers={
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="sha-{kind}.csv"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/api/staff/decisions/participation-scan")
def participation_scan(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> Response:
    season_id = require_current_season_id(session)
    values = request.query_params.getlist("applicationId")
    application_id = values[0] if len(values) == 1 else ""
    if not application_id:
        raise HTTPException(status_code=400, detail="Укажите анкету.")
    row = session.execute(
        select(Participation.consentScan, Participation.scanMime)
        .join(Applications, Applications.id == Participation.applicationId)
        .where(
            Participation.applicationId == application_id,
            Applications.seasonId == season_id,
            Participation.submittedAt.is_not(None),
        )
    ).first()
    if row is None or not row.consentScan or not row.scanMime:
        raise HTTPException(status_code=404, detail="Заявление не найдено.")
    scan_bytes = bytes(row.consentScan)
    scan_mime = str(row.scanMime)
    extensions = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}
    audit(
        request,
        session,
        actor_id=actor.id,
        action="participation.scan.download",
        entity_type="application",
        entity_id=application_id,
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return Response(
        content=scan_bytes,
        headers={
            "Content-Type": scan_mime,
            "Content-Disposition": f'attachment; filename="parent-consent.{extensions.get(scan_mime, "bin")}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
