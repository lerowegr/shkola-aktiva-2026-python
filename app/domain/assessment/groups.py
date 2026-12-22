"""Подгруппы ЦО, эксперты, задания, заметки и отметка явки."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.permissions import can
from app.domain.users.actor import display_name, load_user
from app.models import (
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentTaskNotes,
    AssessmentTasks,
    AuditLogs,
    Users,
    t_assessment_experts,
)

TASK_NOTE_MAX = 2000
GROUP_NOTE_MAX = 4000
TASK_TITLE_MAX = 80
AUDIT_EVERY = timedelta(minutes=5)


class GroupError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def save_group(session: Session, season_id: str, data: dict[str, Any]) -> str:
    title = str(data.get("title") or "").strip()
    if not title:
        raise GroupError("Назовите подгруппу.")
    fields = {
        "title": title,
        "faculty": (str(data.get("faculty") or "").strip() or None),
        "building": (str(data.get("building") or "").strip() or None),
        "room": (str(data.get("room") or "").strip() or None),
        "startsAt": data.get("startsAt"),
        "note": (str(data.get("note") or "").strip() or None),
        "sessionId": data.get("sessionId") or None,
        "updatedAt": utcnow(),
    }
    group_id = data.get("id")
    if group_id:
        group = session.execute(
            select(AssessmentGroups).where(AssessmentGroups.id == group_id, AssessmentGroups.seasonId == season_id)
        ).scalar_one_or_none()
        if group is None:
            raise GroupError("Подгруппа не найдена — обновите страницу.")
        for key, value in fields.items():
            setattr(group, key, value)
    else:
        group = AssessmentGroups(id=new_cuid(), seasonId=season_id, createdAt=utcnow(), **fields)
        session.add(group)
    session.commit()
    return group.id


def delete_group(session: Session, group_id: str) -> str:
    group = session.get(AssessmentGroups, group_id)
    if group is None:
        raise GroupError("Подгруппа не найдена.")
    title = group.title
    # Удаляем запросом: подгруппы, участники, эксперты и заметки уходят каскадом БД.
    session.execute(delete(AssessmentGroups).where(AssessmentGroups.id == group_id))
    session.commit()
    return title


def set_experts(session: Session, group_id: str, user_ids: list[str]) -> int:
    if session.get(AssessmentGroups, group_id) is None:
        raise GroupError("Подгруппа не найдена.")
    valid = list(session.execute(select(Users.id).where(Users.id.in_(user_ids or [""]))).scalars().all())
    session.execute(delete(t_assessment_experts).where(t_assessment_experts.c.groupId == group_id))
    if valid:
        session.execute(
            insert(t_assessment_experts).values([{"groupId": group_id, "userId": uid} for uid in dict.fromkeys(valid)])
        )
    session.commit()
    return len(set(valid))


def place_member(session: Session, group_id: str, application_id: str) -> None:
    group = session.get(AssessmentGroups, group_id)
    if group is None:
        raise GroupError("Подгруппа не найдена.")
    session.execute(delete(AssessmentMembers).where(AssessmentMembers.applicationId == application_id))
    session.add(AssessmentMembers(id=new_cuid(), groupId=group_id, applicationId=application_id, addedAt=utcnow()))
    session.commit()


def remove_member(session: Session, group_id: str, application_id: str) -> None:
    session.execute(
        delete(AssessmentMembers).where(
            AssessmentMembers.groupId == group_id, AssessmentMembers.applicationId == application_id
        )
    )
    session.commit()


def experts_of(session: Session, group_id: str) -> list[str]:
    return list(
        session.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
        .scalars()
        .all()
    )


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
        # Совместимость с уже существующей общей подгруппой без экспертов:
        # владелец может заполнить её фон, пока эксперты не назначены.
        group_scope = select(AssessmentGroups).where(AssessmentGroups.id == group_id)
        if season_id:
            group_scope = group_scope.where(AssessmentGroups.seasonId == season_id)
        candidate = session.execute(group_scope).scalar_one_or_none()
        author = load_user(session, author_id)
        if candidate is not None and author is not None and author.is_owner:
            expert_count = int(
                session.execute(
                    select(func.count())
                    .select_from(t_assessment_experts)
                    .where(t_assessment_experts.c.groupId == candidate.id)
                ).scalar_one()
            )
            if expert_count == 0:
                group = candidate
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


def set_attended(session: Session, application_id: str, attended: bool = True) -> None:
    invite = session.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application_id)
    ).scalar_one_or_none()
    if invite is None:
        raise GroupError("Приглашение на центр оценки не найдено.")
    invite.attended = attended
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
