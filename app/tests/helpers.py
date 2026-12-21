from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    Criteria,
    FormQuestions,
    InterviewBookings,
    InterviewSlots,
    Reviews,
    ReviewScores,
    Roles,
    Seasons,
    SlotInterviewers,
    StageDecisions,
    UserRoles,
    Users,
    Userstatus,
)


def make_season(db: Session, slug: str | None = None, title: str = "Сезон") -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    suffix = new_cuid()[-8:]
    season = Seasons(
        id=new_cuid(),
        slug=slug or f"s-{suffix}",
        title=title,
        year=2026,
        isCurrent=True,
        updatedAt=utcnow(),
    )
    db.add(season)
    db.flush()
    return season


def make_user(db: Session, **kwargs: Any) -> Users:
    defaults: dict[str, Any] = {
        "id": new_cuid(),
        "email": f"{new_cuid()}@example.test",
        "updatedAt": utcnow(),
        "onboardedAt": utcnow(),
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
    }
    defaults.update(kwargs)
    user = Users(**defaults)
    db.add(user)
    db.flush()
    return user


def make_application(db: Session, season: Seasons, user: Users, **kwargs: Any) -> Applications:
    defaults: dict[str, Any] = {
        "id": new_cuid(),
        "seasonId": season.id,
        "userId": user.id,
        "status": "SUBMITTED",
        "updatedAt": utcnow(),
    }
    defaults.update(kwargs)
    application = Applications(**defaults)
    db.add(application)
    db.flush()
    return application


def make_candidate(
    db: Session,
    season: Seasons,
    *,
    first_name: str = "Анна",
    last_name: str = "Иванова",
    faculty: str | None = "ЮФ",
    course: str | None = "2",
    submitted: bool = True,
    submitted_at: datetime | None = None,
    **user_kwargs: Any,
) -> tuple[Users, Applications]:
    user = make_user(db, firstName=first_name, lastName=last_name, faculty=faculty, course=course, **user_kwargs)
    application = make_application(
        db,
        season,
        user,
        status="SUBMITTED" if submitted else "DRAFT",
        lastName=last_name,
        firstName=first_name,
        submittedAt=submitted_at if submitted else None,
    )
    return user, application


def make_criterion(
    db: Session,
    season: Seasons,
    stage: str = "APPLICATION",
    *,
    title: str = "Критерий",
    max_score: int = 4,
    order: int = 1,
) -> Criteria:
    criterion = Criteria(
        id=new_cuid(),
        seasonId=season.id,
        stageKind=stage,
        order=order,
        title=title,
        maxScore=max_score,
        levels=[],
    )
    db.add(criterion)
    db.flush()
    return criterion


def make_question(
    db: Session,
    season: Seasons,
    *,
    label: str = "Вопрос",
    stage: str = "APPLICATION",
    section: str = "О себе",
    order: int = 1,
    type_: str = "SINGLE_CHOICE",
    options: list[str] | None = None,
    format_: str | None = None,
) -> FormQuestions:
    question = FormQuestions(
        id=new_cuid(),
        seasonId=season.id,
        stageKind=stage,
        order=order,
        section=section,
        type=type_,
        label=label,
        required=True,
        options=options or [],
        format=format_,
        updatedAt=utcnow(),
    )
    db.add(question)
    db.flush()
    return question


def make_review(
    db: Session,
    application: Applications,
    reviewer: Users,
    stage: str,
    *,
    scores: list[tuple[Criteria, int]] | None = None,
    updated_at: datetime | None = None,
    assigned_at: datetime | None = None,
    comment: str | None = None,
) -> Reviews:
    review = Reviews(
        id=new_cuid(),
        applicationId=application.id,
        stageKind=stage,
        reviewerId=reviewer.id,
        assignedAt=assigned_at or utcnow(),
        updatedAt=updated_at or utcnow(),
        comment=comment,
    )
    db.add(review)
    db.flush()
    for criterion, score in scores or []:
        db.add(
            ReviewScores(
                id=new_cuid(),
                reviewId=review.id,
                criterionId=criterion.id,
                score=score,
            )
        )
    db.flush()
    return review


def make_role(db: Session, permissions: list[str] | None = None, name: str | None = None) -> Roles:
    suffix = new_cuid()[-8:]
    role = Roles(
        id=new_cuid(),
        name=name or f"Роль {suffix}",
        slug=f"r-{suffix}",
        permissions=permissions or [],
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    return role


def make_slot(
    db: Session,
    season: Seasons,
    starts_at: datetime,
    *,
    ends_at: datetime | None = None,
    location: str = "Главный корпус",
    room: str | None = None,
    master: Users | None = None,
    archived_at: datetime | None = None,
    created_at: datetime | None = None,
) -> InterviewSlots:
    from datetime import timedelta

    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=starts_at,
        endsAt=ends_at or (starts_at + timedelta(minutes=45)),
        location=location,
        capacity=1,
        room=room,
        archivedAt=archived_at,
        createdAt=created_at or utcnow(),
    )
    db.add(slot)
    db.flush()
    if master is not None:
        db.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=master.id))
        db.flush()
    return slot


def make_assessment_session(
    db: Session,
    season: Seasons,
    starts_at: datetime,
    *,
    title: str = "ЦО",
    reserve: bool = False,
    building: str | None = None,
    invited: Any = None,
) -> AssessmentSessions:
    session = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title=title,
        startsAt=starts_at,
        reserve=reserve,
        building=building,
        invited=invited,
        updatedAt=utcnow(),
    )
    db.add(session)
    db.flush()
    return session


def invite(
    db: Session,
    application: Applications,
    session: AssessmentSessions,
    *,
    answer: str | None = None,
    attended: bool = False,
    reserve_queued: bool = False,
) -> AssessmentInvites:
    row = AssessmentInvites(
        id=new_cuid(),
        applicationId=application.id,
        sessionId=session.id,
        attended=attended,
        reserveQueued=reserve_queued,
        answer=answer,
    )
    db.add(row)
    db.flush()
    return row


def book(db: Session, application: Applications, slot: InterviewSlots, **kwargs: Any) -> InterviewBookings:
    row = InterviewBookings(
        id=new_cuid(),
        applicationId=application.id,
        slotId=slot.id,
        createdAt=kwargs.get("created_at", utcnow()),
        cancelledAt=kwargs.get("cancelled_at"),
    )
    db.add(row)
    db.flush()
    return row


def decide(
    db: Session,
    application: Applications,
    outcome: str = "PASSED",
    *,
    stage: str = "INTERVIEW",
    published: bool = True,
    published_at: datetime | None = None,
) -> StageDecisions:
    row = StageDecisions(
        id=new_cuid(),
        applicationId=application.id,
        stageKind=stage,
        outcome=outcome,
        decidedAt=utcnow(),
        publishedAt=(published_at or utcnow()) if published else None,
    )
    db.add(row)
    db.flush()
    return row


def make_actor(db: Session, permissions: list[str], *, owner: bool = False) -> Users:
    suffix = new_cuid()[-8:]
    user = make_user(db, isOwner=owner, email=f"{suffix}@staff.test")
    if not owner:
        role = make_role(db, permissions)
        db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
        db.flush()
    return user


def client_for_user(app: Any, db: Session, user: Users) -> Any:
    from fastapi.testclient import TestClient
    from starlette.responses import Response

    token = start_session(db, user.id, Response(), secure=False)
    client = TestClient(app)
    client.cookies.set(COOKIE, token)
    return client
