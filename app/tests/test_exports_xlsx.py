from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import load_workbook  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Answers,
    AssessmentInvites,
    AssessmentSessions,
    FinalDecisionComments,
    InterviewBookings,
    InterviewSlots,
    ReviewScores,
    SlotInterviewers,
    StageDecisions,
)
from app.services.exports.candidate_export import candidate_export_file
from app.services.exports.final_lists import final_decision_export_file
from app.tests.helpers import (
    decide,
    make_application,
    make_criterion,
    make_question,
    make_review,
    make_season,
    make_user,
)


def _open(bytes_data: bytes) -> Any:
    return load_workbook(BytesIO(bytes_data))


def test_final_decision_export_sheets_values_and_styles(db: Session) -> None:
    season = make_season(db, slug="final-export", title="ША")
    master = make_user(db, firstName="Мастер")
    criterion = make_criterion(db, season, "APPLICATION", title="Анкета", max_score=5)

    def add(name: str, outcome: str, published: bool = False) -> Any:
        user = make_user(
            db,
            firstName=name,
            lastName="Иванова",
            faculty="ЮФ",
            course="2",
            phone="+79990000000",
            telegramUsername="bot_maria",
            email=f"{name}@example.test",
        )
        application = make_application(
            db,
            season,
            user,
            status="SUBMITTED",
            firstName=name,
            lastName="Иванова",
        )
        decide(db, application, outcome, published=published)
        return application

    accepted = add("Анна", "PASSED")
    reserve = add("Мария", "RESERVE")
    add("Ольга", "REJECTED")
    make_review(db, accepted, master, "APPLICATION", scores=[(criterion, 4)])
    db.add(FinalDecisionComments(applicationId=reserve.id, authorId=master.id, body='=HYPERLINK("bad")'))
    fields = [
        make_question(db, season, label="Номер учебной группы", format_="GROUP", order=1),
        make_question(db, season, label="Размер футболки", order=2),
        make_question(db, season, label="Ссылка на ВК", format_="VK", order=3),
        make_question(db, season, label="Ник в ТГ", format_="TELEGRAM", order=4),
        make_question(db, season, label="Номер телефона", format_="PHONE", order=5),
        make_question(
            db,
            season,
            label="Ссылка на папку с выполненными заданиями",
            section="Домашнее задание",
            order=6,
            type_="SHORT_TEXT",
        ),
        make_question(db, season, label="Что тебе даст ША?", section="О тебе", order=7, type_="SHORT_TEXT"),
    ]
    db.add_all(
        [
            Answers(applicationId=reserve.id, questionId=fields[0].id, value="Ю26-3В"),
            Answers(applicationId=reserve.id, questionId=fields[1].id, value="M"),
            Answers(applicationId=reserve.id, questionId=fields[2].id, value="https://vk.ru/maria_26"),
            Answers(applicationId=reserve.id, questionId=fields[3].id, value="@maria_26"),
            Answers(applicationId=reserve.id, questionId=fields[4].id, value="+7 (999) 111-22-33"),
            Answers(
                applicationId=reserve.id,
                questionId=fields[5].id,
                value="https://drive.google.com/drive/folders/abc",
            ),
            Answers(applicationId=reserve.id, questionId=fields[6].id, value="Новые навыки"),
        ]
    )
    db.flush()

    file = final_decision_export_file(db, season.id)
    assert (file["passed"], file["reserve"]) == (1, 1)
    book = _open(file["bytes"])
    assert [sheet.title for sheet in book.worksheets] == [
        "Берём",
        "Резерв",
        "Кандидаты",
        "Ответы анкеты",
        "Домашние задания",
        "Оценки",
        "Маркеры",
        "ЦО",
        "Комментарии ЦО",
        "Собеседования",
        "Комментарии собесов",
        "Решения",
        "Комментарии итогов",
    ]
    passed = book["Берём"]
    reserve_sheet = book["Резерв"]
    assert passed.max_row == 2
    assert reserve_sheet.max_row == 2
    assert passed["B2"].value == "Иванова Анна"
    assert passed["M2"].value == 4
    assert passed["W2"].value == "Черновик"
    assert reserve_sheet["B2"].value == "Иванова Мария"
    assert reserve_sheet["E2"].value == "Ю26-3В"
    assert reserve_sheet["F2"].value == "M"
    assert reserve_sheet["G2"].value == "'+7 (999) 111-22-33"
    assert reserve_sheet["H2"].value == "https://vk.ru/maria_26"
    assert reserve_sheet["I2"].value == "https://t.me/maria_26"
    assert reserve_sheet["U2"].value == "https://drive.google.com/drive/folders/abc"
    assert reserve_sheet["V2"].value == '\'=HYPERLINK("bad")'
    assert book["Кандидаты"].max_row == 3
    assert book["Ответы анкеты"].max_row == 8
    assert book["Комментарии итогов"]["D2"].value == '\'=HYPERLINK("bad")'

    # Оформление: закрепление 1/2, шапка, ширины, автофильтр.
    assert passed.freeze_panes == "C2"
    assert passed.row_dimensions[1].height == 30
    assert passed["A1"].font.bold is True
    assert passed["A1"].font.color.rgb.endswith("FFFFFF")
    assert passed["A1"].fill.fgColor.rgb.endswith("FF242424")
    assert passed["A1"].alignment.wrap_text is True
    assert passed.column_dimensions["A"].width == 7
    assert passed.column_dimensions["B"].width == 38
    assert passed.column_dimensions["X"].width == 28
    assert passed.auto_filter.ref == "A1:X2"
    assert reserve_sheet.auto_filter.ref == "A1:X2"
    assert passed["A2"].alignment.vertical == "top"
    assert passed["A2"].fill.fgColor.rgb.endswith("FFF6F7FA") is False
    # Четвёртая строка (вторая строка данных) заливается зеброй.
    detail = book["Кандидаты"]
    assert detail.column_dimensions["A"].width == 27
    assert detail.column_dimensions["B"].width == 27
    assert detail.column_dimensions["C"].width == 42
    assert detail.freeze_panes == "C2"
    assert detail.auto_filter.ref == "A1:R3"
    assert detail["A2"].fill.fgColor.rgb.endswith("FFF6F7FA")


