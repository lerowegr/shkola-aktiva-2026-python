"""Подгруппы ЦО, эксперты, задания, заметки и отметка явки."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import and_, delete, exists, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.assessment.capacity import lock_assessment_capacity
from app.domain.assessment.rules import as_naive, day_of, value_of
from app.domain.permissions import can
from app.domain.profile.onboarding import FACULTIES
from app.domain.users.actor import display_name, load_user
from app.models import (
    Applications,
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AssessmentTaskNotes,
    AssessmentTasks,
    AuditLogs,
    Reviews,
    Roles,
    Seasons,
    UserRoles,
    Users,
    Userstatus,
    t_assessment_experts,
)

TASK_NOTE_MAX = 2000
GROUP_NOTE_MAX = 4000
TASK_TITLE_MAX = 80
TITLE_MAX = 80
AUDIT_EVERY = timedelta(minutes=5)


class GroupError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------------------
# Заготовки оценок этапа ASSESSMENT
# ---------------------------------------------------------------------------


def _untouched_review_clauses() -> list[Any]:
    """Оценка ещё не начата: нет баллов, маркеров и комментария."""
    return [
        ~Reviews.review_scores.any(),
        ~Reviews.review_markers.any(),
        or_(Reviews.comment.is_(None), Reviews.comment == ""),
    ]


def _started_review_condition() -> Any:
    return or_(
        Reviews.review_scores.any(),
        Reviews.review_markers.any(),
        and_(Reviews.comment.is_not(None), Reviews.comment != ""),
    )


def ensure_reviews(session: Session, group_id: str, actor_id: str | None) -> None:
    """Оценки для всех пар «эксперт × кандидат» группы, которых ещё нет."""
    session.flush()
    expert_ids = list(
        session.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
        .scalars()
        .all()
    )
    member_ids = list(
        session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group_id))
        .scalars()
        .all()
    )
    if not expert_ids or not member_ids:
        return
    now = utcnow()
    rows = [
        {
            "id": new_cuid(),
            "applicationId": application_id,
            "stageKind": "ASSESSMENT",
            "reviewerId": reviewer_id,
            "assignedById": actor_id,
            "assignedAt": now,
            "updatedAt": now,
        }
        for reviewer_id in expert_ids
        for application_id in member_ids
    ]
    session.execute(
        pg_insert(Reviews)
        .values(rows)
        .on_conflict_do_nothing(index_elements=[Reviews.applicationId, Reviews.stageKind, Reviews.reviewerId])
    )


def drop_stale_reviews(session: Session, application_id: str, keep_reviewers: list[str]) -> None:
    """Убрать пустые заготовки кандидата у тех, кто больше не его эксперт."""
    conditions: list[Any] = [
        Reviews.applicationId == application_id,
        Reviews.stageKind == "ASSESSMENT",
        *_untouched_review_clauses(),
    ]
    if keep_reviewers:
        conditions.append(Reviews.reviewerId.not_in(keep_reviewers))
    session.execute(delete(Reviews).where(*conditions))


def sync_member_reviews(session: Session, application_id: str, group_id: str | None, actor_id: str | None) -> None:
    """Оценки кандидата после смены группы: новым экспертам — заготовки, пустые у прежних убрать."""
    experts: list[str] = []
    if group_id:
        experts = list(
            session.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
            .scalars()
            .all()
        )
    drop_stale_reviews(session, application_id, experts)
    if group_id:
        ensure_reviews(session, group_id, actor_id)


class _DayView:
    def __init__(self, invite: AssessmentInvites) -> None:
        self.sessionId = invite.sessionId
        self.answer = value_of(invite.answer) if invite.answer is not None else None
        self.reserveQueued = invite.reserveQueued


def _first_reserve_id(session: Session, season_id: str) -> str | None:
    return session.execute(
        select(AssessmentSessions.id)
        .where(AssessmentSessions.seasonId == season_id, AssessmentSessions.reserve.is_(True))
        .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        .limit(1)
    ).scalar_one_or_none()


def _experts_of_group(session: Session, group_id: str) -> list[str]:
    return list(
        session.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
        .scalars()
        .all()
    )


def _members_of_group(session: Session, group_id: str) -> list[str]:
    return list(
        session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group_id))
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# Группы
# ---------------------------------------------------------------------------


def save_group(session: Session, season_id: str, data: dict[str, Any], actor_id: str | None = None) -> str:
    title = str(data.get("title") or "").strip()
    if not title or len(title) > TITLE_MAX:
        raise GroupError("Название подгруппы — от 1 до 80 знаков.")

    lock_assessment_capacity(session, season_id)
    session_id = data.get("sessionId")
    slot = session.execute(
        select(AssessmentSessions).where(
            AssessmentSessions.id == session_id,
            AssessmentSessions.seasonId == season_id,
        )
    ).scalar_one_or_none()
    if slot is None:
        raise GroupError("Сбор не найден — обновите страницу.")

    group_id = data.get("id")
    found: AssessmentGroups | None = None
    if group_id:
        found = session.execute(
            select(AssessmentGroups).where(
                AssessmentGroups.id == group_id,
                AssessmentGroups.seasonId == season_id,
                AssessmentGroups.sessionId == slot.id,
            )
        ).scalar_one_or_none()
        if found is None:
            raise GroupError("Подгруппа не найдена в выбранном времени.")

    if "faculty" in data:
        raw_faculty = data.get("faculty")
        faculty = (str(raw_faculty).strip() if raw_faculty is not None else "") or None
    elif found is not None:
        faculty = found.faculty
    else:
        slot_faculties = list(slot.faculties or [])
        if len(slot_faculties) == 1:
            faculty = slot_faculties[0]
        elif slot.reserve:
            faculty = None
        else:
            raise GroupError("Выберите факультет подгруппы.")

    if faculty is not None and (
        faculty not in FACULTIES or ((slot.faculties or []) and faculty not in (slot.faculties or []))
    ):
        raise GroupError("Факультет не относится к этому времени ЦО.")

    if found is not None and faculty is not None:
        mismatched = session.execute(
            select(AssessmentMembers.id)
            .join(Applications, Applications.id == AssessmentMembers.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(
                AssessmentMembers.groupId == found.id,
                or_(Users.faculty.is_(None), Users.faculty != faculty),
            )
            .limit(1)
        ).scalar_one_or_none()
        if mismatched is not None:
            raise GroupError("В подгруппе есть кандидаты другого факультета. Сначала перенесите их.")

    now = utcnow()
    if found is not None:
        found.title = title
        found.faculty = faculty
        found.updatedAt = now
        if "building" in data:
            found.building = str(data.get("building") or "").strip() or None
        if "room" in data:
            found.room = str(data.get("room") or "").strip() or None
        if "note" in data:
            found.note = str(data.get("note") or "").strip() or None
        if "startsAt" in data:
            raw_starts = data.get("startsAt")
            if raw_starts in (None, ""):
                found.startsAt = None
            else:
                try:
                    found.startsAt = as_naive(raw_starts)
                except Exception as error:
                    raise GroupError("Укажите дату и время сбора.") from error
        session.flush()
        ensure_reviews(session, found.id, actor_id)
        session.commit()
        return found.id

    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season_id,
        sessionId=slot.id,
        title=title,
        faculty=faculty,
        building=(str(data.get("building") or "").strip() or None) if "building" in data else None,
        room=(str(data.get("room") or "").strip() or None) if "room" in data else None,
        note=(str(data.get("note") or "").strip() or None) if "note" in data else None,
        createdAt=now,
        updatedAt=now,
    )
    if "startsAt" in data and data.get("startsAt") not in (None, ""):
        try:
            group.startsAt = as_naive(data.get("startsAt"))
        except Exception as error:
            raise GroupError("Укажите дату и время сбора.") from error
    session.add(group)
    session.flush()
    ensure_reviews(session, group.id, actor_id)
    session.commit()
    return group.id


def delete_group_info(session: Session, group_id: str, season_id: str | None = None) -> dict[str, Any]:
    conditions: list[Any] = [AssessmentGroups.id == group_id]
    if season_id is not None:
        conditions.append(AssessmentGroups.seasonId == season_id)
    group = session.execute(select(AssessmentGroups).where(*conditions)).scalar_one_or_none()
    if group is None:
        raise GroupError("Группа не найдена — обновите страницу.")

    application_ids = _members_of_group(session, group.id)
    experts = _experts_of_group(session, group.id)
    if application_ids and experts:
        session.execute(
            delete(Reviews).where(
                Reviews.stageKind == "ASSESSMENT",
                Reviews.applicationId.in_(application_ids),
                Reviews.reviewerId.in_(experts),
                *_untouched_review_clauses(),
            )
        )
    session.execute(delete(AssessmentGroups).where(AssessmentGroups.id == group.id))
    kept = 0
    if application_ids and experts:
        kept = int(
            session.execute(
                select(func.count())
                .select_from(Reviews)
                .where(
                    Reviews.stageKind == "ASSESSMENT",
                    Reviews.applicationId.in_(application_ids),
                    Reviews.reviewerId.in_(experts),
                )
            ).scalar_one()
        )
    title = group.title
    session.commit()
    return {"title": title, "members": len(application_ids), "kept": kept}


def delete_group(session: Session, group_id: str, season_id: str | None = None) -> str:
    info = delete_group_info(session, group_id, season_id=season_id)
    return str(info["title"])


def set_experts_details(
    session: Session,
    group_id: str,
    user_ids: list[str],
    actor_id: str | None = None,
    season_id: str | None = None,
) -> dict[str, Any]:
    conditions: list[Any] = [AssessmentGroups.id == group_id]
    if season_id is not None:
        conditions.append(AssessmentGroups.seasonId == season_id)
    group = session.execute(select(AssessmentGroups).where(*conditions)).scalar_one_or_none()
    if group is None:
        raise GroupError("Группа не найдена — обновите страницу.")

    member_ids = _members_of_group(session, group.id)
    current = _experts_of_group(session, group.id)
    wanted = list(dict.fromkeys(user_ids or []))

    valid: list[str] = []
    if wanted:
        valid = list(
            session.execute(
                select(Users.id).where(
                    Users.id.in_(wanted),
                    Users.status == Userstatus.ACTIVE,
                    exists().where(
                        UserRoles.userId == Users.id,
                        Roles.id == UserRoles.roleId,
                        Roles.permissions.contains(["applications.review"]),
                    ),
                )
            )
            .scalars()
            .all()
        )
    if len(valid) != len(wanted):
        raise GroupError("Оценивать могут только мастера отбора — обновите список.")

    added = [user_id for user_id in wanted if user_id not in current]
    removed = [user_id for user_id in current if user_id not in wanted]

    if removed and member_ids:
        started = (
            session.execute(
                select(Users)
                .join(Reviews, Reviews.reviewerId == Users.id)
                .where(
                    Reviews.stageKind == "ASSESSMENT",
                    Reviews.reviewerId.in_(removed),
                    Reviews.applicationId.in_(member_ids),
                    _started_review_condition(),
                )
                .limit(1)
            )
            .scalars()
            .first()
        )
        if started is not None:
            raise GroupError(
                f"{display_name(started)} уже оценивает кандидатов этой группы — снять нельзя: оценки пропали бы."
            )

    if removed:
        session.execute(
            delete(t_assessment_experts).where(
                t_assessment_experts.c.groupId == group.id,
                t_assessment_experts.c.userId.in_(removed),
            )
        )
    if added:
        session.execute(
            insert(t_assessment_experts).values([{"groupId": group.id, "userId": user_id} for user_id in added])
        )
    if removed and member_ids:
        session.execute(
            delete(Reviews).where(
                Reviews.stageKind == "ASSESSMENT",
                Reviews.reviewerId.in_(removed),
                Reviews.applicationId.in_(member_ids),
                *_untouched_review_clauses(),
            )
        )
    session.flush()
    ensure_reviews(session, group.id, actor_id)
    session.commit()
    return {"count": len(wanted), "added": added, "removed": removed}


def set_experts(
    session: Session,
    group_id: str,
    user_ids: list[str],
    actor_id: str | None = None,
    season_id: str | None = None,
) -> int:
    info = set_experts_details(session, group_id, user_ids, actor_id=actor_id, season_id=season_id)
    return int(info["count"])


# ---------------------------------------------------------------------------
# Кандидаты
# ---------------------------------------------------------------------------

_UNSET: Any = object()


def place_member(
    session: Session,
    season_id: str,
    application_id: str,
    group_id: Any = _UNSET,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Положить кандидата в подгруппу, перенести или убрать (groupId = None)."""
    if group_id is _UNSET:
        # Совместимость со старым вызовом place_member(session, group_id, application_id).
        legacy_group_id = season_id
        legacy_group = session.get(AssessmentGroups, legacy_group_id)
        if legacy_group is None:
            raise GroupError("Подгруппа не найдена — обновите страницу.")
        season_id = legacy_group.seasonId
        group_id = legacy_group_id

    target_id: str | None = group_id if isinstance(group_id, str) else None

    row = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.id == application_id,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    ).first()
    if row is None:
        raise GroupError("Кандидат не найден — обновите страницу.")
    application, applicant = row

    from_row = session.execute(
        select(AssessmentGroups.id, AssessmentGroups.title)
        .join(AssessmentMembers, AssessmentMembers.groupId == AssessmentGroups.id)
        .where(AssessmentMembers.applicationId == application_id)
    ).first()
    from_id = from_row[0] if from_row is not None else None
    from_title = from_row[1] if from_row is not None else None

    to_title: str | None = None
    target_experts: list[str] = []
    if target_id is not None:
        target_row = session.execute(
            select(
                AssessmentGroups.id,
                AssessmentGroups.title,
                AssessmentGroups.sessionId,
                AssessmentGroups.faculty,
            ).where(
                AssessmentGroups.id == target_id,
                AssessmentGroups.seasonId == season_id,
            )
        ).first()
        if target_row is None:
            raise GroupError("Подгруппа не найдена — обновите страницу.")
        to_id, to_title, to_session_id, to_faculty = target_row
        if to_faculty and to_faculty != applicant.faculty:
            raise GroupError("Кандидат другого факультета — выберите подгруппу его факультета в этом времени.")
        if to_session_id:
            invite = session.execute(
                select(AssessmentInvites).where(AssessmentInvites.applicationId == application_id)
            ).scalar_one_or_none()
            reserve_id = _first_reserve_id(session, season_id)
            if invite is None:
                raise GroupError("Кандидат не приглашён на центр оценки — сначала пригласите его на сбор.")
            answer = value_of(invite.answer) if invite.answer is not None else None
            day = invite.sessionId if answer == "CANT" else day_of(_DayView(invite), reserve_id)
            if day != to_session_id:
                raise GroupError("Этот кандидат придёт в другой день — положите его в подгруппу того сбора.")
        target_experts = _experts_of_group(session, to_id)
    else:
        to_id = None

    if from_id == to_id:
        return {"from": from_title, "to": to_title if to_id is not None else None, "kept": 0}

    lock_assessment_capacity(session, season_id)
    if to_id is not None:
        group_row = session.execute(
            select(AssessmentGroups.faculty, AssessmentGroups.sessionId).where(AssessmentGroups.id == to_id)
        ).first()
        if group_row is None:
            raise GroupError("Подгруппа не найдена — обновите страницу.")
        group_faculty, group_session_id = group_row
        if group_session_id:
            current = session.execute(
                select(AssessmentInvites).where(AssessmentInvites.applicationId == application_id)
            ).scalar_one_or_none()
            reserve_id = _first_reserve_id(session, season_id)
            current_day: str | None = None
            if current is not None:
                current_answer = value_of(current.answer) if current.answer is not None else None
                current_day = current.sessionId if current_answer == "CANT" else day_of(_DayView(current), reserve_id)
            if current is None or current_day != group_session_id:
                raise GroupError("Запись кандидата изменилась. Обновите страницу и выберите подгруппу его времени.")
        current_faculty = session.execute(
            select(Users.faculty)
            .join(Applications, Applications.userId == Users.id)
            .where(Applications.id == application_id)
        ).scalar_one_or_none()
        if group_faculty and group_faculty != current_faculty:
            raise GroupError("Кандидат другого факультета.")
        member = session.execute(
            select(AssessmentMembers).where(AssessmentMembers.applicationId == application_id)
        ).scalar_one_or_none()
        now = utcnow()
        if member is None:
            session.add(
                AssessmentMembers(
                    id=new_cuid(),
                    groupId=to_id,
                    applicationId=application_id,
                    addedAt=now,
                )
            )
        else:
            member.groupId = to_id
            member.addedAt = now
        session.flush()
    else:
        session.execute(delete(AssessmentMembers).where(AssessmentMembers.applicationId == application_id))
        session.flush()

    drop_stale_reviews(session, application_id, target_experts)
    if to_id is not None:
        ensure_reviews(session, to_id, actor_id)
        session.execute(
            update(AssessmentInvites).where(AssessmentInvites.applicationId == application_id).values(attended=True)
        )
        session.flush()

    count_conditions: list[Any] = [
        Reviews.applicationId == application_id,
        Reviews.stageKind == "ASSESSMENT",
    ]
    if target_experts:
        count_conditions.append(Reviews.reviewerId.not_in(target_experts))
    kept = int(session.execute(select(func.count()).select_from(Reviews).where(*count_conditions)).scalar_one())
    session.commit()
    return {"from": from_title, "to": to_title if to_id is not None else None, "kept": kept}


