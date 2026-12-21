"""Итоги «Теста про ША»: JSON без персональных данных и CSV по праву."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser
from app.services.exports.quiz import quiz_results_csv, test_overview

router = APIRouter()


@router.get("/api/admin/quiz/results")
def quiz_results_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    return JSONResponse(
        json_ready(
            {
                "stats": test_overview(session, season_id),
                "canExport": can(actor, "applications.view_all"),
            }
        )
    )


@router.get("/api/admin/quiz/results.csv")
def quiz_results_csv_get(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.view_all"))],
) -> Response:
    season_id = require_current_season_id(session)
    file = quiz_results_csv(session, season_id)
    audit(
        request,
        session,
        actor_id=actor.id,
        action="quiz.export",
        meta={"rows": file["rows"]},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return Response(
        content=file["text"].encode("utf-8"),
        headers={
            "content-type": "text/csv; charset=utf-8",
            "content-disposition": 'attachment; filename="sha-test.csv"',
            "cache-control": "no-store",
        },
    )
