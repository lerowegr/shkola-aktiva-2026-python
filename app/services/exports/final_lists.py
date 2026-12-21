"""Итоговые списки «Берём» и «Резерв» — порт ``final-export.ts``."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.decisions.decisions import rank_final
from app.models import (
    Answers,
    Applications,
    FormQuestions,
    InterviewBookings,
    InterviewSlots,
    Users,
)
from app.services.exports.candidate_export import candidate_export_file
from app.services.exports.common import add_sheet, answer_text, create_workbook, telegram_page
from app.services.reporting.timefmt import bot_when

HEADINGS = [
    "№",
    "ФИО",
    "Факультет",
    "Курс",
    "Учебная группа",
    "Размер футболки",
    "Номер телефона",
    "Страница ВК",
    "Страница Telegram",
    "Telegram в боте",
    "Почта",
    "Студенческий билет",
    "Анкета",
    "ДЗ",
    "ЦО",
    "Собеседование",
    "Итоговый балл",
    "Явка на ЦО",
    "Дата собеседования",
    "Корпус собеседования",
    "Ссылка на ДЗ",
    "Последний комментарий",
    "Статус итога",
    "ID анкеты",
]
WIDTHS = [7, 38, 18, 12, 22, 18, 23, 35, 35, 25, 30, 20, 12, 12, 12, 18, 17, 16, 24, 25, 44, 50, 18, 28]


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def _stage_score(row: dict[str, Any], stage: str) -> int | float | str:
    for part in row.get("parts") or []:
        if part.get("stage") == stage:
            average = part.get("average")
            return "" if average is None else average
    return ""


def _answer_from(answers: dict[str, str], question_id: str | None) -> str:
    return answers.get(question_id, "") if question_id else ""


def final_decision_export_file(session: Session, season_id: str) -> dict[str, Any]:
    all_rows = rank_final(session, season_id)
    rows = [row for row in all_rows if row.get("decision") in ("PASSED", "RESERVE")]
    ids = [row["id"] for row in rows]

    questions = session.execute(
        select(
            FormQuestions.id,
            FormQuestions.label,
            FormQuestions.section,
            FormQuestions.format,
        )
        .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
        .order_by(FormQuestions.order.asc(), FormQuestions.id.asc())
    ).all()

    conditions: list[Any] = [Applications.seasonId == season_id]
    if ids:
        conditions.append(Applications.id.in_(ids))
    else:
        conditions.append(Applications.id.in_([""]))
    applications = session.execute(
        select(
            Applications.id,
            Applications.studentId,
            Users.course,
            Users.phone,
            Users.email,
            Users.studentId.label("user_student_id"),
        )
        .join(Users, Users.id == Applications.userId)
        .where(*conditions)
    ).all()
    details_by_id = {app.id: app for app in applications}
    app_ids = list(details_by_id)
    answers_by_app: dict[str, dict[str, str]] = defaultdict(dict)
    if app_ids:
        for app_id, question_id, value in session.execute(
            select(Answers.applicationId, Answers.questionId, Answers.value).where(Answers.applicationId.in_(app_ids))
        ).all():
            answers_by_app[app_id][question_id] = answer_text(value)
    bookings_by_app: dict[str, Any] = {}
    if app_ids:
        for booking_row in session.execute(
            select(
                InterviewBookings.applicationId,
                InterviewBookings.id,
                InterviewSlots.startsAt,
                InterviewSlots.location,
            )
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .where(
                InterviewBookings.applicationId.in_(app_ids),
                InterviewBookings.cancelledAt.is_(None),
            )
            .order_by(InterviewBookings.createdAt.asc(), InterviewBookings.id.asc())
        ).all():
            bookings_by_app.setdefault(booking_row.applicationId, booking_row)

    def find_question(predicate: Any) -> str | None:
        for question in questions:
            if predicate(question):
                return str(question.id)
        return None

    field_group = find_question(
        lambda question: (
            _val(question.format) == "GROUP"
            or re.search("номер учебной группы", question.label, re.IGNORECASE) is not None
        )
    )
    field_shirt = find_question(lambda question: re.search("размер.*футбол", question.label, re.IGNORECASE) is not None)
    field_phone = find_question(lambda question: _val(question.format) == "PHONE")
    field_vk = find_question(lambda question: _val(question.format) == "VK")
    field_telegram = find_question(lambda question: _val(question.format) == "TELEGRAM")
    field_homework = find_question(
        lambda question: (
            re.search("домашн", question.section, re.IGNORECASE) is not None
            and re.search("ссылка|папк", question.label, re.IGNORECASE) is not None
        )
    )

    book = create_workbook()
    for outcome, title in (("PASSED", "Берём"), ("RESERVE", "Резерв")):
        selected = [rank_row for rank_row in rows if rank_row.get("decision") == outcome]
        sheet_rows: list[list[Any]] = []
        for index, rank_row in enumerate(selected):
            app = details_by_id.get(rank_row["id"])
            answers = answers_by_app.get(rank_row["id"], {})

            username = rank_row.get("telegramUsername")
            telegram = _answer_from(answers, field_telegram) or (f"@{username}" if username else "")
            booking = bookings_by_app.get(rank_row["id"])
            app_student_id = app.studentId if app is not None else None
            user_student_id = app.user_student_id if app is not None else None
            student_id = app_student_id if app_student_id is not None else user_student_id
            values = [
                index + 1,
                rank_row.get("name"),
                rank_row.get("faculty"),
                app.course if app is not None else None,
                _answer_from(answers, field_group),
                _answer_from(answers, field_shirt),
                _answer_from(answers, field_phone) or (app.phone if app is not None else None),
                _answer_from(answers, field_vk),
                telegram_page(telegram),
                f"@{username}" if username else "",
                app.email if app is not None else None,
                student_id,
                _stage_score(rank_row, "APPLICATION"),
                _stage_score(rank_row, "HOMEWORK"),
                _stage_score(rank_row, "ASSESSMENT"),
                _stage_score(rank_row, "INTERVIEW"),
                rank_row.get("average") if rank_row.get("average") is not None else "",
                "Да" if rank_row.get("assessmentPassed") else "Нет",
                bot_when(booking.startsAt) if booking is not None and booking.startsAt is not None else "",
                booking.location if booking is not None else None,
                _answer_from(answers, field_homework),
                rank_row.get("latestComment"),
                "Опубликовано" if rank_row.get("published") else "Черновик",
                rank_row["id"],
            ]
            sheet_rows.append(values)
        add_sheet(book, title, HEADINGS, sheet_rows, widths=WIDTHS, detail=False)

    detail = candidate_export_file(session, season_id, application_ids=ids, workbook=book)
    return {
        "bytes": detail["bytes"],
        "passed": sum(1 for row in rows if row.get("decision") == "PASSED"),
        "reserve": sum(1 for row in rows if row.get("decision") == "RESERVE"),
    }