def remove_member(
    session: Session,
    group_id: str,
    application_id: str,
    season_id: str | None = None,
    actor_id: str | None = None,
) -> None:
    if season_id is None:
        season_id = session.execute(
            select(AssessmentGroups.seasonId).where(AssessmentGroups.id == group_id)
        ).scalar_one_or_none()
        if season_id is None:
            raise GroupError("Подгруппа не найдена — обновите страницу.")
    place_member(session, season_id, application_id, None, actor_id)


def experts_of(session: Session, group_id: str) -> list[str]:
    return _experts_of_group(session, group_id)


def load_tasks(session: Session, season_id: str, all_items: bool = False) -> list[dict[str, Any]]:
    query = (
        select(AssessmentTasks)
        .where(AssessmentTasks.seasonId == season_id)
        .order_by(AssessmentTasks.order, AssessmentTasks.title)
    )
    if not all_items:
        query = query.where(AssessmentTasks.active.is_(True))
    return [
        {"id": t.id, "title": t.title, "order": t.order, "active": t.active}
        for t in session.execute(query).scalars().all()
    ]


def save_task(session: Session, season_id: str, data: dict[str, Any]) -> str:
    title = str(data.get("title") or "").strip()
    if not title:
        raise GroupError("Назовите задание — например, «Рефлексия».")
    if len(title) > TASK_TITLE_MAX:
        raise GroupError(f"Название — до {TASK_TITLE_MAX} знаков.")
    task_id = data.get("id")
    if task_id:
        task = session.execute(
            select(AssessmentTasks).where(AssessmentTasks.id == task_id, AssessmentTasks.seasonId == season_id)
        ).scalar_one_or_none()
        if task is None:
            raise GroupError("Задание не найдено — обновите страницу.")
        task.title = title
        if data.get("order") is not None:
            task.order = int(data["order"])
        if data.get("active") is not None:
            task.active = bool(data["active"])
    else:
        last = (
            session.execute(
                select(func.max(AssessmentTasks.order)).where(AssessmentTasks.seasonId == season_id)
            ).scalar()
            or 0
        )
        order = int(data["order"]) if data.get("order") is not None else int(last) + 1
        active = True if data.get("active") is None else bool(data["active"])
        task = AssessmentTasks(
            id=new_cuid(),
            seasonId=season_id,
            title=title,
            order=order,
            active=active,
        )
        session.add(task)
    session.commit()
    return task.id


