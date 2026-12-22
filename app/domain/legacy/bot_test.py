"""Импорт «Теста про ША» из старого Telegram-бота.

Порт scripts/import-bot-test.ts. Вопросы сезона заменяются вопросами бота,
только пока на сайте тест ещё никто не проходил; результаты переносятся
попытками source=BOT с Telegram ID и идемпотентны по (seasonId, telegramId).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.domain.legacy.errors import LegacyError
from app.domain.seed.service import load as load_seed_data
from app.models import QuizAttempts, QuizQuestions, Seasons, Users

_SCORE_RE = re.compile(r"^\s*([+-]?\d+)")


def default_quiz_questions() -> list[dict[str, Any]]:
    raw = load_seed_data("quiz_questions")
    return [dict(item) for item in raw]


def load_export(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """Прочитать JSON-выгрузку бота и проверить минимальную форму."""
    file_path = Path(path)
    if not file_path.is_file():
        raise LegacyError(f"Файл выгрузки не найден: {file_path}")
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise LegacyError(f"Не удалось прочитать JSON выгрузки: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("users"), list):
        raise LegacyError("Выгрузка бота должна быть объектом с массивом users.")
    answers = data.get("answers", [])
    if not isinstance(answers, list):
        raise LegacyError("Поле answers в выгрузке бота должно быть массивом.")
    users = [item for item in data["users"] if isinstance(item, dict)]
    answer_rows = [item for item in answers if isinstance(item, dict)]
    return {"users": users, "answers": answer_rows}


def parse_score(raw: object) -> int | None:
    """«score_7» → 7, как Number.parseInt(result.replace(\"score_\", \"\") , 10)."""
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).replace("score_", "")
    match = _SCORE_RE.match(text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def parse_completed_at(raw: object) -> datetime | None:
    """Дата окончания попытки бота → naive UTC, как new Date в старом скрипте."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if "T" not in text:
        if " " in text:
            text = text.replace(" ", "T", 1)
        elif len(text) == 10:
            text += "T00:00:00"
        if not text.endswith("Z") and "+" not in text[10:]:
            text += "Z"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _int_value(value: object, fallback: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return int(value)


def import_bot_test(session: Session, dump: dict[str, Any]) -> dict[str, int]:
    """Перенести выгрузку в текущий сезон. Коммит делает вызывающий."""
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        raise LegacyError("Нет текущего сезона — сначала выполните seed.")

    defaults = default_quiz_questions()
    users: list[dict[str, Any]] = [item for item in dump.get("users", []) if isinstance(item, dict)]
    answers: list[dict[str, Any]] = [item for item in dump.get("answers", []) if isinstance(item, dict)]

    # --- Вопросы ---------------------------------------------------------------
    site_attempts = session.execute(
        select(QuizAttempts.id).where(QuizAttempts.seasonId == season.id, QuizAttempts.source == "SITE")
    ).all()
    current_texts = (
        session.execute(
            select(QuizQuestions.text)
            .where(QuizQuestions.seasonId == season.id, QuizQuestions.isActive.is_(True))
            .order_by(QuizQuestions.order.asc())
        )
        .scalars()
        .all()
    )
    same = "\n".join(str(text) for text in current_texts) == "\n".join(str(item["text"]) for item in defaults)
    questions_replaced = 0
    questions_kept = False
    if not same and not site_attempts:
        session.execute(delete(QuizQuestions).where(QuizQuestions.seasonId == season.id))
        for index, question in enumerate(defaults, start=1):
            session.add(
                QuizQuestions(
                    seasonId=season.id,
                    order=index,
                    text=question["text"],
                    options=question["options"],
                    correct=question["correct"],
                    isActive=True,
                )
            )
            questions_replaced += 1
        session.flush()
    elif not same:
        questions_kept = True

    question_rows = session.execute(
        select(QuizQuestions.id, QuizQuestions.text)
        .where(QuizQuestions.seasonId == season.id)
        .order_by(QuizQuestions.order.asc())
    ).all()
    by_text = {row.text: row.id for row in question_rows}

    # --- Результаты ------------------------------------------------------------
    created = 0
    skipped = 0
    for user in users:
        telegram_id_raw = user.get("telegram_user_id")
        if telegram_id_raw is None:
            skipped += 1
            continue
        telegram_id = str(telegram_id_raw)
        score = parse_score(user.get("result"))
        completed_at = parse_completed_at(user.get("completed_at"))
        if score is None or completed_at is None:
            skipped += 1
            continue

        snapshot: list[dict[str, Any]] = []
        raw_answers = [answer for answer in answers if str(answer.get("telegram_user_id")) == telegram_id]
        raw_answers.sort(key=lambda answer: _int_value(answer.get("q_index"), 0))
        for answer in raw_answers:
            q_index = _int_value(answer.get("q_index"), -1)
            if q_index < 0 or q_index >= len(defaults):
                continue
            question = defaults[q_index]
            ms = max(0, _int_value(answer.get("time_ms"), 0))
            correct_raw = answer.get("correct")
            correct = (not isinstance(correct_raw, bool)) and isinstance(correct_raw, (int, float)) and correct_raw == 1
            snapshot.append(
                {
                    "questionId": by_text.get(question["text"]),
                    "question": question["text"],
                    # Бот хранил только «верно или нет», выбранный вариант неизвестен.
                    "chosen": "",
                    "correct": correct,
                    "ms": ms,
                }
            )

        site = session.execute(select(Users.id).where(Users.telegramId == telegram_id)).scalar_one_or_none()
        attempt_match = QuizAttempts.telegramId == telegram_id
        if site is not None:
            attempt_match = or_(attempt_match, QuizAttempts.userId == site)
        exists = session.execute(
            select(QuizAttempts.id).where(QuizAttempts.seasonId == season.id, attempt_match).limit(1)
        ).scalar_one_or_none()
        if exists is not None:
            skipped += 1
            continue

        total_ms_raw = user.get("total_ms")
        if total_ms_raw is None or isinstance(total_ms_raw, bool) or not isinstance(total_ms_raw, (int, float)):
            duration_ms = sum(item["ms"] for item in snapshot)
        else:
            duration_ms = int(total_ms_raw)

        profile: dict[str, Any] = {}
        for key, source in (
            ("lastName", "last_name"),
            ("firstName", "first_name"),
            ("middleName", "middle_name"),
            ("course", "course"),
            ("faculty", "faculty"),
            ("studentId", "student_id"),
            ("phone", "phone"),
            ("username", "telegram_username"),
        ):
            if source in user:
                profile[key] = user.get(source)

        session.add(
            QuizAttempts(
                id=new_cuid(),
                seasonId=season.id,
                userId=site,
                telegramId=telegram_id,
                score=score,
                total=len(defaults),
                durationMs=duration_ms,
                answers=snapshot,
                profile=profile,
                source="BOT",
                completedAt=completed_at,
            )
        )
        session.flush()
        created += 1

    return {
        "questions_replaced": questions_replaced,
        "questions_kept": 1 if questions_kept else 0,
        "imported": created,
        "skipped": skipped,
        "total": len(defaults),
    }
