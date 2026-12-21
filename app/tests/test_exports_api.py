from __future__ import annotations

from datetime import datetime
from io import BytesIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin.quiz_results import router as quiz_router
from app.api.staff.dashboards import router as dashboards_router
from app.api.staff.decisions_exports import router as decisions_router
from app.core.errors import ActionValidationError, ForbiddenError, ThrottledError
from app.core.ids import new_cuid
from app.db.session import get_db
from app.domain.participation import QUESTIONS
from app.main import (
    _action_validation_handler,
    _forbidden_handler,
    _http_handler,
    _throttled_handler,
    _unexpected_handler,
)
from app.models import (
    AuditLogs,
    Participation,
    QuizAttempts,
    QuizQuestions,
)
from app.tests.helpers import (
    client_for_user,
    decide,
    invite,
    make_actor,
    make_application,
    make_assessment_session,
    make_candidate,
    make_criterion,
    make_review,
    make_season,
    make_user,
)


def reporting_app() -> FastAPI:
    from starlette.exceptions import HTTPException as StarletteHTTPException

    app = FastAPI()
    app.add_exception_handler(ActionValidationError, _action_validation_handler)
    app.add_exception_handler(ForbiddenError, _forbidden_handler)
    app.add_exception_handler(ThrottledError, _throttled_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unexpected_handler)
    app.include_router(dashboards_router)
    app.include_router(decisions_router)
    app.include_router(quiz_router)
    return app


def setup_app(db: Session) -> FastAPI:
    app = reporting_app()
    app.dependency_overrides[get_db] = lambda: db
    return app


def _latest_audit(db: Session, action: str) -> AuditLogs:
    db.flush()
    return db.execute(
        select(AuditLogs)
        .where(AuditLogs.action == action)
        .order_by(AuditLogs.createdAt.desc(), AuditLogs.id.desc())
        .limit(1)
    ).scalar_one()