def delete_task(session: Session, season_id: str, task_id: str) -> str:
    task = session.execute(
        select(AssessmentTasks).where(AssessmentTasks.id == task_id, AssessmentTasks.seasonId == season_id)
    ).scalar_one_or_none()
    if task is None:
        raise GroupError("Задание не найдено — обновите страницу.")
    notes = int(
        session.execute(
            select(func.count()).select_from(AssessmentTaskNotes).where(AssessmentTaskNotes.taskId == task.id)
        ).scalar_one()
    )
    if notes > 0:
        raise GroupError(f"К заданию уже есть комментарии экспертов ({notes}) — его можно только выключить.")
    title = task.title
    session.execute(delete(AssessmentTasks).where(AssessmentTasks.id == task_id))
    session.commit()
    return title


def note_access(session: Session, actor: Any, group_id: str) -> dict[str, bool]:
    """Кто может читать заметки подгруппы и может ли писать — как noteAccess исходника."""
    expert = (
        session.execute(
            select(t_assessment_experts.c.userId).where(
                t_assessment_experts.c.groupId == group_id,
                t_assessment_experts.c.userId == actor.id,
            )
        ).scalar_one_or_none()
        is not None
    )
    write = expert and can(actor, "applications.review")
    read = write or can(actor, "applications.view_all") or can(actor, "applications.assign")
    return {"read": bool(read), "write": bool(write)}


