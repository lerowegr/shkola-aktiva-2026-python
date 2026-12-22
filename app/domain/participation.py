"""Анкета участия, скан согласия и опросы явки."""

from __future__ import annotations

import csv
import io
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.time import as_utc, msk_day_key, msk_format, utcnow
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.models import (
    Applications,
    Notifications,
    Participation,
    Seasons,
    StageDecisions,
    Submissions,
    Users,
    Userstatus,
)

PARTICIPATION_PATH = "/cabinet/participation"
PARTICIPATION_SUCCESS = "Ваши данные успешно отправлены организаторам"
MAX_SCAN_BYTES = 8 * 1024 * 1024
ARRIVAL_KEY = "sha-arrival:"
DEFAULT_ARRIVAL_OPTIONS = ("Буду", "поменялись планы")
MAX_ARRIVAL_OPTIONS = 20
PARENT_CONSENT_PATH = "/participation/parent-consent.docx"
PARENT_CONSENT_FILENAME = "Заявление для несовершеннолетних.docx"

QUESTIONS: dict[str, str] = {
    "consent": (
        "Я даю своё согласие на обработку (в том числе на сбор, систематизацию, накопление, хранение, "
        "уточнение (обновление, изменение), использование, распространение, передачу (в том числе "
        "трансграничную передачу), обезличивание, блокирование и уничтожение моих персональных данных "
        "в соответствии с требованиями ФЗ №152-ФЗ «О персональных данных»."
    ),
    "attending": (
        "Сможешь ли ты быть все три дня на Школе Актива 27–29 ноября? Приехать позже или уехать раньше не получится."
    ),
    "passportName": "ФИО полностью, как в паспорте",
    "passportNumber": "Серия и номер паспорта (4522 123456)",
    "passportDate": "Дата выдачи паспорта (01.01.2026)",
    "passportIssuer": "Кем выдан паспорт (полностью, как в паспорте)",
    "citizenship": "Гражданство (например, Российская Федерация)",
    "studentId": "Номер студенческого билета",
    "diet": "Придерживаешься ли ты особого питания?",
    "conditions": "Есть ли у тебя хронические заболевания? Если да, расскажи о них подробнее.",
    "medication": "Принимаешь ли ты на постоянной основе какие-либо лекарства? Если да, то какие?",
    "healthNotes": "Если есть что-то важное о здоровье или твоём состоянии, о чём ты хочешь сообщить, напиши здесь.",
    "minor": "На 27 ноября тебе ещё не исполнится 18 лет?",
    "scan": (
        "Подпиши заявление у родителя или законного представителя и пришли фото или PDF через бота. "
        "Оригинал привези на встречу 27.11.2026."
    ),
}

PARTICIPATION_COLUMNS = {
    "consent": "Согласие на обработку данных",
    "attending": "Будет все три дня",
    "passportName": "ФИО по паспорту",
    "passportNumber": "Серия и номер паспорта",
    "passportDate": "Дата выдачи паспорта",
    "passportIssuer": "Кем выдан паспорт",
    "citizenship": "Гражданство",
    "studentId": "Номер студенческого билета",
    "diet": "Особенности питания",
    "conditions": "Хронические заболевания",
    "medication": "Лекарства",
    "healthNotes": "Дополнительно о здоровье",
    "minor": "Несовершеннолетний",
}


def accepted_condition() -> Any:
    return Applications.id.in_(
        select(StageDecisions.applicationId).where(
            StageDecisions.stageKind == "INTERVIEW", StageDecisions.outcome == "PASSED"
        )
    )


def _valid_date(text: str) -> bool:
    match = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", text)
    if not match:
        return False
    day, month, year = map(int, match.groups())
    try:
        parsed = datetime(year, month, day)
    except ValueError:
        return False
    return parsed <= utcnow() and text == f"{day:02d}.{month:02d}.{year:04d}"


