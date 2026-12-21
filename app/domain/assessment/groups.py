"""Подгруппы ЦО, эксперты, задания, заметки и отметка явки."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import (
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentTaskNotes,
    AssessmentTasks,
    Users,
    t_assessment_experts,
)

TASK_NOTE_MAX = 2000
GROUP_NOTE_MAX = 4000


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
    query = select(AssessmentTasks).where(AssessmentTasks.seasonId == season_id).order_by(AssessmentTasks.order)
    if not all_items:
        query = query.where(AssessmentTasks.active.is_(True))
    return [
        {"id": t.id, "title": t.title, "order": t.order, "active": t.active}
        for t in session.execute(query).scalars().all()
    ]


def save_task(session: Session, season_id: str, data: dict[str, Any]) -> str:
    title = str(data.get("title") or "").strip()
    if not title:
        raise GroupError("Назовите задание.")
    task_id = data.get("id")
    if task_id:
        task = session.get(AssessmentTasks, task_id)
        if task is None or task.seasonId != season_id:
            raise GroupError("Задание не найдено.")
        task.title = title
        if "active" in data:
            task.active = bool(data["active"])
    else:
        last = (
            session.execute(
                select(func.max(AssessmentTasks.order)).where(AssessmentTasks.seasonId == season_id)
            ).scalar()
            or 0
        )
        task = AssessmentTasks(
            id=new_cuid(), seasonId=season_id, title=title, order=int(last) + 1, active=bool(data.get("active", True))
        )
        session.add(task)
    session.commit()
    return task.id


def delete_task(session: Session, season_id: str, task_id: str) -> str:
    task = session.get(AssessmentTasks, task_id)
    if task is None or task.seasonId != season_id:
        raise GroupError("Задание не найдено.")
    title = task.title
    session.execute(delete(AssessmentTasks).where(AssessmentTasks.id == task_id))
    session.commit()
    return title


def save_task_note(session: Session, *, task_id: str, application_id: str, author_id: str, text: str) -> None:
    if len(text) > TASK_NOTE_MAX:
        raise GroupError(f"Заметка — не длиннее {TASK_NOTE_MAX} знаков.")
    task = session.get(AssessmentTasks, task_id)
    if task is None:
        raise GroupError("Задание не найдено.")
    row = session.execute(
        select(AssessmentTaskNotes).where(
            AssessmentTaskNotes.taskId == task_id,
            AssessmentTaskNotes.applicationId == application_id,
            AssessmentTaskNotes.authorId == author_id,
        )
    ).scalar_one_or_none()
    if row is None:
        session.add(
            AssessmentTaskNotes(
                id=new_cuid(),
                taskId=task_id,
                applicationId=application_id,
                authorId=author_id,
                text=text,
                updatedAt=utcnow(),
            )
        )
    else:
        row.text = text
        row.updatedAt = utcnow()
    session.commit()


def save_group_note(session: Session, *, group_id: str, author_id: str, text: str) -> None:
    if len(text) > GROUP_NOTE_MAX:
        raise GroupError(f"Заметка — не длиннее {GROUP_NOTE_MAX} знаков.")
    if session.get(AssessmentGroups, group_id) is None:
        raise GroupError("Подгруппа не найдена.")
    row = session.execute(
        select(AssessmentGroupNotes).where(
            AssessmentGroupNotes.groupId == group_id, AssessmentGroupNotes.authorId == author_id
        )
    ).scalar_one_or_none()
    if row is None:
        session.add(
            AssessmentGroupNotes(id=new_cuid(), groupId=group_id, authorId=author_id, text=text, updatedAt=utcnow())
        )
    else:
        row.text = text
        row.updatedAt = utcnow()
    session.commit()


def load_notes(session: Session, season_id: str, group_id: str) -> dict[str, Any]:
    group = session.get(AssessmentGroups, group_id)
    if group is None or group.seasonId != season_id:
        raise GroupError("Подгруппа не найдена.")
    members = list(
        session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group_id))
        .scalars()
        .all()
    )
    tasks = load_tasks(session, season_id, all_items=True)
    experts = experts_of(session, group_id)
    task_notes = list(
        session.execute(
            select(AssessmentTaskNotes).where(
                AssessmentTaskNotes.taskId.in_([t["id"] for t in tasks] or [""]),
                AssessmentTaskNotes.applicationId.in_(members or [""]),
            )
        )
        .scalars()
        .all()
    )
    group_notes = list(
        session.execute(select(AssessmentGroupNotes).where(AssessmentGroupNotes.groupId == group_id)).scalars().all()
    )
    return {
        "tasks": [t for t in tasks if t["active"]],
        "members": members,
        "experts": experts,
        "taskNotes": [
            {"taskId": n.taskId, "applicationId": n.applicationId, "authorId": n.authorId, "text": n.text}
            for n in task_notes
        ],
        "groupNotes": [{"authorId": n.authorId, "text": n.text, "updatedAt": n.updatedAt} for n in group_notes],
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