def save_task_note(
    session: Session,
    *,
    task_id: str,
    application_id: str,
    author_id: str,
    text: str,
    season_id: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if len(text) > TASK_NOTE_MAX:
        return {"ok": False, "message": f"Не длиннее {TASK_NOTE_MAX} знаков — сократите текст."}
    task_query = select(AssessmentTasks).where(AssessmentTasks.id == task_id)
    if season_id:
        task_query = task_query.where(AssessmentTasks.seasonId == season_id)
    task = session.execute(task_query).scalar_one_or_none()
    if task is None:
        return {"ok": False, "message": "Задание не найдено — обновите страницу."}
    effective_season = season_id or task.seasonId
    member_group = session.execute(
        select(AssessmentGroups.id)
        .join(AssessmentMembers, AssessmentMembers.groupId == AssessmentGroups.id)
        .join(t_assessment_experts, t_assessment_experts.c.groupId == AssessmentGroups.id)
        .where(
            AssessmentMembers.applicationId == application_id,
            AssessmentGroups.seasonId == effective_season,
            t_assessment_experts.c.userId == author_id,
        )
    ).scalar_one_or_none()
    if member_group is None:
        return {
            "ok": False,
            "message": "Кандидат не в вашей подгруппе — комментировать его могут её эксперты.",
        }
    row = session.execute(
        select(AssessmentTaskNotes).where(
            AssessmentTaskNotes.taskId == task.id,
            AssessmentTaskNotes.applicationId == application_id,
            AssessmentTaskNotes.authorId == author_id,
        )
    ).scalar_one_or_none()
    if text.strip() == "":
        if row is not None:
            session.delete(row)
    elif row is None:
        session.add(
            AssessmentTaskNotes(
                id=new_cuid(),
                taskId=task.id,
                applicationId=application_id,
                authorId=author_id,
                text=text,
                updatedAt=utcnow(),
            )
        )
    else:
        row.text = text
        row.updatedAt = utcnow()
    _audit_throttled(
        session,
        context,
        actor_id=author_id,
        action="assessment.task_note",
        entity_type="application",
        entity_id=application_id,
        meta={"task": task.title, "groupId": member_group},
    )
    session.commit()
    return {"ok": True}


def save_group_note(
    session: Session,
    *,
    group_id: str,
    author_id: str,
    text: str,
    season_id: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if len(text) > GROUP_NOTE_MAX:
        return {"ok": False, "message": f"Не длиннее {GROUP_NOTE_MAX} знаков — сократите текст."}
    group_query = (
        select(AssessmentGroups)
        .join(t_assessment_experts, t_assessment_experts.c.groupId == AssessmentGroups.id)
        .where(AssessmentGroups.id == group_id, t_assessment_experts.c.userId == author_id)
    )
    if season_id:
        group_query = group_query.where(AssessmentGroups.seasonId == season_id)
    group = session.execute(group_query).scalar_one_or_none()
    if group is None:
        return {"ok": False, "message": "Это не ваша подгруппа — фон пишут её эксперты."}
    row = session.execute(
        select(AssessmentGroupNotes).where(
            AssessmentGroupNotes.groupId == group.id, AssessmentGroupNotes.authorId == author_id
        )
    ).scalar_one_or_none()
    if text.strip() == "":
        if row is not None:
            session.delete(row)
    elif row is None:
        session.add(
            AssessmentGroupNotes(
                id=new_cuid(),
                groupId=group.id,
                authorId=author_id,
                text=text,
                updatedAt=utcnow(),
            )
        )
    else:
        row.text = text
        row.updatedAt = utcnow()
    _audit_throttled(
        session,
        context,
        actor_id=author_id,
        action="assessment.group_note",
        entity_type="assessment_group",
        entity_id=group.id,
        meta={"title": group.title},
    )
    session.commit()
    return {"ok": True}


def _audit_throttled(
    session: Session,
    context: dict[str, Any] | None,
    *,
    actor_id: str,
    action: str,
    entity_type: str,
    entity_id: str,
    meta: dict[str, Any],
) -> None:
    now = utcnow()
    recent = session.execute(
        select(AuditLogs.id)
        .where(
            AuditLogs.actorId == actor_id,
            AuditLogs.action == action,
            AuditLogs.entityId == entity_id,
            AuditLogs.createdAt > now - AUDIT_EVERY,
        )
        .limit(1)
    ).scalar_one_or_none()
    if recent is not None:
        return
    if context is None:
        ip = None
        user_agent = None
    elif isinstance(context, dict):
        ip = context.get("ip")
        user_agent = context.get("userAgent")
    else:
        ip = getattr(context, "ip", None)
        user_agent = getattr(context, "user_agent", None) or getattr(context, "userAgent", None)
    write_audit(
        session,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        meta=meta,
        ip=ip,
        user_agent=user_agent,
    )


def load_notes(
    session: Session,
    season_id: str,
    group_id: str,
    viewer_id: str | None = None,
    *,
    viewer: Any | None = None,
) -> dict[str, Any]:
    effective_viewer_id = (
        viewer_id if viewer_id is not None else (getattr(viewer, "id", None) if viewer is not None else None)
    )
    if viewer is not None:
        if not note_access(session, viewer, group_id)["read"]:
            raise GroupError("Эта подгруппа не ваша.")
    elif viewer_id is not None:
        actor = load_user(session, viewer_id)
        if actor is None or not note_access(session, actor, group_id)["read"]:
            raise GroupError("Эта подгруппа не ваша.")
    group = session.execute(
        select(AssessmentGroups).where(AssessmentGroups.id == group_id, AssessmentGroups.seasonId == season_id)
    ).scalar_one_or_none()
    if group is None:
        raise GroupError("Подгруппа не найдена.")
    members = list(
        session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group_id))
        .scalars()
        .all()
    )
    tasks = load_tasks(session, season_id)
    experts_users = list(
        session.execute(
            select(Users)
            .join(t_assessment_experts, t_assessment_experts.c.userId == Users.id)
            .where(t_assessment_experts.c.groupId == group_id)
        )
        .scalars()
        .all()
    )
    task_rows: list[tuple[AssessmentTaskNotes, Users]] = []
    if members:
        task_rows = list(
            session.execute(
                select(AssessmentTaskNotes, Users)
                .join(AssessmentTasks, AssessmentTasks.id == AssessmentTaskNotes.taskId)
                .join(Users, Users.id == AssessmentTaskNotes.authorId)
                .where(
                    AssessmentTasks.seasonId == season_id,
                    AssessmentTaskNotes.applicationId.in_(members),
                )
            ).all()
        )
    group_rows = list(
        session.execute(
            select(AssessmentGroupNotes, Users)
            .join(Users, Users.id == AssessmentGroupNotes.authorId)
            .where(AssessmentGroupNotes.groupId == group_id)
        ).all()
    )
    columns = [
        {"id": user.id, "name": display_name(user), "isMine": user.id == effective_viewer_id, "expert": True}
        for user in experts_users
    ]
    columns.sort(key=lambda column: str(column["name"]).casefold())
    known = {column["id"] for column in columns}
    others: dict[str, dict[str, Any]] = {}
    for _note, author in [*task_rows, *group_rows]:
        if author.id in known or author.id in others:
            continue
        others[author.id] = {
            "id": author.id,
            "name": display_name(author),
            "isMine": author.id == effective_viewer_id,
            "expert": False,
        }
    columns.extend(sorted(others.values(), key=lambda column: str(column["name"]).casefold()))
    return {
        "columns": columns,
        "tasks": [{"id": task["id"], "title": task["title"]} for task in tasks],
        "taskNotes": [
            {
                "taskId": note.taskId,
                "applicationId": note.applicationId,
                "authorId": note.authorId,
                "text": note.text,
            }
            for note, _author in task_rows
        ],
        "groupNotes": [{"authorId": note.authorId, "text": note.text} for note, _author in group_rows],
    }