def validate_participation(body: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    """Проверка тела анкеты участия по тем же правилам, что в форме."""
    if body.get("consent") is not True:
        return False, "Для отправки нужно согласие на обработку данных.", {}
    attending = body.get("attending")
    if not isinstance(attending, bool):
        return False, "Выберите вариант участия.", {}
    answers: dict[str, Any] = {"consent": True, "attending": attending}
    if not attending:
        return True, "", answers
    required_text = {
        "passportName": "Заполните обязательное поле.",
        "passportIssuer": "Заполните обязательное поле.",
        "citizenship": "Напишите гражданство полностью, например «Российская Федерация».",
        "studentId": "Заполните обязательное поле.",
        "diet": "Заполните обязательное поле.",
    }
    for key, message in required_text.items():
        value = str(body.get(key) or "").strip()
        if not value or len(value) > 500:
            return False, message, {}
        answers[key] = value
    if not re.fullmatch(r"\d{4} \d{6}", str(body.get("passportNumber") or "")):
        return False, "Серия и номер паспорта — в формате 4522 123456.", {}
    answers["passportNumber"] = body["passportNumber"]
    date_value = str(body.get("passportDate") or "")
    if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", date_value):
        return False, "Дата выдачи паспорта — в формате 01.01.2026.", {}
    if not _valid_date(date_value):
        return False, "Укажите существующую дату выдачи паспорта.", {}
    answers["passportDate"] = date_value
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё -]*", answers["citizenship"]) or not re.search(
        r"[а-яёa-z]", answers["citizenship"]
    ):
        return False, "Напишите гражданство полностью, например «Российская Федерация».", {}
    for key in ("conditions", "medication", "healthNotes"):
        value = str(body.get(key) or "").strip()
        if len(value) > 2000:
            return False, "Текст — не длиннее 2000 знаков.", {}
        answers[key] = value
    if not isinstance(body.get("minor"), bool):
        return False, "Укажите, несовершеннолетний ли вы.", {}
    answers["minor"] = body["minor"]
    return True, "", answers


def _own_participation(
    session: Session, season_id: str, user_id: str
) -> tuple[Participation, Applications, Users] | None:
    row = session.execute(
        select(Participation, Applications, Users)
        .join(Applications, Applications.id == Participation.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.userId == user_id,
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
            accepted_condition(),
        )
    ).first()
    return (row[0], row[1], row[2]) if row else None


def load_participation(session: Session, season_id: str, user_id: str) -> dict[str, Any] | None:
    row = _own_participation(session, season_id, user_id)
    if row is None:
        return None
    record, application, user = row
    stored_questions = record.questions if isinstance(record.questions, dict) else {}
    questions = {key: stored_questions.get(key, QUESTIONS[key]) for key in QUESTIONS}
    return {
        "questions": questions,
        "submitted": record.submittedAt is not None,
        "attending": record.attending,
        "scanReceived": record.scanMime is not None,
        "name": " ".join(
            part for part in (application.lastName, application.firstName, application.middleName) if part
        ),
        "faculty": user.faculty,
        "studentId": application.studentId or user.studentId,
    }


def submit_participation(session: Session, season_id: str, user_id: str, body: dict[str, Any]) -> dict[str, Any]:
    ok, message, answers = validate_participation(body)
    if not ok:
        return {"ok": False, "message": message}
    row = _own_participation(session, season_id, user_id)
    if row is None:
        return {"ok": False, "message": "Анкета доступна после приглашения организаторов."}
    record, _application, _user = row
    if record.submittedAt is not None:
        return {"ok": True, "message": PARTICIPATION_SUCCESS}
    needs_scan = bool(answers["attending"] and answers["minor"])
    if needs_scan and not record.scanMime:
        return {
            "ok": False,
            "message": "Сначала пришлите подписанное заявление в Telegram и проверьте, что бот принял файл.",
        }
    now = utcnow()
    statement = update(Participation).where(
        Participation.applicationId == record.applicationId, Participation.submittedAt.is_(None)
    )
    if needs_scan:
        statement = statement.where(Participation.scanMime.is_not(None))
    values: dict[str, Any] = {"submittedAt": now, "attending": answers["attending"], "answers": answers}
    if not needs_scan:
        values["consentScan"] = None
        values["scanMime"] = None
    changed = session.execute(statement.values(**values))
    if not getattr(changed, "rowcount", 0):
        session.rollback()
        fresh = session.get(Participation, record.applicationId)
        if fresh is not None and fresh.submittedAt is not None:
            return {"ok": True, "message": PARTICIPATION_SUCCESS}
        return {"ok": False, "message": "Анкету не удалось отправить. Обновите страницу и попробуйте ещё раз."}
    session.commit()
    return {"ok": True, "message": PARTICIPATION_SUCCESS}


