"""Дашборды: единый JSON и CSV-выгрузки отчётов."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.profile.faculty import parse_faculty_filter
from app.domain.users.actor import CurrentUser
from app.services.dashboards import dashboard_payload
from app.services.dashboards_export import DASHBOARD_REPORTS, dashboard_csv

router = APIRouter()

DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
CUID_RE = re.compile(r"^[cC][0-9a-z]{6,}$")


def _query_value(request: Request, name: str) -> str:
    values = request.query_params.getlist(name)
    if len(values) > 1:
        raise HTTPException(status_code=400, detail="Неверные параметры запроса.")
    return values[0] if values else ""


def _validate_date(raw: str) -> str:
    if raw and not DATE_RE.fullmatch(raw):
        raise HTTPException(status_code=400, detail="Неверные параметры запроса.")
    return raw


def _parse_day_start(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}T00:00:00+03:00").astimezone(UTC)


def _parse_day_end(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}T23:59:59+03:00").astimezone(UTC)


@router.get("/api/staff/dashboards")
def dashboards_get(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("dashboards.view"))],
) -> JSONResponse:
    faculty_raw = _query_value(request, "faculty")
    course = _query_value(request, "course")
    source = _query_value(request, "source")
    assessment_day = _query_value(request, "assessmentDay")
    interview_day = _query_value(request, "interviewDay")
    day = _query_value(request, "day")
    building = _query_value(request, "building")
    master = _query_value(request, "master")
    from_raw = _query_value(request, "from")
    to_raw = _query_value(request, "to")

    if len(faculty_raw) > 20 or len(course) > 8 or len(source) > 80 or len(building) > 100:
        raise HTTPException(status_code=400, detail="Неверные параметры запроса.")
    for value in (assessment_day, interview_day, day, from_raw, to_raw):
        _validate_date(value)
    if master and not CUID_RE.fullmatch(master):
        raise HTTPException(status_code=400, detail="Неверные параметры запроса.")

    faculty = parse_faculty_filter(faculty_raw)
    season_id = require_current_season_id(session)
    now = datetime.now(UTC)
    start = _parse_day_start(from_raw) if from_raw else now - timedelta(days=30)
    end = _parse_day_end(to_raw) if to_raw else now
    payload = dashboard_payload(
        session,
        season_id,
        faculty=faculty,
        course=course,
        source=source,
        assessment_day=assessment_day,
        interview_day=interview_day,
        day=day,
        building=building,
        master=master,
        from_=start,
        to=end,
        now=now,
    )
    return JSONResponse(json_ready(payload))


@router.get("/api/staff/dashboards/export")
def dashboards_export(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("dashboards.view"))],
) -> Response:
    def raw(name: str) -> tuple[bool, str]:
        values = request.query_params.getlist(name)
        if not values:
            return True, ""
        if len(values) > 1:
            return False, ""
        return True, values[0]

    report_ok, report = raw("report")
    faculty_ok, faculty_raw = raw("faculty")
    course_ok, course = raw("course")
    day_ok, day = raw("day")
    valid = (
        report_ok
        and faculty_ok
        and course_ok
        and day_ok
        and report in DASHBOARD_REPORTS
        and len(faculty_raw) <= 20
        and len(course) <= 8
        and (day == "" or DATE_RE.fullmatch(day) is not None)
    )
    if not valid:
        raise HTTPException(status_code=400, detail="Неизвестный отчёт")
    season_id = require_current_season_id(session)
    file = dashboard_csv(
        session,
        season_id,
        report,
        faculty=parse_faculty_filter(faculty_raw),
        course=course,
        day=day,
        now=datetime.now(UTC),
    )
    if file is None:
        raise HTTPException(status_code=404, detail="Отчёт не найден")
    return Response(
        content=file["text"].encode("utf-8"),
        headers={
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{file["filename"]}"',
            "Cache-Control": "no-store",
        },
    )