def set_attended(
    session: Session,
    season_id: str | None = None,
    application_id: str | bool | None = None,
    attended: bool = True,
) -> None:
    """Отметка «пришёл» по приглашению кандидата в текущем сезоне."""
    if isinstance(application_id, bool):
        # Совместимость со старым вызовом set_attended(session, application_id, attended).
        attended = application_id
        application_id = season_id
        season_id = None
    if season_id is None:
        season_id = session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if not isinstance(application_id, str) or not application_id or season_id is None:
        raise GroupError("Кандидат не приглашён на центр оценки — сначала пригласите его.")
    result = session.execute(
        update(AssessmentInvites)
        .where(
            AssessmentInvites.applicationId == application_id,
            AssessmentInvites.sessionId.in_(
                select(AssessmentSessions.id).where(AssessmentSessions.seasonId == season_id)
            ),
        )
        .values(attended=attended)
    )
    if int(getattr(result, "rowcount", 0) or 0) == 0:
        raise GroupError("Кандидат не приглашён на центр оценки — сначала пригласите его.")
    session.commit()


def non_attendance(session: Session, season_id: str) -> list[dict[str, Any]]:
    invites = (
        session.execute(
            select(AssessmentInvites).where(
                AssessmentInvites.sessionId.in_(
                    select(AssessmentGroups.sessionId).where(
                        AssessmentGroups.seasonId == season_id, AssessmentGroups.sessionId.is_not(None)
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "applicationId": invite.applicationId,
            "sessionId": invite.sessionId,
            "answer": getattr(invite.answer, "value", invite.answer),
            "attended": invite.attended,
        }
        for invite in invites
        if not invite.attended
    ]