def invite_to_participation(
    session: Session, season_id: str, title: str, body: str | None, questions: dict[str, str]
) -> int:
    candidates = session.execute(
        select(Applications.id, Applications.userId)
        .join(Users, Users.id == Applications.userId)
        .outerjoin(Participation, Participation.applicationId == Applications.id)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
            Participation.applicationId.is_(None),
            accepted_condition(),
        )
        .order_by(Applications.id)
    ).all()
    created = []
    for app_id, _user_id in candidates:
        session.add(Participation(applicationId=app_id, questions=questions))
        created.append((app_id, _user_id))
    session.commit()
    inputs = [
        NotifyInput(
            user_id=user_id,
            category="SYSTEM",
            title=title,
            body=body,
            url=PARTICIPATION_PATH,
            key=f"sha-participation:{app_id}:invite",
        )
        for app_id, user_id in created
    ]
    notify(session, inputs, NotifyOptions(force_telegram=True, urgent=True))
    return len(created)


def _scan_mime(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def save_consent_scan(session: Session, telegram_id: str, data: bytes) -> str:
    mime = _scan_mime(data)
    if mime is None or len(data) > MAX_SCAN_BYTES:
        return "Пришли подписанное заявление в формате PDF, JPG или PNG размером до 8 МБ."
    app_ids = select(Applications.id).where(
        Applications.userId.in_(
            select(Users.id).where(Users.telegramId == telegram_id, Users.status == Userstatus.ACTIVE)
        ),
        Applications.status == "SUBMITTED",
        accepted_condition(),
    )
    row = (
        session.execute(
            select(Participation).where(Participation.applicationId.in_(app_ids), Participation.submittedAt.is_(None))
        )
        .scalars()
        .first()
    )
    if row is None:
        return "Анкета закрыта или ещё не открылась."
    row.consentScan = data
    row.scanMime = mime
    session.commit()
    return "Заявление принято. Вернись в анкету на сайте, проверь получение файла и отправь анкету."


def can_receive_scan(session: Session, telegram_id: str) -> bool:
    app_ids = select(Applications.id).where(
        Applications.userId.in_(
            select(Users.id).where(Users.telegramId == telegram_id, Users.status == Userstatus.ACTIVE)
        ),
        Applications.status == "SUBMITTED",
        accepted_condition(),
    )
    return bool(
        session.execute(
            select(func.count())
            .select_from(Participation)
            .where(Participation.applicationId.in_(app_ids), Participation.submittedAt.is_(None))
        ).scalar_one()
    )


def _saved_options(options: list[str] | None) -> tuple[str, ...]:
    return tuple(options) if options else DEFAULT_ARRIVAL_OPTIONS


def _saved_choice(choice: int | None, answer: bool | None) -> int | None:
    if choice is not None:
        return choice
    if answer is None:
        return None
    return 0 if answer else 1


def _poll_row(session: Session, notification_id: str, user_id: str) -> Notifications | None:
    season = session.execute(
        select(Applications.seasonId).where(Applications.userId == user_id, accepted_condition()).limit(1)
    ).scalar_one_or_none()
    if season is None:
        return None
    return session.execute(
        select(Notifications).where(
            Notifications.id == notification_id,
            Notifications.userId == user_id,
            Notifications.key.like(f"{ARRIVAL_KEY}%"),
        )
    ).scalar_one_or_none()


def read_arrival_poll(session: Session, notification_id: str, user_id: str) -> dict[str, Any] | None:
    row = _poll_row(session, notification_id, user_id)
    if row is None:
        return None
    return {
        "title": row.title,
        "body": row.body,
        "options": list(_saved_options(row.arrivalOptions)),
        "answered": _saved_choice(row.arrivalChoice, row.arrivalAnswer) is not None,
    }


def save_arrival_choice(session: Session, notification_id: str, choice: int, user_id: str, legacy: bool = False) -> str:
    row = _poll_row(session, notification_id, user_id)
    if row is None:
        return "unavailable"
    if legacy:
        if choice not in (0, 1):
            return "unavailable"
        if row.arrivalOptions:
            return "unavailable"
        row.arrivalAnswer = choice == 0
        row.arrivalChoice = None
        row.readAt = utcnow()
        session.commit()
        return "saved"
    options = _saved_options(row.arrivalOptions)
    if not isinstance(choice, int) or not (0 <= choice < len(options)):
        return "unavailable"
    if _saved_choice(row.arrivalChoice, row.arrivalAnswer) is not None:
        return "answered"
    row.arrivalChoice = choice
    row.readAt = utcnow()
    session.commit()
    return "saved"


def latest_arrival_poll(session: Session, season_id: str) -> dict[str, Any] | None:
    last = session.execute(
        select(Notifications)
        .where(Notifications.key.like(f"{ARRIVAL_KEY}{season_id}:%"))
        .order_by(Notifications.createdAt.desc(), Notifications.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last is None or not last.key:
        return None
    rows = session.execute(
        select(Notifications, Users).join(Users, Users.id == Notifications.userId).where(Notifications.key == last.key)
    ).all()
    recipients = []
    for notification, user in rows:
        application = session.execute(
            select(Applications).where(Applications.userId == user.id, Applications.seasonId == season_id).limit(1)
        ).scalar_one_or_none()
        name_parts = (
            (application.lastName, application.firstName, application.middleName)
            if application
            else (user.lastName, user.firstName, user.middleName)
        )
        recipients.append(
            {
                "id": notification.id,
                "name": " ".join(part for part in name_parts if part) or "Без имени",
                "choice": _saved_choice(notification.arrivalChoice, notification.arrivalAnswer),
            }
        )
    recipients.sort(key=lambda row: str(row["name"]).casefold())
    return {"sentAt": last.createdAt, "options": list(_saved_options(last.arrivalOptions)), "recipients": recipients}


def arrival_poll_path(notification_id: str) -> str:
    encoded = quote(notification_id, safe="-_.!~*'()")
    return f"/cabinet/arrival/{encoded}"


def is_arrival_poll_key(key: str | None) -> bool:
    return bool(key and key.startswith(ARRIVAL_KEY))


def participation_notification(key: str | None) -> re.Match[str] | None:
    return re.match(r"^sha-participation:([a-z0-9-]+):(invite|\d{4}-\d{2}-\d{2})$", key or "")


def participation_notification_is_current(
    session: Session, match: re.Match[str], user_id: str, now: datetime | None = None
) -> bool:
    application_id, occurrence = match.group(1), match.group(2)
    day = msk_day_key(now or utcnow())
    if occurrence not in ("invite", day):
        return False
    found = session.execute(
        select(func.count())
        .select_from(Participation)
        .join(Applications, Applications.id == Participation.applicationId)
        .join(Seasons, Seasons.id == Applications.seasonId)
        .join(StageDecisions, StageDecisions.applicationId == Applications.id)
        .where(
            Participation.applicationId == application_id,
            Participation.submittedAt.is_(None),
            Applications.userId == user_id,
            Applications.status == "SUBMITTED",
            Seasons.isCurrent.is_(True),
            StageDecisions.stageKind == "INTERVIEW",
            StageDecisions.outcome == "PASSED",
            StageDecisions.publishedAt.is_not(None),
        )
    ).scalar_one()
    return bool(found)


def materialize_participation_reminders(session: Session, now: datetime | None = None) -> int:
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    day = msk_day_key(now)
    # 09:00 МСК = 06:00 UTC; день берём московский, а не UTC-дату сервера.
    due = datetime.fromisoformat(f"{day}T09:00:00+03:00").astimezone(UTC).replace(tzinfo=None)
    if now < due:
        return 0
    pending = session.execute(
        select(Participation, Applications, Users)
        .join(Applications, Applications.id == Participation.applicationId)
        .join(Users, Users.id == Applications.userId)
        .join(Seasons, Seasons.id == Applications.seasonId)
        .join(StageDecisions, StageDecisions.applicationId == Applications.id)
        .where(
            Participation.submittedAt.is_(None),
            Participation.invitedAt < due,
            Applications.status == "SUBMITTED",
            Seasons.isCurrent.is_(True),
            Users.status == Userstatus.ACTIVE,
            StageDecisions.stageKind == "INTERVIEW",
            StageDecisions.outcome == "PASSED",
            StageDecisions.publishedAt.is_not(None),
        )
    ).all()
    return notify(
        session,
        [
            NotifyInput(
                user_id=user.id,
                category="SYSTEM",
                title="Заполни анкету участника Школы Актива",
                body=(
                    "Пожалуйста, заполни и отправь анкету в личном кабинете, чтобы подтвердить участие в Школе Актива."
                ),
                url=PARTICIPATION_PATH,
                key=f"sha-participation:{record.applicationId}:{day}",
            )
            for record, _app, user in pending
        ],
        NotifyOptions(force_telegram=True, telegram_only=True, deliver_at=now, now=now),
    )


def selection_csv(session: Session, season_id: str, kind: str) -> dict[str, Any]:
    """CSV выгрузки прошедших или анкет участия. Значения с формулами экранируются."""
    from app.domain.decisions.decisions import rank_final
    from app.models import FormQuestions

    include_participation = kind == "participation"
    ranking = rank_final(session, season_id)
    rank_by_id = {row["id"]: row for row in ranking}
    questions = list(
        session.execute(
            select(FormQuestions)
            .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
            .order_by(FormQuestions.order, FormQuestions.id)
        )
        .scalars()
        .all()
    )
    query = (
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    )
    if include_participation:
        query = query.join(Participation, Participation.applicationId == Applications.id)
    applications = session.execute(query).all()
    ids = [app.id for app, _ in applications]
    answers: dict[str, dict[str, Any]] = {}
    if ids:
        from app.models import Answers

        for answer_row in session.execute(select(Answers).where(Answers.applicationId.in_(ids))).scalars().all():
            answers.setdefault(answer_row.applicationId, {})[answer_row.questionId] = answer_row.value
    submissions: dict[str, list[str]] = {}
    if ids:
        for submission_row in (
            session.execute(
                select(Submissions).where(
                    Submissions.applicationId.in_(ids),
                    Submissions.stageKind == "HOMEWORK",
                    Submissions.replacedAt.is_(None),
                )
            )
            .scalars()
            .all()
        ):
            submissions.setdefault(submission_row.applicationId, []).append(submission_row.text or "")
    participations: dict[str, Participation] = {}
    if include_participation and ids:
        for participation_row in (
            session.execute(select(Participation).where(Participation.applicationId.in_(ids))).scalars().all()
        ):
            participations[participation_row.applicationId] = participation_row

    def cell(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "Да" if value else "Нет"
        text = str(value)
        if re.match(r"^\s*[=+@-]", text):
            text = "'" + text
        return text

    header = [
        "ID анкеты",
        "ФИО",
        "Факультет",
        "Курс",
        "Телефон в профиле",
        "Почта",
        "Telegram в боте",
        "Студенческий билет",
        "Анкета отправлена",
        "Итоговый балл",
        "Итоговое решение",
        "Явка на ЦО",
        *[f"{q.section} — {q.label}" for q in questions],
        "Домашнее задание",
    ]
    if include_participation:
        header += [
            "Анкета участника — статус",
            "Приглашение отправлено",
            "Анкета участника отправлена",
            *[f"Анкета участника — {PARTICIPATION_COLUMNS[k]}" for k in PARTICIPATION_COLUMNS],
            "Скан заявления получен",
        ]
    rows = [header]
    for app, user in applications:
        rank = rank_by_id.get(app.id)
        if rank is None:
            continue
        if kind == "completed" and rank["decision"] != "PASSED":
            continue
        answer_map = answers.get(app.id, {})
        participation = participations.get(app.id)
        signup = participation.answers if participation and isinstance(participation.answers, dict) else {}
        row = [
            app.id,
            rank["name"],
            user.faculty,
            user.course,
            user.phone,
            user.email,
            f"https://t.me/{user.telegramUsername}" if user.telegramUsername else None,
            app.studentId or user.studentId,
            msk_format(app.submittedAt, "dd.MM.yyyy HH:mm") if app.submittedAt else None,
            rank["average"],
            {"PASSED": "Берём", "RESERVE": "Резерв", "REJECTED": "Не берём"}.get(rank["decision"] or "", ""),
            rank["assessmentPassed"],
            *[answer_map.get(q.id) for q in questions],
            "\n".join(submissions.get(app.id, [])),
        ]
        if include_participation:
            state = (
                "Ожидает ответа"
                if not participation or not participation.submittedAt
                else ("Участие подтверждено" if participation.attending else "Не сможет приехать")
            )
            row += [
                state,
                msk_format(participation.invitedAt, "dd.MM.yyyy HH:mm")
                if participation and participation.invitedAt
                else None,
                msk_format(participation.submittedAt, "dd.MM.yyyy HH:mm")
                if participation and participation.submittedAt
                else None,
                *[signup.get(key) for key in PARTICIPATION_COLUMNS],
                bool(participation and participation.scanMime),
            ]
        rows.append([cell(value) for value in row])
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerows(rows)
    return {"count": len(rows) - 1, "text": "\ufeff" + buffer.getvalue()}
