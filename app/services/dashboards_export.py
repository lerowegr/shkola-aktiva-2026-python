"""CSV дашбордов — порт ``lib/dashboards-export.ts``."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.services import dashboards as dash
from app.services.reporting.timefmt import js_string, msk_day_key, now_utc

DASHBOARD_REPORTS: dict[str, str] = {
    "funnel": "Воронка",
    "seats": "Свободные места на собеседования",
    "not_booked": "Не записавшиеся",
    "backlog": "Долги по переписке",
    "agreement": "Согласованность мастеров",
    "speed": "Скорость обработки",
    "gaps": "Разрывы баллов",
    "final": "Итоговые баллы",
    "faculty": "Итоги по факультетам",
    "deliveries": "Уведомления по дням",
    "engagement": "Вовлечённость",
    "today": "Сейчас",
    "flow": "Кто когда проходил",
    "faculties": "Факультеты по этапам",
}

STAGE_LABELS = {
    "APPLICATION": "Анкета",
    "HOMEWORK": "Домашнее задание",
    "INTERVIEW": "Собеседование",
}
PART_LABELS = {
    "APPLICATION": "Анкета",
    "HOMEWORK": "ДЗ",
    "ASSESSMENT": "ЦО",
    "INTERVIEW": "Собеседование",
}
CATEGORY_LABELS = {
    "SELECTION": "Отбор",
    "MESSAGES": "Сообщения",
    "REVIEW": "Оценка",
    "SYSTEM": "Важное",
}


def csv_escape(value: Any) -> str:
    text = "" if value is None else js_string(value)
    return '"' + text.replace('"', '""') + '"' if re.search(r'[";\n]', text) else text


def csv(rows: list[list[Any]]) -> str:
    return "\ufeff" + "\r\n".join(";".join(csv_escape(value) for value in row) for row in rows) + "\r\n"


def _faculty_label(value: str | None) -> str:
    return value if value is not None else "Не указан"


Builder = Callable[[Session, str, dict[str, str], datetime], list[list[Any]] | None]


def _milestones(
    session: Session,
    season_id: str,
    filters: dict[str, str],
    now: datetime,
    *,
    from_: datetime | None = None,
    to: datetime | None = None,
) -> dict[str, Any]:
    return dash.milestones_by_day(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        course=filters.get("course", ""),
        building="",
        from_=from_ if from_ is not None else now - timedelta(days=30),
        to=to if to is not None else now,
        now=now,
    )


def _flow(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    # В исходнике вызов milestonesByDay(seasonId, filters, now) передаёт now
    # третьим аргументом from, поэтому в CSV попадают только события текущего
    # московского дня (итоги при этом считаются по всем заявкам сезона).
    report = _milestones(session, season_id, filters, now, from_=now, to=now)
    return [
        ["День", "Отправили анкету", "Пришли на ЦО", "Собеседования", "Приняты"],
        *[
            [row["day"], row["submitted"], row["assessment"], row["interviews"], row["accepted"]]
            for row in report["days"]
        ],
        [],
        [
            "Итого",
            report["totals"]["submitted"],
            report["totals"]["assessment"],
            report["totals"]["interviews"],
            report["totals"]["accepted"],
        ],
    ]


def _faculties(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = _milestones(session, season_id, filters, now)
    return [
        ["Факультет", "Отправили анкету", "Пришли на ЦО", "Собеседования", "Приняты"],
        *[
            [_faculty_label(row["faculty"]), row["submitted"], row["assessment"], row["interviews"], row["accepted"]]
            for row in report["faculties"]
        ],
        [],
        ["По корпусам"],
        ["Корпус", "Явка на ЦО", "Собеседования"],
        *[[row["building"], row["assessment"], row["interviews"]] for row in report["buildings"]],
    ]


def _funnel(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    steps = dash.funnel(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        course=filters.get("course", ""),
    )
    return [["Шаг", "Человек"], *[[step["label"], step["count"]] for step in steps]]


def _seats(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.free_seats(session, season_id, faculty=filters.get("faculty", ""))
    return [
        ["День", "Корпус", "Слотов", "Записано", "Свободно"],
        *[
            [
                row["day"],
                row["location"],
                row["slots"],
                row["booked"],
                max(0, row["slots"] - row["booked"]),
            ]
            for row in report["rows"]
        ],
        [],
        ["Отправили анкету, но не записались", report["notBooked"]],
        ["Из них могут записаться (были на ЦО)", report["eligibleNotBooked"]],
    ]


def _not_booked(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.not_booked(session, season_id, faculty=filters.get("faculty", ""), now=now)
    return [
        ["Не ответили на приглашение на ЦО"],
        ["Кандидат", "Факультет"],
        *[[row["name"], _faculty_label(row["faculty"])] for row in report["assessment"]["rows"]],
        [],
        ["Были на ЦО, но не записались на собеседование"],
        ["Кандидат", "Факультет", "Дней до последнего дня собеседований"],
        *[[row["name"], _faculty_label(row["faculty"]), row.get("daysLeft")] for row in report["interview"]["rows"]],
    ]


def _backlog(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.message_backlog(session, season_id, faculty=filters.get("faculty", ""), now=now)
    return [
        ["Кандидат", "Факультет", "Ждёт ответа, часов", "Последний ответ организаторов"],
        *[
            [row["name"], _faculty_label(row["faculty"]), row["waitingHours"], row["lastByStaff"] or "ответа не было"]
            for row in report["rows"]
        ],
    ]


def _agreement(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.reviewer_agreement(session, season_id)
    rows: list[list[Any]] = [["Этап", "Критерий", "Максимум", "Средний по всем", "Мастер", "Средний мастера", "Оценок"]]
    for stage in ("APPLICATION", "HOMEWORK", "INTERVIEW"):
        for criterion in report[stage]:
            for reviewer in criterion["reviewers"]:
                rows.append(
                    [
                        STAGE_LABELS[stage],
                        criterion["title"],
                        criterion["maxScore"],
                        criterion["overall"],
                        reviewer["name"],
                        reviewer["mean"],
                        reviewer["n"],
                    ]
                )
            if not criterion["reviewers"]:
                rows.append(
                    [
                        STAGE_LABELS[stage],
                        criterion["title"],
                        criterion["maxScore"],
                        criterion["overall"],
                        "—",
                        None,
                        0,
                    ]
                )
    return rows


def _speed(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.speed(session, season_id)
    return [
        ["Этап", "Медиана минут до первой оценки", "Кандидатов с оценкой"],
        *[[STAGE_LABELS[stage["stage"]], stage["medianMinutes"], stage["samples"]] for stage in report["stages"]],
        [],
        ["От записи до собеседования, часов (медиана)", report["bookingLeadHours"], report["bookingSamples"]],
    ]


def _gaps(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.score_gaps(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        course=filters.get("course", ""),
    )
    return [
        ["Кандидат", "Факультет", "Анкета, %", "ДЗ, %", "ЦО, %", "Собеседование, %", "Разрыв, пункты"],
        *[
            [
                row["name"],
                _faculty_label(row["faculty"]),
                row["application"],
                row["homework"],
                row["assessment"],
                row["interview"],
                row["gap"],
            ]
            for row in report["rows"]
        ],
    ]


def _final(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.final_scores(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        course=filters.get("course", ""),
    )
    return [
        ["Итог", "Кандидатов"],
        *[[index, count] for index, count in enumerate(report["histogram"]) if count],
        [],
        ["Средний балл по этапам"],
        ["Этап", "Средний", "Максимум"],
        *[[PART_LABELS[part["stage"]], part["mean"], part["max"]] for part in report["stageMeans"]],
        [],
        ["Итог посчитан у", report["count"], "средний", report["mean"]],
        ["Прошли (опубликовано)", report["accepted"]],
        ["Не прошли (опубликовано)", report["rejected"]],
    ]


def _faculty(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    rows = dash.faculty_outcomes(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        course=filters.get("course", ""),
    )
    return [
        ["Факультет", "Отправили анкету", "Прошли", "Не прошли", "Ждут итогов", "Средний итог"],
        *[
            [
                _faculty_label(row["faculty"]),
                row["submitted"],
                row["accepted"],
                row["rejected"],
                row["pending"],
                row["meanFinal"],
            ]
            for row in rows
        ],
    ]


def _deliveries(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.deliveries(session, season_id, 14, now)
    return [
        ["День", "Ушло", "Не дошло", "Пропущено"],
        *[[row["day"], row["sent"], row["failed"], row["skipped"]] for row in report["days"]],
        [],
        ["Тема", "Создано", "Ушло", "Не дошло"],
        *[
            [CATEGORY_LABELS.get(row["category"], row["category"]), row["created"], row["sent"], row["failed"]]
            for row in report["categories"]
        ],
    ]


def _engagement(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    report = dash.engagement(session, season_id, now)
    return [
        ["Играли в мини-игры", report["games"]["players"], "партий", report["games"]["plays"]],
        ["Играли за 7 дней", report["games"]["players7"], "партий за 7 дней", report["games"]["plays7"]],
        ["Прошли «Тест про ША»", report["quiz"]["takers"], "средний результат, %", report["quiz"]["meanPercent"]],
        ["Решали задание дня", report["daily"]["solvers"], "за последние 7 дней", report["daily"]["solvers7"]],
        [],
        ["Этап", "Человек", "Из них играли"],
        *[[row["label"], row["total"], row["players"]] for row in report["byStage"]],
    ]


def _today(session: Session, season_id: str, filters: dict[str, str], now: datetime) -> list[list[Any]]:
    board = dash.today_board(
        session,
        season_id,
        faculty=filters.get("faculty", ""),
        day=filters.get("day", ""),
        now=now,
    )
    return [
        ["День", board["day"]],
        [],
        ["Корпус", "Слотов", "Записано"],
        *[[row["location"], row["slots"], row["booked"]] for row in board["places"]],
        [],
        [
            "ЦО этого дня: пришли",
            board["assessment"]["attended"],
            "не явились",
            board["assessment"]["missed"],
            "день ещё не прошёл",
            board["assessment"]["pending"],
        ],
        ["Отмен записей за день", board["reschedules"]],
        ["Переписок ждут ответа дольше 6 часов", board["waiting"]],
        [],
        ["Встречи дня"],
        ["Время", "Кандидат", "Место", "Аудитория", "Началась"],
        *[
            [
                row["time"],
                row["candidate"],
                row["location"],
                row["room"],
                "да" if row["started"] else "нет",
            ]
            for row in board["upcoming"]
        ],
    ]


DASHBOARD_CSV_BUILDERS: dict[str, Builder] = {
    "flow": _flow,
    "faculties": _faculties,
    "funnel": _funnel,
    "seats": _seats,
    "not_booked": _not_booked,
    "backlog": _backlog,
    "agreement": _agreement,
    "speed": _speed,
    "gaps": _gaps,
    "final": _final,
    "faculty": _faculty,
    "deliveries": _deliveries,
    "engagement": _engagement,
    "today": _today,
}


def dashboard_csv(
    session: Session,
    season_id: str,
    report: str,
    filters: Any = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
    day: str | None = None,
) -> dict[str, str] | None:
    if isinstance(filters, datetime):
        now = filters if now is None else now
        filters = None
    mapping: dict[str, str] = {}
    if isinstance(filters, Mapping):
        for key in ("faculty", "course", "day"):
            value = filters.get(key)
            if value is not None:
                mapping[key] = str(value)
    if faculty is not None:
        mapping["faculty"] = faculty
    if course is not None:
        mapping["course"] = course
    if day is not None:
        mapping["day"] = day
    now_aware = now_utc(now)
    builder = DASHBOARD_CSV_BUILDERS.get(report)
    if builder is None:
        return None
    rows = builder(session, season_id, mapping, now_aware)
    if rows is None:
        return None
    return {
        "filename": f"sha-{report}-{msk_day_key(now_aware)}.csv",
        "text": csv(rows),
    }