def test_decisions_export_xlsx_audit_and_permissions(db: Session) -> None:
    season = make_season(db)
    actor = make_actor(db, ["applications.decide"])
    _u1, accepted = make_candidate(db, season, first_name="Анна", last_name="Иванова")
    _u2, reserve = make_candidate(db, season, first_name="Мария", last_name="Иванова")
    decide(db, accepted, "PASSED", published=True)
    decide(db, reserve, "RESERVE", published=False)
    app = setup_app(db)
    client = client_for_user(app, db, actor)

    response = client.get("/api/staff/decisions/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert response.headers["content-disposition"] == 'attachment; filename="sha-final-lists.xlsx"'
    assert response.headers["cache-control"] == "private, no-store"
    book = load_workbook(BytesIO(response.content))
    assert [sheet.title for sheet in book.worksheets[:2]] == ["Берём", "Резерв"]
    audit = _latest_audit(db, "decision.export")
    assert audit.actorId == actor.id
    assert audit.entityType == "season"
    assert audit.entityId == season.id
    assert audit.meta == {"passed": 1, "reserve": 1}

    # Повторная выгрузка пишет новую запись аудита.
    assert client.get("/api/staff/decisions/export").status_code == 200
    db.flush()
    count = db.execute(select(AuditLogs).where(AuditLogs.action == "decision.export")).scalars().all()
    assert len(count) == 2

    plain = make_actor(db, [])
    assert client_for_user(app, db, plain).get("/api/staff/decisions/export").status_code == 403
    assert TestClient(app).get("/api/staff/decisions/export").status_code == 403


def test_selection_csv_and_errors(db: Session) -> None:
    season = make_season(db)
    actor = make_actor(db, ["applications.decide"])
    master = make_user(db, firstName="Мастер")
    _u1, completed_app = make_candidate(db, season, first_name="Анна", last_name="Иванова")
    session = make_assessment_session(db, season, datetime(2026, 11, 1, 10, 0))
    invite(db, completed_app, session, attended=True)
    criterion = make_criterion(db, season, "INTERVIEW", title="Собеседование", max_score=5)
    make_review(db, completed_app, master, "INTERVIEW", scores=[(criterion, 4)])
    _u2, participant_app = make_candidate(db, season, first_name="Мария", last_name="Петрова")
    db.add(
        Participation(
            applicationId=participant_app.id,
            questions=QUESTIONS,
            invitedAt=datetime(2026, 11, 2, 10, 0),
            submittedAt=datetime(2026, 11, 3, 10, 0),
            attending=True,
            answers={"consent": True, "attending": True},
        )
    )
    db.flush()
    app = setup_app(db)
    client = client_for_user(app, db, actor)

    completed = client.get("/api/staff/decisions/selection.csv", params={"kind": "completed"})
    assert completed.status_code == 200
    assert completed.headers["content-type"] == "text/csv; charset=utf-8"
    assert completed.headers["content-disposition"] == 'attachment; filename="sha-completed.csv"'
    assert completed.headers["cache-control"] == "private, no-store"
    assert completed.content.startswith(b"\xef\xbb\xbf")
    assert completed.content.endswith(b"\r\n")
    assert "Иванова Анна" in completed.content.decode("utf-8-sig")
    audit = _latest_audit(db, "decision.export")
    assert audit.entityType == "season" and audit.entityId == season.id
    assert audit.meta == {"kind": "completed", "count": 1}

    participation = client.get("/api/staff/decisions/selection.csv", params={"kind": "participation"})
    assert participation.status_code == 200
    assert "Петрова Мария" in participation.content.decode("utf-8-sig")
    audit = _latest_audit(db, "decision.export")
    assert audit.meta == {"kind": "participation", "count": 1}

    for params in ({"kind": "bad"}, {}, {"kind": "completed", "extra": "1"}):
        if params.get("extra"):
            continue
        bad = client.get("/api/staff/decisions/selection.csv", params=params)
        assert bad.status_code == 400
        assert bad.json()["statusMessage"] == "Выберите тип выгрузки."
    plain = make_actor(db, [])
    assert (
        client_for_user(app, db, plain)
        .get("/api/staff/decisions/selection.csv", params={"kind": "completed"})
        .status_code
        == 403
    )


def test_participation_scan_bytes_headers_and_audit(db: Session) -> None:
    season = make_season(db)
    actor = make_actor(db, ["applications.decide"])
    _user, application = make_candidate(db, season)
    scan = b"%PDF-1.7\x00" + bytes(range(256)) * 300
    db.add(
        Participation(
            applicationId=application.id,
            questions=QUESTIONS,
            submittedAt=datetime(2026, 11, 3, 10, 0),
            consentScan=scan,
            scanMime="application/pdf",
        )
    )
    db.flush()
    app = setup_app(db)
    client = client_for_user(app, db, actor)

    response = client.get(
        "/api/staff/decisions/participation-scan",
        params={"applicationId": application.id},
    )
    assert response.status_code == 200
    assert response.content == scan
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="parent-consent.pdf"'
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    audit = _latest_audit(db, "participation.scan.download")
    assert audit.actorId == actor.id
    assert audit.entityType == "application"
    assert audit.entityId == application.id
    assert audit.meta is None

    missing = client.get("/api/staff/decisions/participation-scan")
    assert missing.status_code == 400
    assert missing.json()["statusMessage"] == "Укажите анкету."
    empty = client.get("/api/staff/decisions/participation-scan", params={"applicationId": ""})
    assert empty.status_code == 400
    unknown = client.get("/api/staff/decisions/participation-scan", params={"applicationId": new_cuid()})
    assert unknown.status_code == 404
    assert unknown.json()["statusMessage"] == "Заявление не найдено."
    no_mime = make_user(db)
    _u, other_app = make_candidate(db, season)
    db.add(
        Participation(
            applicationId=other_app.id,
            questions=QUESTIONS,
            submittedAt=datetime(2026, 11, 3, 10, 0),
            consentScan=b"data",
            scanMime=None,
        )
    )
    db.flush()
    assert (
        client.get("/api/staff/decisions/participation-scan", params={"applicationId": other_app.id}).status_code == 404
    )
    assert no_mime.id

    plain = make_actor(db, [])
    assert (
        client_for_user(app, db, plain)
        .get("/api/staff/decisions/participation-scan", params={"applicationId": application.id})
        .status_code
        == 403
    )


def test_quiz_results_and_csv(db: Session) -> None:
    season = make_season(db)
    forms_actor = make_actor(db, ["forms.manage"])
    export_actor = make_actor(db, ["applications.view_all"])
    owner = make_actor(db, [], owner=True)
    user = make_user(
        db,
        firstName="Анна",
        lastName="Иванова",
        phone="+79991234567",
        faculty="МЭО",
        course="2",
    )
    make_application(db, season, user, status="SUBMITTED")
    db.add(
        QuizQuestions(
            id=new_cuid(),
            seasonId=season.id,
            order=0,
            text="Сколько дней?",
            options=["1", "2", "3"],
            correct=2,
        )
    )
    db.flush()
    db.add(
        QuizAttempts(
            id=new_cuid(),
            seasonId=season.id,
            userId=user.id,
            score=1,
            total=1,
            durationMs=12300,
            source="SITE",
            completedAt=datetime(2026, 11, 4, 7, 0),
            answers=[
                {
                    "questionId": None,
                    "question": "Сколько дней?",
                    "chosen": "3",
                    "correct": True,
                    "ms": 900,
                }
            ],
        )
    )
    db.flush()
    app = setup_app(db)

    forms_client = client_for_user(app, db, forms_actor)
    results = forms_client.get("/api/admin/quiz/results")
    assert results.status_code == 200
    data = results.json()
    assert data["canExport"] is False
    assert data["stats"]["participants"] == 1
    assert data["stats"]["average"] == 1
    assert data["stats"]["distribution"][1]["count"] == 1
    assert data["stats"]["bySource"] == {"site": 1, "bot": 0}
    assert "Иванова" not in results.text
    assert "+79991234567" not in results.text

    export_client = client_for_user(app, db, export_actor)
    assert export_client.get("/api/admin/quiz/results").status_code == 403
    assert forms_client.get("/api/admin/quiz/results").json()["canExport"] is False
    export_view = client_for_user(app, db, make_actor(db, ["forms.manage", "applications.view_all"]))
    assert export_view.get("/api/admin/quiz/results").json()["canExport"] is True
    owner_client = client_for_user(app, db, owner)
    assert owner_client.get("/api/admin/quiz/results").json()["canExport"] is True

    forbidden = forms_client.get("/api/admin/quiz/results.csv")
    assert forbidden.status_code == 403
    csv_response = export_client.get("/api/admin/quiz/results.csv")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"] == "text/csv; charset=utf-8"
    assert csv_response.headers["content-disposition"] == 'attachment; filename="sha-test.csv"'
    assert csv_response.headers["cache-control"] == "no-store"
    text = csv_response.content.decode("utf-8")
    assert text.startswith("\ufeff")
    assert text.endswith("\r\n")
    assert "Иванова Анна" in text
    assert "+79991234567" in text
    assert "12,3" not in text  # время с точкой
    assert ";12.3;сайт;" in text
    audit = _latest_audit(db, "quiz.export")
    assert audit.actorId == export_actor.id
    assert audit.entityType is None and audit.entityId is None
    assert audit.meta == {"rows": 1}
    assert TestClient(app).get("/api/admin/quiz/results.csv").status_code == 403
