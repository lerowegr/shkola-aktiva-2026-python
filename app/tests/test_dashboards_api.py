from __future__ import annotations

from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin.quiz_results import router as quiz_router
from app.api.staff.dashboards import router as dashboards_router
from app.api.staff.decisions_exports import router as decisions_router
from app.core.errors import ActionValidationError, ForbiddenError, ThrottledError
from app.db.session import get_db
from app.main import (
    _action_validation_handler,
    _forbidden_handler,
    _http_handler,
    _throttled_handler,
    _unexpected_handler,
)
from app.models import AuditLogs, Userstatus
from app.services.dashboards_export import DASHBOARD_REPORTS
from app.services.reporting.timefmt import msk_day_key
from app.tests.helpers import (
    client_for_user,
    make_actor,
    make_candidate,
    make_question,
    make_season,
)


def reporting_app() -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(ActionValidationError, _action_validation_handler)
    app.add_exception_handler(ForbiddenError, _forbidden_handler)
    app.add_exception_handler(ThrottledError, _throttled_handler)
    app.add_exception_handler(Exception, _unexpected_handler)
    from starlette.exceptions import HTTPException as StarletteHTTPException

    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.include_router(dashboards_router)
    app.include_router(decisions_router)
    app.include_router(quiz_router)
    return app


def setup_app(db: Session) -> FastAPI:
    app = reporting_app()
    app.dependency_overrides[get_db] = lambda: db
    return app


def test_dashboards_json_payload_filters_and_validation(db: Session) -> None:
    season = make_season(db)
    actor = make_actor(db, ["dashboards.view"])
    make_candidate(db, season, faculty="МЭО")
    make_question(
        db,
        season,
        label="Как ты узнал об отборе?",
        order=1,
        options=["ВК", "Друзья"],
        section="Контакты",
    )
    app = setup_app(db)
    client = client_for_user(app, db, actor)
    audit_before = db.execute(select(func.count()).select_from(AuditLogs)).scalar_one()

    response = client.get("/api/staff/dashboards", params={"faculty": "none", "course": "2"})
    assert response.status_code == 200
    payload = response.json()
    expected_keys = {
        "funnel",
        "daily",
        "stages",
        "breakdowns",
        "channels",
        "games",
        "assessment",
        "interviews",
        "today",
        "seats",
        "backlog",
        "agreement",
        "speed",
        "gaps",
        "final",
        "faculties",
        "waiting",
        "deliveries",
        "activity",
        "sourceOptions",
        "milestones",
        "masters",
        "masterDays",
    }
    assert set(payload) == expected_keys
    assert set(payload["stages"]) == {"APPLICATION", "HOMEWORK", "INTERVIEW"}
    assert payload["masterDays"] == []
    assert payload["sourceOptions"] == ["ВК", "Друзья"]
    assert payload["funnel"][0]["key"] == "registered"
    assert isinstance(payload["daily"], list) and len(payload["daily"]) == 30
    assert isinstance(payload["deliveries"]["days"], list) and len(payload["deliveries"]["days"]) == 14

    # Неизвестный факультет превращается в «все», а не в ошибку.
    ok = client.get("/api/staff/dashboards", params={"faculty": "НЕТ"})
    assert ok.status_code == 200
    # Валидные параметры периода и мастера проходят.
    ok = client.get(
        "/api/staff/dashboards",
        params={
            "assessmentDay": "2026-11-01",
            "interviewDay": "2026-11-02",
            "day": "2026-11-03",
            "building": "Главный",
            "master": actor.id,
            "from": "2026-10-01",
            "to": "2026-11-04",
        },
    )
    assert ok.status_code == 200
    assert isinstance(ok.json()["masterDays"], list)

    for params in (
        {"day": "2026-11-4"},
        {"assessmentDay": "not-a-date"},
        {"interviewDay": "2026/11/01"},
        {"master": "not-a-cuid"},
        {"from": "2026-1-1"},
        {"faculty": "x" * 21},
        {"course": "x" * 9},
        {"source": "x" * 81},
        {"building": "x" * 101},
    ):
        bad = client.get("/api/staff/dashboards", params=params)
        assert bad.status_code == 400, params

    audit_after = db.execute(select(func.count()).select_from(AuditLogs)).scalar_one()
    assert audit_after == audit_before


def test_dashboards_permissions(db: Session) -> None:
    make_season(db)
    app = setup_app(db)
    anonymous = TestClient(app)
    assert anonymous.get("/api/staff/dashboards").status_code == 403

    plain = make_actor(db, [])
    assert client_for_user(app, db, plain).get("/api/staff/dashboards").status_code == 403

    blocked = make_actor(db, ["dashboards.view"])
    blocked.status = Userstatus.BLOCKED
    db.flush()
    assert client_for_user(app, db, blocked).get("/api/staff/dashboards").status_code == 403

    owner = make_actor(db, [], owner=True)
    assert client_for_user(app, db, owner).get("/api/staff/dashboards").status_code == 200


def test_dashboards_csv_export_headers_and_errors(db: Session) -> None:
    season = make_season(db)
    actor = make_actor(db, ["dashboards.view"])
    make_candidate(db, season)
    app = setup_app(db)
    client = client_for_user(app, db, actor)
    today = msk_day_key(datetime.now(UTC))

    for report in DASHBOARD_REPORTS:
        response = client.get("/api/staff/dashboards/export", params={"report": report})
        assert response.status_code == 200, report
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert response.headers["content-disposition"] == f'attachment; filename="sha-{report}-{today}.csv"'
        assert response.headers["cache-control"] == "no-store"
        assert response.content.startswith(b"\xef\xbb\xbf")
        assert response.content.endswith(b"\r\n")

    for params in (
        {"report": "unknown"},
        {},
        {"report": "funnel", "day": "2026-11-4"},
        {"report": "funnel", "faculty": "x" * 21},
        {"report": "funnel", "course": "x" * 9},
    ):
        bad = client.get("/api/staff/dashboards/export", params=params)
        assert bad.status_code == 400, params
        assert bad.json()["statusMessage"] == "Неизвестный отчёт"

    plain = make_actor(db, [])
    forbidden = client_for_user(app, db, plain).get("/api/staff/dashboards/export", params={"report": "funnel"})
    assert forbidden.status_code == 403
