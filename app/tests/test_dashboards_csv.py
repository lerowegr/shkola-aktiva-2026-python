from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.services.dashboards_export import DASHBOARD_REPORTS, dashboard_csv
from app.services.reporting.timefmt import naive_utc
from app.tests.helpers import (
    book,
    decide,
    invite,
    make_assessment_session,
    make_candidate,
    make_criterion,
    make_review,
    make_season,
    make_slot,
    make_user,
)

NOW = datetime(2026, 11, 4, 9, 0, tzinfo=UTC)
NOW_NAIVE = naive_utc(NOW)


def test_all_14_dashboard_csv_reports_smoke(db: Session) -> None:
    season = make_season(db)
    master = make_user(db, firstName="Мастер")
    user, application = make_candidate(
        db,
        season,
        first_name="Анна",
        last_name="Иванова",
        faculty="МЭО",
        submitted_at=NOW_NAIVE - timedelta(days=1),
    )
    session = make_assessment_session(
        db,
        season,
        NOW_NAIVE - timedelta(days=2),
        building="Главный",
    )
    invite(db, application, session, attended=True, answer="GOING")
    slot = make_slot(db, season, NOW_NAIVE, location="Главный", master=master)
    book(db, application, slot, created_at=NOW_NAIVE - timedelta(days=1))
    criterion = make_criterion(db, season, "APPLICATION", title="Анкета", max_score=4)
    make_review(db, application, master, "APPLICATION", scores=[(criterion, 4)])
    decide(db, application, "PASSED", published=True, published_at=NOW_NAIVE)

    expected_first_lines = {
        "funnel": "Шаг;Человек",
        "seats": "День;Корпус;Слотов;Записано;Свободно",
        "not_booked": "Не ответили на приглашение на ЦО",
        "backlog": "Кандидат;Факультет;Ждёт ответа, часов;Последний ответ организаторов",
        "agreement": "Этап;Критерий;Максимум;Средний по всем;Мастер;Средний мастера;Оценок",
        "speed": "Этап;Медиана минут до первой оценки;Кандидатов с оценкой",
        "gaps": "Кандидат;Факультет;Анкета, %;ДЗ, %;ЦО, %;Собеседование, %;Разрыв, пункты",
        "final": "Итог;Кандидатов",
        "faculty": "Факультет;Отправили анкету;Прошли;Не прошли;Ждут итогов;Средний итог",
        "deliveries": "День;Ушло;Не дошло;Пропущено",
        "engagement": "Играли в мини-игры;0;партий;0",
        "today": "День;2026-11-04",
        "flow": "День;Отправили анкету;Пришли на ЦО;Собеседования;Приняты",
        "faculties": "Факультет;Отправили анкету;Пришли на ЦО;Собеседования;Приняты",
    }
    assert set(expected_first_lines) == set(DASHBOARD_REPORTS)
    for report, first_line in expected_first_lines.items():
        file = dashboard_csv(db, season.id, report, now=NOW)
        assert file is not None
        assert file["filename"] == f"sha-{report}-2026-11-04.csv"
        text = file["text"]
        assert text.startswith("\ufeff")
        assert text.endswith("\r\n")
        lines = text.lstrip("\ufeff").split("\r\n")
        assert lines[0] == first_line, (report, lines[0])
    assert dashboard_csv(db, season.id, "unknown", now=NOW) is None

    funnel = dashboard_csv(db, season.id, "funnel", now=NOW)
    assert funnel is not None
    assert "Отправили анкету;1" in funnel["text"]

    flow = dashboard_csv(db, season.id, "flow", now=NOW)
    assert flow is not None
    lines = flow["text"].lstrip("\ufeff").split("\r\n")
    # Как в исходнике: milestonesByDay получает now как from, поэтому в
    # дневные строки попадают только события текущего московского дня.
    assert "2026-11-04;0;0;1;1" in lines
    assert all(not line.startswith("2026-11-03") for line in lines)
    assert "Итого;1;1;1;1" in lines

    today = dashboard_csv(db, season.id, "today", day="2026-11-04", now=NOW)
    assert today is not None
    assert "Встречи дня" in today["text"]
    assert "да" in today["text"] or "нет" in today["text"]

    # Срез факультета применяется к CSV.
    filtered = dashboard_csv(db, season.id, "seats", faculty="МЭО", now=NOW)
    assert filtered is not None
    assert "Главный;1;1;0" in filtered["text"]
    other = dashboard_csv(db, season.id, "seats", faculty="ЮФ", now=NOW)
    assert other is not None
    assert "Главный;1;0;1" in other["text"]
    # CSV итогов по факультетам, как и исходник, фильтрует и по факультету.
    faculty_csv = dashboard_csv(db, season.id, "faculty", now=NOW)
    assert faculty_csv is not None and "МЭО;1;1;0;0;4" in faculty_csv["text"]
    other_faculty = dashboard_csv(db, season.id, "faculty", faculty="ЮФ", now=NOW)
    assert other_faculty is not None and "МЭО;" not in other_faculty["text"]
    assert user.id
