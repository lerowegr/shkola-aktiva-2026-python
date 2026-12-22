"""Отдельный процесс разносчика.

Раз в минуту выполняет материализаторы (реестр заданий), каждые пять секунд
разбирает очередь доставок и проверяет отложенные резервные приглашения.
Реестр нужен, чтобы доменные тикеты (13, 15, 18) регистрировали свои
напоминания, не создавая импортных циклов.
"""

from __future__ import annotations

import logging
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import utcnow
from app.db.session import get_session_factory
from app.domain.notifications.hooks import build_worker_hooks
from app.domain.notifications.push_sender import create_push_sender
from app.domain.notifications.telegram_sender import create_document_sender, create_telegram_sender
from app.domain.notifications.worker import Senders, process_deliveries

logger = logging.getLogger("sha.worker")

INTERVAL_SECONDS = 5
REMINDERS_EVERY_SECONDS = 60


@dataclass(frozen=True)
class Job:
    name: str
    run: Callable[[Session, datetime], int]
    every_seconds: int = REMINDERS_EVERY_SECONDS


JOBS: list[Job] = []


def register_job(
    name: str, run: Callable[[Session, datetime], int], *, every_seconds: int = REMINDERS_EVERY_SECONDS
) -> None:
    if any(job.name == name for job in JOBS):
        return
    JOBS.append(Job(name, run, every_seconds))


def run_jobs(session: Session, now: datetime, *, every_seconds: int | None = None) -> dict[str, int]:
    results: dict[str, int] = {}
    for job in JOBS:
        if every_seconds is not None and job.every_seconds != every_seconds:
            continue
        try:
            results[job.name] = job.run(session, now)
        except Exception:
            session.rollback()
            logger.exception("Задание %s упало", job.name)
    return results


def register_default_jobs() -> None:
    from app.domain.interview_guide import materialize_reserve_invitations
    from app.domain.interviews import materialize_interview_reminders
    from app.domain.notifications.selection_reminders import (
        materialize_application_deadline,
        materialize_assessment_reminders,
    )
    from app.domain.notifications.stage_open import materialize_stage_open
    from app.domain.participation import materialize_participation_reminders

    register_job(
        "participation-reminders",
        lambda session, now: materialize_participation_reminders(session, now),
    )
    register_job("interview-reminders", lambda session, now: materialize_interview_reminders(session, now))
    register_job("stage-open", lambda session, now: materialize_stage_open(session, now))
    register_job(
        "application-deadline",
        lambda session, now: materialize_application_deadline(session, now),
    )
    register_job(
        "assessment-reminders",
        lambda session, now: materialize_assessment_reminders(session, now),
    )
    register_job(
        "interview-reserve-invites",
        lambda session, now: materialize_reserve_invitations(session, now),
        every_seconds=INTERVAL_SECONDS,
    )


def create_senders() -> Senders:
    """Боевые отправители worker: Telegram с заявлением и Web Push."""
    return Senders(
        telegram=create_telegram_sender(document_sender=create_document_sender()),
        push=create_push_sender(),
    )


def main() -> None:
    settings = get_settings()
    if settings.notification_worker == "off" or settings.app_env == "test":
        logger.info("Worker отключён настройками.")
        return
    register_default_jobs()
    stopped = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    senders = create_senders()
    factory = get_session_factory()
    last_reminders = 0.0

    while not stopped:
        with factory() as session:
            now = utcnow()
            try:
                if time.monotonic() - last_reminders >= REMINDERS_EVERY_SECONDS:
                    last_reminders = time.monotonic()
                    run_jobs(session, now, every_seconds=REMINDERS_EVERY_SECONDS)
                # Резервные приглашения ждут 08:00 МСК: проверяем их каждый тик.
                run_jobs(session, now, every_seconds=INTERVAL_SECONDS)
                result = process_deliveries(session, senders, now=now, hooks=build_worker_hooks(session))
                if result.sent or result.failed:
                    logger.info("Уведомления: отправлено %s, не дошло %s", result.sent, result.failed)
            except Exception:
                session.rollback()
                logger.exception("Разносчик упал")
        if not stopped:
            time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
