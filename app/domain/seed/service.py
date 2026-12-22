"""Начальные данные платформы.

Порт prisma/seed.ts: всё создаётся только если ещё не существует, поэтому
правки из админки повторный запуск не перезаписывает. Данные анкеты, критериев,
вопросов и заданий выгружены из исходных TS-модулей в JSON (см. data/).

Каждая область сида — отдельный идемпотентный метод SeedService; run_seed
вызывает их по порядку и возвращает счётчики созданного.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.domain.permissions import PERMISSION_GROUPS, PERMISSION_KEYS
from app.models import (
    AssessmentTasks,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewQuestions,
    Markers,
    QuizQuestions,
    Roles,
    Seasons,
    Stages,
    Users,
)

DATA = Path(__file__).parent / "data"

#: Сериализует параллельные запуски сида: проверка «есть ли» и вставка идут
#: под одним транзакционным advisory-замком PostgreSQL.
SEED_LOCK = 918275

STAGES = [
    ("APPLICATION", "Анкета", 1),
    ("HOMEWORK", "Домашнее задание", 2),
    ("ASSESSMENT", "Центр оценки", 3),
    ("INTERVIEW", "Собеседование", 4),
    ("RESULTS", "Итоги", 5),
]

_SELECTION = tuple(
    permission.key for group in PERMISSION_GROUPS if group.key == "selection" for permission in group.permissions
)

ROLES = [
    {
        "slug": "master",
        "name": "Мастер отбора",
        "description": "Проверяет назначенные анкеты и отвечает кандидатам.",
        "color": "#6152ff",
        "priority": 10,
        "permissions": ["applications.review", "messages.reply"],
    },
    {
        "slug": "lead",
        "name": "Главный организатор",
        "description": "Ведёт отбор целиком: этапы, распределение, решения, команда.",
        "color": "#d9f99d",
        "priority": 50,
        "permissions": [
            *_SELECTION,
            "users.manage",
            "notifications.broadcast",
            "content.manage",
            "dashboards.view",
            "audit.view",
        ],
    },
    {
        "slug": "admin",
        "name": "Тех.админ",
        "description": "Все права, включая настройку ролей.",
        "color": "#16161d",
        "priority": 100,
        "permissions": list(PERMISSION_KEYS),
    },
]

EVALUATED_STAGES = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")
SEASON_SLUG = "sha-2026"


class SeedError(Exception):
    """Ошибка запуска сида: нет владельца или не найден сезон."""


def load(name: str) -> Any:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _exists(session: Session, model: type[Any], *conditions: Any) -> bool:
    return session.execute(select(func.count()).select_from(model).where(*conditions)).scalar_one() > 0


class SeedService:
    """Идемпотентные области сида.

    Ни один метод не перезаписывает существующие строки: найденное по
    естественному ключу пропускается. Коммит делает вызывающий код.
    """

    def __init__(self, session: Session, owner_email: str | None = None) -> None:
        self.session = session
        self.owner_email = owner_email.strip() if owner_email and owner_email.strip() else None
        self._season: Seasons | None = None

    def _lock(self) -> None:
        self.session.execute(text(f"SELECT pg_advisory_xact_lock({SEED_LOCK})"))

    def roles(self) -> int:
        self._lock()
        created = 0
        for role in ROLES:
            if not _exists(self.session, Roles, Roles.slug == role["slug"]):
                self.session.add(Roles(isSystem=True, **role))
                created += 1
        self.session.flush()
        return created

    def season(self) -> Seasons:
        self._lock()
        if self._season is not None:
            return self._season
        season = self.session.execute(select(Seasons).where(Seasons.slug == SEASON_SLUG)).scalar_one_or_none()
        if season is None:
            season = Seasons(slug=SEASON_SLUG, title="Школа Актива 2026", year=2026, isCurrent=True)
            self.session.add(season)
            self.session.flush()
        self._season = season
        return season

    def stages(self, season: Seasons | None = None) -> int:
        self._lock()
        season = season or self.season()
        created = 0
        for kind, title, order in STAGES:
            if not _exists(self.session, Stages, Stages.seasonId == season.id, Stages.kind == kind):
                self.session.add(Stages(seasonId=season.id, kind=kind, title=title, order=order))
                created += 1
        self.session.flush()
        return created

    def application_form(self, season: Seasons | None = None) -> dict[str, int]:
        self._lock()
        season = season or self.season()
        portrait = load("portrait")
        counts = {"questions": 0, "sections": 0}
        if not _exists(
            self.session,
            FormQuestions,
            FormQuestions.seasonId == season.id,
            FormQuestions.stageKind == "APPLICATION",
        ):
            for index, question in enumerate(portrait["questions"], start=1):
                self.session.add(
                    FormQuestions(
                        seasonId=season.id,
                        stageKind="APPLICATION",
                        order=index,
                        section=question["section"],
                        type=question["type"],
                        label=question["label"],
                        help=question.get("help"),
                        required=question.get("required", True),
                        options=question.get("options", []),
                        maxLength=question.get("maxLength"),
                        minLength=question.get("minLength"),
                        format=question.get("format"),
                    )
                )
                counts["questions"] += 1
        if not _exists(
            self.session,
            FormSections,
            FormSections.seasonId == season.id,
            FormSections.stageKind == "APPLICATION",
        ):
            for index, section in enumerate(portrait["sections"], start=1):
                self.session.add(
                    FormSections(
                        seasonId=season.id,
                        stageKind="APPLICATION",
                        order=index,
                        title=section["title"],
                        description=section.get("description"),
                        homework=section.get("homework", False),
                    )
                )
                counts["sections"] += 1
        self.session.flush()
        return counts

    def criteria(self, season: Seasons | None = None) -> dict[str, int]:
        self._lock()
        season = season or self.season()
        portrait = load("portrait")
        counts = {"criteria": 0, "markers": 0}
        for stage_kind in EVALUATED_STAGES:
            if not _exists(
                self.session,
                Criteria,
                Criteria.seasonId == season.id,
                Criteria.stageKind == stage_kind,
            ):
                for index, criterion in enumerate(portrait["criteria"][stage_kind], start=1):
                    self.session.add(
                        Criteria(
                            seasonId=season.id,
                            stageKind=stage_kind,
                            order=index,
                            title=criterion["title"],
                            badge=criterion.get("badge"),
                            description=criterion.get("description"),
                            indicators=criterion.get("indicators"),
                            examples=criterion.get("examples"),
                            maxScore=criterion["maxScore"],
                            levels=criterion["levels"],
                        )
                    )
                    counts["criteria"] += 1
            if not _exists(
                self.session,
                Markers,
                Markers.seasonId == season.id,
                Markers.stageKind == stage_kind,
            ):
                for index, marker in enumerate(portrait["markers"][stage_kind], start=1):
                    self.session.add(
                        Markers(
                            seasonId=season.id,
                            stageKind=stage_kind,
                            order=index,
                            title=marker["title"],
                            example=marker["example"],
                        )
                    )
                    counts["markers"] += 1
        self.session.flush()
        return counts

    def quiz(self, season: Seasons | None = None) -> int:
        self._lock()
        season = season or self.season()
        created = 0
        if not _exists(self.session, QuizQuestions, QuizQuestions.seasonId == season.id):
            for index, question in enumerate(load("quiz_questions"), start=1):
                self.session.add(
                    QuizQuestions(
                        seasonId=season.id,
                        order=index,
                        text=question["text"],
                        options=question["options"],
                        correct=question["correct"],
                        isActive=True,
                    )
                )
                created += 1
        self.session.flush()
        return created

    def interviews(self, season: Seasons | None = None) -> int:
        self._lock()
        season = season or self.season()
        created = 0
        if not _exists(self.session, InterviewQuestions, InterviewQuestions.seasonId == season.id):
            for index, question in enumerate(load("interview_questions"), start=1):
                self.session.add(
                    InterviewQuestions(
                        seasonId=season.id,
                        order=index,
                        block=question["block"],
                        text=question["text"],
                        intro=question.get("intro", False),
                    )
                )
                created += 1
        self.session.flush()
        return created

    def assessment(self, season: Seasons | None = None) -> int:
        self._lock()
        season = season or self.season()
        created = 0
        if not _exists(self.session, AssessmentTasks, AssessmentTasks.seasonId == season.id):
            for index, title in enumerate(load("assessment_tasks"), start=1):
                self.session.add(AssessmentTasks(seasonId=season.id, order=index, title=title))
                created += 1
        self.session.flush()
        return created

    def owner(self) -> int:
        if not self.owner_email:
            raise SeedError("Не задан OWNER_EMAIL — укажите почту владельца через --owner-email или OWNER_EMAIL.")
        self._lock()
        email = normalize_email(self.owner_email)
        owner = self.session.execute(select(Users).where(Users.email == email)).scalar_one_or_none()
        created = 0
        if owner is None:
            self.session.add(Users(email=email, isOwner=True))
            created = 1
        elif not owner.isOwner:
            owner.isOwner = True
        self.session.flush()
        return created

    def run(self) -> dict[str, int]:
        if not self.owner_email:
            raise SeedError("Не задан OWNER_EMAIL — укажите почту владельца через --owner-email или OWNER_EMAIL.")
        self._lock()
        existing = self.session.execute(
            select(func.count()).select_from(Seasons).where(Seasons.slug == SEASON_SLUG)
        ).scalar_one()
        season = self.season()
        # season() создаёт сезон сам; счётчик вычисляем до вызова для отчёта.
        season_created = 0 if existing else 1
        created = {
            "roles": self.roles(),
            "seasons": season_created,
            "stages": self.stages(season),
            **self.application_form(season),
            **self.criteria(season),
            "quiz": self.quiz(season),
            "interview": self.interviews(season),
            "tasks": self.assessment(season),
            "owner": self.owner(),
        }
        # Поля в порядке прежнего run_seed для стабильного вывода CLI.
        return {
            "roles": created["roles"],
            "seasons": created["seasons"],
            "stages": created["stages"],
            "questions": created["questions"],
            "sections": created["sections"],
            "criteria": created["criteria"],
            "markers": created["markers"],
            "quiz": created["quiz"],
            "interview": created["interview"],
            "tasks": created["tasks"],
            "owner": created["owner"],
        }


def run_seed(session: Session, owner_email: str | None = None) -> dict[str, int]:
    """Создать отсутствующие начальные данные. Коммит делает вызывающий."""
    if not owner_email or not owner_email.strip():
        raise SeedError("Не задан OWNER_EMAIL — укажите почту владельца через --owner-email или OWNER_EMAIL.")
    return SeedService(session, owner_email).run()
