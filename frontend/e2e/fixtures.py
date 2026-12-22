#!/usr/bin/env python
"""Подготовка синтетических данных для Playwright-сценариев.

Скрипт идемпотентно приводит базу к состоянию, на которое опираются
`frontend/e2e/cabinet/*` и `frontend/e2e/staff/*`:

* выполняет seed (роли, сезон, анкета, критерии, владелец `OWNER_EMAIL`);
* пересоздаёт демо-отбор (`@demo.local` — только выдуманные люди);
* создаёт служебные аккаунты E2E с известными паролями и правами;
* назначает одну анкету мастеру `master@demo.local`;
* создаёт живое приглашение с фиксированным токеном `e2e-invite-token`.

Запуск (из корня репозитория):

    DATABASE_URL=postgresql+psycopg://egor@localhost:5432/sha_run1_g \
    .venv/bin/python frontend/e2e/fixtures.py

Никаких реальных персональных данных здесь нет: почты только `@demo.local`,
`@e2e.test`, а имена вымышленные.
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://egor@localhost:5432/sha_run1_g")

from sqlalchemy import select  # noqa: E402
from sqlalchemy.engine import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.core.ids import new_cuid  # noqa: E402
from app.core.security.passwords import hash_password  # noqa: E402
from app.core.time import utcnow  # noqa: E402
from app.domain.auth.invites import hash_token  # noqa: E402
from app.domain.demo.scenario import DEMO_CANDIDATES, DEMO_DOMAIN, reset_demo  # noqa: E402
from app.domain.legacy.demo_applications import run_demo_applications  # noqa: E402
from app.domain.seed import run_seed  # noqa: E402
from app.models import (  # noqa: E402
    Applications,
    Notificationcategory,
    Notifications,
    Reviews,
    Roles,
    StaffInvites,
    UserRoles,
    Users,
    Userstatus,
)

OWNER_EMAIL = os.environ.get("OWNER_EMAIL", "owner@e2e.test")
STAFF_PASSWORD = os.environ.get("E2E_STAFF_PASSWORD", "Demo-password-123")
CANDIDATE_PASSWORD = os.environ.get("E2E_PASSWORD", "Candidate-password-123")
INVITE_TOKEN = os.environ.get("E2E_INVITE_TOKEN", "e2e-invite-token")
CANDIDATE_EMAIL = os.environ.get("E2E_LOGIN", "anya@demo.local")

FIXTURE_ROLES: dict[str, dict[str, Any]] = {
    "e2e-viewer": {
        "name": "E2E: просмотр всех анкет",
        "permissions": ["applications.view_all"],
        "color": "#a7bfff",
    },
    "e2e-decider": {
        "name": "E2E: решения",
        "permissions": ["applications.decide", "applications.view_all"],
        "color": "#ffdbac",
    },
    "e2e-assigner": {
        "name": "E2E: распределение и ЦО",
        "permissions": ["applications.assign", "applications.view_all"],
        "color": "#c6ffa8",
    },
    "e2e-interviewer": {
        "name": "E2E: собеседования",
        "permissions": ["interviews.manage", "applications.view_all"],
        "color": "#e9b6ff",
    },
}

FIXTURE_STAFF: list[dict[str, Any]] = [
    {"email": "owner@demo.local", "firstName": "Демо", "lastName": "Владелец", "owner": True, "roles": []},
    {"email": "master@demo.local", "firstName": "Демо", "lastName": "Мастер", "roles": ["master", "e2e-viewer"]},
    {"email": "decider@demo.local", "firstName": "Демо", "lastName": "Решающий", "roles": ["e2e-decider"]},
    {"email": "assigner@demo.local", "firstName": "Демо", "lastName": "Распределяющий", "roles": ["e2e-assigner"]},
    {"email": "interviewer@demo.local", "firstName": "Демо", "lastName": "Собеседующий", "roles": ["e2e-interviewer"]},
]


def _ensure_role(session: Session, slug: str, name: str, permissions: list[str], color: str | None = None) -> Roles:
    role = session.execute(select(Roles).where(Roles.slug == slug)).scalar_one_or_none()
    if role is None:
        role = Roles(
            id=new_cuid(),
            slug=slug,
            name=name,
            description="Синтетическая роль для E2E",
            permissions=permissions,
            color=color,
            isSystem=False,
            priority=5,
            updatedAt=utcnow(),
        )
        session.add(role)
        session.flush()
    return role


def _ensure_user(
    session: Session,
    *,
    email: str,
    first_name: str,
    last_name: str,
    password: str,
    is_owner: bool = False,
    onboarded: bool = True,
) -> Users:
    user = session.execute(select(Users).where(Users.email == email)).scalar_one_or_none()
    now = utcnow()
    if user is None:
        user = Users(
            id=new_cuid(),
            email=email,
            firstName=first_name,
            lastName=last_name,
            passwordHash=hash_password(password),
            passwordSetAt=now,
            mustChangePassword=False,
            status=Userstatus.ACTIVE,
            isOwner=is_owner,
            onboardedAt=now,
            createdAt=now,
            updatedAt=now,
        )
        session.add(user)
        session.flush()
    else:
        user.firstName = first_name
        user.lastName = last_name
        user.passwordHash = hash_password(password)
        user.passwordSetAt = now
        user.mustChangePassword = False
        user.status = Userstatus.ACTIVE
        user.isOwner = is_owner
        if onboarded and user.onboardedAt is None:
            user.onboardedAt = now
        user.updatedAt = now
        session.flush()
    return user


def _assign_role(session: Session, user: Users, role: Roles) -> None:
    exists = session.execute(
        select(UserRoles.id).where(UserRoles.userId == user.id, UserRoles.roleId == role.id)
    ).scalar_one_or_none()
    if exists is None:
        session.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
        session.flush()


def seed_fixtures(session: Session, owner_email: str = OWNER_EMAIL) -> dict[str, str]:
    # 1. Базовый seed и демо-отбор (только @demo.local).
    created = run_seed(session, owner_email)
    session.commit()

    reset_demo(session, utcnow())
    session.commit()

    run_demo_applications(session, utcnow())
    session.commit()
    _ = created

    roles = {role.slug: role for role in session.execute(select(Roles)).scalars().all()}
    for slug, data in FIXTURE_ROLES.items():
        roles[slug] = _ensure_role(session, slug, data["name"], data["permissions"], data.get("color"))
    session.flush()

    staff_users: dict[str, Users] = {}
    for entry in FIXTURE_STAFF:
        user = _ensure_user(
            session,
            email=entry["email"],
            first_name=entry["firstName"],
            last_name=entry["lastName"],
            password=STAFF_PASSWORD,
            is_owner=bool(entry.get("owner")),
            onboarded=True,
        )
        staff_users[entry["email"]] = user
        for slug in entry.get("roles", []):
            _assign_role(session, user, roles[slug])
    session.flush()

    # Кандидат для сценариев кабинета (демо-анкета в статусе DRAFT).
    candidate = _ensure_user(
        session,
        email=CANDIDATE_EMAIL,
        first_name="Аня",
        last_name="Смирнова",
        password=CANDIDATE_PASSWORD,
        onboarded=True,
    )
    if candidate.faculty is None:
        candidate.faculty = "МЭО"
        candidate.course = "2"
        candidate.studentId = "190000"
    session.flush()

    # Всем демо-кандидатам — один синтетический пароль для сценариев по состояниям.
    for person in DEMO_CANDIDATES:
        demo_user = session.execute(
            select(Users).where(Users.email == f"{person['key']}@{DEMO_DOMAIN}")
        ).scalar_one_or_none()
        if demo_user is not None:
            demo_user.passwordHash = hash_password(CANDIDATE_PASSWORD)
            demo_user.passwordSetAt = utcnow()
            demo_user.mustChangePassword = False
    session.flush()

    # Одно непрочитанное уведомление для проверки колокольчика.
    existing_note = session.execute(
        select(Notifications).where(Notifications.userId == candidate.id, Notifications.key == "e2e-anketa-open")
    ).scalar_one_or_none()
    if existing_note is None:
        session.add(
            Notifications(
                id=new_cuid(),
                userId=candidate.id,
                category=Notificationcategory.SELECTION,
                title="Анкета открыта",
                body="Заполните анкету до дедлайна — черновик сохраняется сам.",
                url="/cabinet/application",
                key="e2e-anketa-open",
                createdAt=utcnow(),
            )
        )
    session.flush()

    # Мастеру — одну анкету в проверку, чтобы на /staff была строка.
    master = staff_users["master@demo.local"]
    dasha = session.execute(select(Users).where(Users.email == "dasha@demo.local")).scalar_one_or_none()
    if dasha is not None:
        application = session.execute(
            select(Applications).where(Applications.userId == dasha.id).order_by(Applications.createdAt).limit(1)
        ).scalar_one_or_none()
        if application is not None:
            existing = session.execute(
                select(Reviews).where(
                    Reviews.applicationId == application.id,
                    Reviews.stageKind == "APPLICATION",
                    Reviews.reviewerId == master.id,
                )
            ).scalar_one_or_none()
            if existing is None:
                session.add(
                    Reviews(
                        id=new_cuid(),
                        applicationId=application.id,
                        stageKind="APPLICATION",
                        reviewerId=master.id,
                        assignedById=staff_users["owner@demo.local"].id,
                        assignedAt=utcnow(),
                        updatedAt=utcnow(),
                    )
                )
    session.flush()

    # Живое приглашение с фиксированным токеном (для invite.spec.ts).
    invitee_email = "invitee@demo.local"
    invitee = session.execute(select(Users).where(Users.email == invitee_email)).scalar_one_or_none()
    if invitee is None:
        now = utcnow()
        invitee = Users(
            id=new_cuid(),
            email=invitee_email,
            firstName="Демо",
            lastName="Приглашённый",
            status=Userstatus.ACTIVE,
            mustChangePassword=False,
            updatedAt=now,
            createdAt=now,
        )
        session.add(invitee)
        session.flush()
    session.execute(StaffInvites.__table__.delete().where(StaffInvites.tokenHash == hash_token(INVITE_TOKEN)))
    session.add(
        StaffInvites(
            id=new_cuid(),
            tokenHash=hash_token(INVITE_TOKEN),
            userId=invitee.id,
            createdById=staff_users["owner@demo.local"].id,
            expiresAt=utcnow() + timedelta(days=7),
        )
    )
    session.commit()

    return {
        "owner_email": owner_email,
        "candidate_email": CANDIDATE_EMAIL,
        "candidate_password": CANDIDATE_PASSWORD,
        "staff_password": STAFF_PASSWORD,
        "invite_token": INVITE_TOKEN,
        "invite_email": invitee_email,
        "demo_domain": DEMO_DOMAIN,
    }


def main() -> None:
    database_url = os.environ["DATABASE_URL"]
    engine = create_engine(database_url, pool_pre_ping=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    with factory() as session:
        info = seed_fixtures(session)
    engine.dispose()
    print("E2E-фикстуры готовы:")
    for key, value in info.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