def test_candidate_export_file_and_safe_cells(db: Session) -> None:
    season = make_season(db, slug="backup", title="SHA")
    user = make_user(db, telegramId="123", phone="+79990000000", faculty="ФЭБ")
    master = make_user(db, firstName="Мастер", lastName="Отбора")
    application = make_application(
        db,
        season,
        user,
        status="SUBMITTED",
        firstName="Анна",
        lastName="Иванова",
    )
    question = make_question(db, season, label="Мотивация", order=1, type_="SHORT_TEXT")
    db.add(Answers(applicationId=application.id, questionId=question.id, value='=HYPERLINK("evil")'))
    criterion = make_criterion(db, season, "APPLICATION", title="Мотивация", max_score=5)
    review = make_review(db, application, master, "APPLICATION", comment="Хорошо", scores=[(criterion, 4)])
    score = db.execute(select(ReviewScores).where(ReviewScores.reviewId == review.id)).scalar_one()
    score.comment = "Развёрнутый ответ"
    session = AssessmentSessions(
        seasonId=season.id,
        title="Резерв",
        startsAt=datetime(2026, 10, 31, 12, 30),
    )
    db.add(session)
    db.flush()
    db.add(AssessmentInvites(applicationId=application.id, sessionId=session.id, attended=True, answer="GOING"))
    slot = InterviewSlots(
        seasonId=season.id,
        startsAt=datetime(2026, 11, 3, 7, 0),
        endsAt=datetime(2026, 11, 3, 7, 45),
        location="Масловка",
    )
    db.add(slot)
    db.flush()
    db.add(SlotInterviewers(slotId=slot.id, userId=master.id))
    db.add(InterviewBookings(slotId=slot.id, applicationId=application.id))
    db.add(StageDecisions(applicationId=application.id, stageKind="INTERVIEW", outcome="PASSED"))
    db.flush()

    file = candidate_export_file(db, season.id)
    assert file["candidates"] == 1
    book = _open(file["bytes"])
    assert [sheet.title for sheet in book.worksheets] == [
        "Кандидаты",
        "Ответы анкеты",
        "Домашние задания",
        "Оценки",
        "Маркеры",
        "ЦО",
        "Комментарии ЦО",
        "Собеседования",
        "Комментарии собесов",
        "Решения",
        "Комментарии итогов",
    ]
    assert book["Кандидаты"]["B2"].value == "Иванова Анна"
    assert book["Ответы анкеты"]["G2"].value == '\'=HYPERLINK("evil")'
    assert book["Оценки"]["F2"].value == 4
    assert book["Оценки"]["H2"].value == "Развёрнутый ответ"
    assert book["ЦО"]["E2"].value == "Да"
    assert book["Собеседования"]["E2"].value == "Масловка"
    assert book["Собеседования"]["C2"].value == "03.11.2026, 10:00"
    assert book["Решения"]["D2"].value == "PASSED"

    # Выборка только по переданным applicationIds.
    other_user = make_user(db)
    other_app = make_application(db, season, other_user, status="SUBMITTED")
    filtered = candidate_export_file(db, season.id, application_ids=[other_app.id])
    assert filtered["candidates"] == 1
    assert _open(filtered["bytes"])["Кандидаты"]["A2"].value == other_app.id
    empty = candidate_export_file(db, season.id, application_ids=[])
    assert empty["candidates"] == 0
    assert _open(empty["bytes"])["Кандидаты"].max_row == 1
