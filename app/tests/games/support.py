"""Общие помощники тестов игр и теста: синтетические пользователи и клиенты."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.api.admin.quiz import router as admin_quiz_router
from app.api.cabinet.games import router as games_router
from app.api.cabinet.test import router as cabinet_test_router
from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import Gamekind, GameResults, QuizQuestions, Roles, Seasons, UserRoles, Users, Userstatus


def build_app() -> FastAPI:
    """Приложение с роутерами тикета 25: интегратор подключит их так же."""
    app = create_app()
    app.include_router(games_router)
    app.include_router(cabinet_test_router)
    app.include_router(admin_quiz_router)
    return app


def client_for(db: Session) -> TestClient:
    app = build_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def client_as(db: Session, user: Users) -> TestClient:
    client = client_for(db)
    token = start_session(db, user.id, Response(), secure=False)
    client.cookies.set(COOKIE, token)
    return client


def make_user(db: Session, **fields: Any) -> Users:
    suffix = new_cuid()[-8:]
    values: dict[str, Any] = {
        "id": new_cuid(),
        "email": f"{suffix}@example.com",
        "firstName": "Анна",
        "lastName": "Смирнова",
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(fields)
    if "nickname" in fields and "nicknameNorm" not in fields and fields["nickname"]:
        values["nicknameNorm"] = str(fields["nickname"]).lower()
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_staff(db: Session, permissions: list[str], name: str = "Мастер") -> Users:
    suffix = new_cuid()[-8:]
    role = Roles(
        id=new_cuid(),
        name=f"Роль {suffix}",
        slug=f"role-{suffix}",
        permissions=permissions,
        isSystem=False,
        priority=10,
        updatedAt=utcnow(),
    )
    user = make_user(db, firstName=name, lastName=f"Организатор {suffix}")
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def make_season(db: Session, *, current: bool = True) -> Seasons:
    if current:
        db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(
        id=new_cuid(),
        slug=f"season-{new_cuid()[-8:]}",
        title="Тестовый сезон",
        year=2026,
        isCurrent=current,
        updatedAt=utcnow(),
    )
    db.add(season)
    db.flush()
    return season


def add_quiz_question(
    db: Session,
    season_id: str,
    *,
    text: str,
    options: list[str],
    correct: int,
    order: int,
    is_active: bool = True,
) -> QuizQuestions:
    question = QuizQuestions(
        id=new_cuid(),
        seasonId=season_id,
        order=order,
        text=text,
        options=options,
        correct=correct,
        isActive=is_active,
        updatedAt=utcnow(),
    )
    db.add(question)
    db.flush()
    return question


def play(
    db: Session,
    user_id: str,
    game: str,
    score: int,
    *,
    moves: int | None = None,
    duration_ms: int = 10_000,
) -> GameResults:
    row = GameResults(
        id=new_cuid(),
        userId=user_id,
        game=Gamekind(game),
        score=score,
        moves=moves,
        durationMs=duration_ms,
        createdAt=utcnow(),
    )
    db.add(row)
    db.flush()
    return row
