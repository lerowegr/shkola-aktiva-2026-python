"""Люди, роли, приглашения, команда, кабинет организатора и журнал действий."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.form import format_value
from app.domain.applications.review import review_summary
from app.domain.auth.invites import create_invite
from app.domain.messages import list_threads
from app.domain.permissions import PERMISSION_GROUPS, PERMISSION_KEYS, can, can_grant_role, sanitize_permissions
from app.domain.profile.nickname import reset_nickname
from app.domain.stages import current_season
from app.domain.users.actor import CurrentUser, display_name
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentMembers,
    AuditLogs,
    Criteria,
    InterviewNotes,
    InterviewSlots,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Roles,
    Seasons,
    Sessions,
    SlotInterviewers,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
    t_assessment_experts,
)

AUDIT_PAGE = 50
STAGES_ME = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё' -]{0,59}$")

AUDIT_LABELS: dict[str, str] = {
    "auth.email_login": "Вход по коду на почту (прежний способ)",
    "auth.password_login": "Вход по паролю",
    "profile.onboarding": "Знакомство: данные о себе и для входа",
    "auth.password_change": "Смена пароля",
    "auth.temp_password": "Временный пароль из бота",
    "auth.telegram_login": "Вход через Telegram",
    "auth.telegram_miniapp": "Вход из Mini App",
    "invite.create": "Приглашение организатора",
    "invite.accept": "Пароль по приглашению",
    "application.submit": "Отправка анкеты",
    "application.accept_by_staff": "Анкета принята организатором",
    "application.assign_all": "Распределение анкет",
    "application.reassign": "Передача анкеты другому мастеру",
    "review.score": "Балл по критерию",
    "review.text": "Маркер или комментарий",
    "decision.set": "Решение по кандидату",
    "decision.bulk": "Решения по порогу",
    "decision.publish": "Публикация результатов",
    "decision.reserve_promoted": "Кандидат приглашён из резерва",
    "decision.comment_add": "Комментарий к итоговому решению",
    "decision.export": "Выгрузка принятых и резерва в Excel",
    "stage.update": "Даты и режим этапа",
    "interview.invites_send": "Приглашение на собеседования",
    "interview.room_update": "Изменение аудитории собеседования",
    "interview.booking_manage": "Ручное изменение записи на собеседование",
    "interview.slot_interviewers": "Изменение мастера собеседования",
    "interview.slots_create": "Нарезка слотов",
    "interview.schedule_import": "Загрузка расписания собеседований из таблицы",
    "interview.schedule_reflow": "Пересчёт собеседований с перерывами и переносом записей",
    "interview.slot_restore": "Восстановление снятого слота собеседования",
    "interview.reserve_invites_schedule": "Запланированы приглашения участникам резервного ЦО",
    "interview.reserve_invites_send": "Отправлены приглашения участникам резервного ЦО",
    "message.reply": "Ответ участнику",
    "interview.export": "Выгрузка расписания собеседований в Excel",
    "candidate.export": "Выгрузка данных кандидатов в Excel",
    "interview.bot_announcement": "Сообщили кандидатам о записи через бота",
    "interview.bot_update": "Собеседование изменено через Telegram",
    "interview.slot_delete": "Удаление слота",
    "role.save": "Изменение роли",
    "role.delete": "Удаление роли",
    "role.grant": "Выдача роли",
    "role.revoke": "Снятие роли",
    "user.block": "Блокировка",
    "user.delete": "Удаление организатора",
    "staff.profile": "Организатор поправил имя",
    "form.portrait": "Портрет участника перенесён из таблиц",
    "quiz.export": "Выгрузка результатов теста про ША",
    "user.password_reset": "Новый пароль из консоли сервера",
    "assessment.group.create": "ЦО: подгруппа создана",
    "assessment.group.update": "ЦО: подгруппа изменена",
    "assessment.group.delete": "ЦО: подгруппа удалена",
    "assessment.experts": "ЦО: эксперты подгруппы",
    "assessment.member": "ЦО: кандидат в подгруппу",
    "assessment.distribute": "ЦО: раскладка по группам",
    "assessment.notify": "ЦО: место сообщено группе",
    "assessment.session.create": "ЦО: сбор создан",
    "assessment.session.update": "ЦО: сбор изменён",
    "assessment.session.delete": "ЦО: сбор удалён",
    "assessment.session.invite": "ЦО: приглашение на сбор",
    "assessment.session.remind": "ЦО: напоминание неответившим",
    "assessment.session.notify_change": "ЦО: сообщили об изменении места",
    "assessment.attend": "ЦО: отметка «пришёл»",
    "assessment.session.message": "ЦО: сообщение участникам сбора",
    "assessment.move": "ЦО: кандидат перенесён вручную",
    "assessment.task_note": "ЦО: комментарий к заданию",
    "assessment.group_note": "ЦО: фон подгруппы",
    "assessment.task.create": "ЦО: задание добавлено",
    "assessment.task.update": "ЦО: задание изменено",
    "assessment.task.delete": "ЦО: задание удалено",
    "user.unblock": "Разблокировка",
    "form.question": "Вопрос анкеты",
    "form.question_delete": "Удаление вопроса",
    "form.criterion": "Критерий оценки",
    "form.criterion_delete": "Удаление критерия",
    "form.marker": "Маркер",
    "form.marker_delete": "Удаление маркера",
    "form.move": "Порядок в анкете",
    "broadcast.send": "Рассылка",
    "content.update": "Тексты сайта",
    "content.image_upload": "Фото для сайта",
}


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def audit_label(action: str) -> str:
    return AUDIT_LABELS.get(action, action)


# --- Роли -------------------------------------------------------------------


def list_roles(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(select(Roles).order_by(Roles.priority.desc(), Roles.name)).scalars().all()
    counts = dict(session.execute(select(UserRoles.roleId, func.count()).group_by(UserRoles.roleId)).all())
    return [
        {
            "id": r.id,
            "name": r.name,
            "slug": r.slug,
            "description": r.description,
            "color": r.color,
            "permissions": r.permissions or [],
            "isSystem": r.isSystem,
            "priority": r.priority,
            "people": int(counts.get(r.id, 0)),
            "users": int(counts.get(r.id, 0)),
        }
        for r in rows
    ]


def role_name(session: Session, role_id: str) -> str | None:
    role = session.get(Roles, role_id)
    return role.name if role is not None else None


def save_role(session: Session, actor: CurrentUser, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        return {"ok": False, "message": "Назовите роль."}
    permissions = sanitize_permissions([str(p) for p in (data.get("permissions") or [])])
    if not can_grant_role(actor, permissions):
        return {"ok": False, "message": "В роли есть права, которых нет у вас. Такую роль настраивает тех.админ."}
    role_id = data.get("id")
    role: Roles | None = None
    if role_id:
        role = session.get(Roles, role_id)
        if role is None:
            return {"ok": False, "message": "Роль не найдена — обновите страницу."}
        if not can_grant_role(actor, role.permissions or []):
            return {"ok": False, "message": "Эта роль сильнее ваших прав — её настраивает тех.админ."}
    duplicate = session.execute(
        select(Roles.id).where(Roles.name == name, *([Roles.id != role_id] if role_id else []))
    ).scalar_one_or_none()
    if duplicate:
        return {"ok": False, "message": "Роль с таким названием уже есть."}
    description = str(data.get("description") or "").strip() or None
    if role is not None:
        role.name = name
        role.description = description
        role.color = data.get("color")
        if data.get("priority") is not None:
            role.priority = int(data.get("priority") or 0)
        role.permissions = permissions
        role.updatedAt = utcnow()
    else:
        role = Roles(
            id=new_cuid(),
            name=name,
            slug=f"role-{new_cuid()[-8:]}",
            description=description,
            color=data.get("color"),
            permissions=permissions,
            isSystem=False,
            priority=int(data.get("priority") or 0),
            createdAt=utcnow(),
            updatedAt=utcnow(),
        )
        session.add(role)
    session.commit()
    return {"ok": True, "id": role.id, "message": "Роль сохранена."}


def delete_role(session: Session, actor: CurrentUser, role_id: str) -> dict[str, Any]:
    role = session.get(Roles, role_id)
    if role is None:
        return {"ok": False, "message": "Роль не найдена — обновите страницу."}
    if role.isSystem:
        return {"ok": False, "message": "Системную роль удалить нельзя — только переименовать."}
    assigned = session.execute(
        select(func.count()).select_from(UserRoles).where(UserRoles.roleId == role_id)
    ).scalar_one()
    if assigned:
        return {"ok": False, "message": "Роль выдана людям. Сначала снимите её у всех."}
    if not can_grant_role(actor, role.permissions or []):
        return {"ok": False, "message": "Эта роль сильнее ваших прав."}
    session.delete(role)
    session.commit()
    return {"ok": True, "message": "Роль удалена."}


# --- Люди -------------------------------------------------------------------


def _current_season_id(session: Session) -> str | None:
    return session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()


def search_people(session: Session, query: str = "", scope: str = "staff", limit: int = 100) -> list[dict[str, Any]]:
    statement = select(Users)
    if scope == "staff":
        statement = statement.where(
            or_(
                Users.isOwner.is_(True),
                exists().where(UserRoles.userId == Users.id),
            )
        )
    needle = query.strip().casefold().removeprefix("@")
    rows = session.execute(statement.order_by(Users.lastName, Users.firstName)).scalars().all()
    season_id = _current_season_id(session)
    result: list[dict[str, Any]] = []
    for user in rows:
        name = display_name(user)
        if needle and not any(
            needle in str(value or "").casefold()
            for value in (user.firstName, user.lastName, user.email, user.telegramUsername, name)
        ):
            continue
        role_rows = (
            session.execute(
                select(Roles)
                .join(UserRoles, UserRoles.roleId == Roles.id)
                .where(UserRoles.userId == user.id)
                .order_by(Roles.priority.desc(), Roles.name)
            )
            .scalars()
            .all()
        )
        app_status = "none"
        if season_id:
            app = session.execute(
                select(Applications.status)
                .where(Applications.seasonId == season_id, Applications.userId == user.id)
                .limit(1)
            ).scalar_one_or_none()
            if app is not None:
                app_status = "submitted" if _val(app) == "SUBMITTED" else "draft"
        result.append(
            {
                "id": user.id,
                "name": name,
                "faculty": user.faculty,
                "nickname": user.nickname,
                "email": user.email,
                "telegramUsername": user.telegramUsername,
                "avatar": f"/api/avatars/{user.avatarKey}" if user.avatarKey else None,
                "blocked": _val(user.status) == "BLOCKED",
                "isOwner": user.isOwner,
                "hasPassword": user.passwordHash is not None,
                "hasTelegram": user.telegramId is not None,
                "roles": [{"id": r.id, "name": r.name} for r in role_rows],
                "application": app_status,
            }
        )
        if len(result) >= limit:
            break
    return result


def grant_role(session: Session, actor: CurrentUser, user_id: str, role_id: str) -> dict[str, Any]:
    role = session.get(Roles, role_id)
    if role is None:
        return {"ok": False, "message": "Роль не найдена — обновите страницу."}
    if not can_grant_role(actor, role.permissions or []):
        return {"ok": False, "message": f"Роль «{role.name}» сильнее ваших прав — её выдаёт тех.админ."}
    user = session.get(Users, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден — обновите страницу."}
    exists_row = session.execute(
        select(UserRoles).where(UserRoles.userId == user_id, UserRoles.roleId == role_id)
    ).scalar_one_or_none()
    if exists_row is None:
        session.add(
            UserRoles(id=new_cuid(), userId=user_id, roleId=role_id, assignedById=actor.id, assignedAt=utcnow())
        )
        session.commit()
    return {"ok": True}


def revoke_role(session: Session, actor: CurrentUser, user_id: str, role_id: str) -> dict[str, Any]:
    role = session.get(Roles, role_id)
    if role is None:
        return {"ok": False, "message": "Роль не найдена — обновите страницу."}
    if not can_grant_role(actor, role.permissions or []):
        return {"ok": False, "message": f"Роль «{role.name}» сильнее ваших прав — снять её может тех.админ."}
    user = session.get(Users, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден — обновите страницу."}
    session.execute(delete(UserRoles).where(UserRoles.userId == user_id, UserRoles.roleId == role_id))
    session.commit()
    return {"ok": True}


def set_blocked(session: Session, actor: CurrentUser, user_id: str, blocked: bool) -> dict[str, Any]:
    if user_id == actor.id:
        return {"ok": False, "message": "Себя заблокировать нельзя."}
    user = session.get(Users, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    if user.isOwner:
        return {"ok": False, "message": "Владельца системы заблокировать нельзя."}
    user.status = Userstatus.BLOCKED if blocked else Userstatus.ACTIVE
    user.updatedAt = utcnow()
    if blocked:
        session.execute(delete(Sessions).where(Sessions.userId == user.id))
    session.commit()
    return {"ok": True}


def invite_person(session: Session, actor_id: str, user_id: str, app_url: str) -> dict[str, Any]:
    user = session.get(Users, user_id)
    if user is None or not user.email:
        return {
            "ok": False,
            "message": "У человека нет почты — пароль ему не нужен, он входит через Telegram.",
        }
    if _val(user.status) == "BLOCKED":
        return {"ok": False, "message": "Человек заблокирован."}
    token = create_invite(session, user.id, actor_id)
    session.commit()
    return {
        "ok": True,
        "link": f"{app_url.rstrip('/')}/invite/{token}",
        "token": token,
        "message": "Ссылка создана.",
    }


def invite_organizer(session: Session, actor: CurrentUser, data: dict[str, Any], app_url: str) -> dict[str, Any]:
    email = str(data.get("email") or "").strip().lower()
    if not EMAIL_RE.fullmatch(email):
        return {"ok": False, "message": "Проверьте адрес почты — в нём ошибка."}
    first_name = str(data.get("firstName") or "").strip()
    if not first_name:
        return {"ok": False, "message": "Укажите имя."}
    if len(first_name) > 60:
        return {"ok": False, "message": "Имя — не длиннее 60 знаков."}
    last_name = str(data.get("lastName") or "").strip() or None
    if last_name and len(last_name) > 60:
        return {"ok": False, "message": "Фамилия — не длиннее 60 знаков."}
    role_id = str(data.get("roleId") or "").strip()
    if not role_id:
        return {"ok": False, "message": "Выберите роль."}
    role = session.get(Roles, role_id)
    if role is None:
        return {"ok": False, "message": "Такой роли нет — обновите страницу."}
    if not can_grant_role(actor, role.permissions or []):
        return {
            "ok": False,
            "message": f"Роль «{role.name}» сильнее ваших прав — её выдаёт тех.админ.",
        }
    telegram_username: str | None = None
    raw_telegram = str(data.get("telegram") or "").strip()
    if raw_telegram:
        formatted = format_value("TELEGRAM", raw_telegram)
        if not formatted.ok:
            return {"ok": False, "message": formatted.message}
        telegram_username = formatted.value.removeprefix("@")
    user = session.execute(select(Users).where(Users.email == email)).scalar_one_or_none()
    if user is not None and _val(user.status) == "BLOCKED":
        return {"ok": False, "message": "Этот человек заблокирован. Сначала снимите блокировку."}
    if user is None:
        user = Users(
            id=new_cuid(),
            email=email,
            firstName=first_name,
            lastName=last_name,
            telegramUsername=telegram_username,
            status=Userstatus.ACTIVE,
            isOwner=False,
            mustChangePassword=False,
            createdAt=utcnow(),
            updatedAt=utcnow(),
        )
        session.add(user)
        session.flush()
    elif telegram_username and not user.telegramId and not user.telegramUsername:
        user.telegramUsername = telegram_username
    if user.telegramId and telegram_username:
        telegram_username = None
    has_role = session.execute(
        select(UserRoles.id).where(UserRoles.userId == user.id, UserRoles.roleId == role.id)
    ).scalar_one_or_none()
    if has_role is None:
        session.add(
            UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedById=actor.id, assignedAt=utcnow())
        )
    token = create_invite(session, user.id, actor.id)
    return {
        "ok": True,
        "message": "Приглашение готово.",
        "link": f"{app_url.rstrip('/')}/invite/{token}",
        "_userId": user.id,
        "_roleId": role.id,
        "_roleName": role.name,
        "_telegram": telegram_username,
    }


def set_telegram(session: Session, user_id: str, telegram: str) -> dict[str, Any]:
    user = session.get(Users, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден — обновите страницу."}
    if user.telegramId:
        return {"ok": False, "message": "Telegram уже привязан — человек входит через него сам."}
    roles_count = session.execute(
        select(func.count()).select_from(UserRoles).where(UserRoles.userId == user.id)
    ).scalar_one()
    if not roles_count:
        return {
            "ok": False,
            "message": "Ник для входа задают только организаторам — сначала выдайте роль.",
        }
    raw = telegram.strip()
    username: str | None = None
    if raw:
        formatted = format_value("TELEGRAM", raw)
        if not formatted.ok:
            return {"ok": False, "message": formatted.message}
        username = formatted.value.removeprefix("@")
        taken = session.execute(
            select(Users.id)
            .where(
                Users.id != user.id,
                func.lower(Users.telegramUsername) == username.lower(),
                exists().where(UserRoles.userId == Users.id),
            )
            .limit(1)
        ).scalar_one_or_none()
        if taken:
            return {"ok": False, "message": f"@{username} уже указан у другого организатора."}
    user.telegramUsername = username
    session.commit()
    return {
        "ok": True,
        "message": (f"Готово: войдёт через Telegram @{username} — сразу в свой аккаунт." if username else "Ник убран."),
        "_to": username,
    }


def reset_nick(session: Session, user_id: str) -> dict[str, Any]:
    user = session.get(Users, user_id)
    if user is None:
        return {"ok": False, "message": "Человек не найден — обновите страницу."}
    result = reset_nickname(session, user_id)
    if result.ok:
        session.commit()
        return {"ok": True, "message": "Ник сброшен."}
    session.rollback()
    return {"ok": False, "message": result.message}


# --- Удаление организатора --------------------------------------------------


def delete_check(session: Session, user_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    user = session.get(Users, user_id)
    if user is None:
        return None
    now = now or utcnow()
    touched = or_(
        exists().where(ReviewScores.reviewId == Reviews.id),
        exists().where(ReviewMarkers.reviewId == Reviews.id),
        and_(Reviews.comment.is_not(None), Reviews.comment != ""),
    )
    scored = session.execute(
        select(func.count()).select_from(Reviews).where(Reviews.reviewerId == user_id, touched)
    ).scalar_one()
    all_reviews = session.execute(
        select(func.count()).select_from(Reviews).where(Reviews.reviewerId == user_id)
    ).scalar_one()
    notes = session.execute(
        select(func.count()).select_from(InterviewNotes).where(InterviewNotes.authorId == user_id)
    ).scalar_one()
    interviews = session.execute(
        select(func.count())
        .select_from(SlotInterviewers)
        .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
        .where(
            SlotInterviewers.userId == user_id,
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt > now,
        )
    ).scalar_one()
    groups = session.execute(
        select(func.count()).select_from(t_assessment_experts).where(t_assessment_experts.c.userId == user_id)
    ).scalar_one()
    return {
        "name": display_name(user),
        "scored": int(scored),
        "assigned": int(all_reviews) - int(scored),
        "notes": int(notes),
        "interviews": int(interviews),
        "groups": int(groups),
    }


def delete_organizer(session: Session, actor: CurrentUser, user_id: str, successor_id: str | None) -> dict[str, Any]:
    if user_id == actor.id:
        return {"ok": False, "message": "Себя удалить нельзя."}
    target = session.get(Users, user_id)
    if target is None:
        return {"ok": False, "message": "Человек не найден — обновите страницу."}
    if target.isOwner:
        return {"ok": False, "message": "Владельца системы удалить нельзя."}
    role_rows = (
        session.execute(select(Roles).join(UserRoles, UserRoles.roleId == Roles.id).where(UserRoles.userId == user_id))
        .scalars()
        .all()
    )
    permissions: list[str] = []
    for role in role_rows:
        for permission in role.permissions or []:
            if permission not in permissions:
                permissions.append(permission)
    if not permissions:
        return {"ok": False, "message": "Удалять можно только организаторов. Кандидата можно заблокировать."}
    if not can_grant_role(actor, permissions):
        return {
            "ok": False,
            "message": "У этого организатора права сильнее ваших — удалить его может тех.админ.",
        }
    check = delete_check(session, user_id)
    assert check is not None
    has_work = check["scored"] + check["notes"] + check["interviews"] + check["groups"] > 0
    if not successor_id:
        if has_work:
            parts = [
                f"оценок с баллами: {check['scored']}" if check["scored"] else "",
                f"заметок собеседований: {check['notes']}" if check["notes"] else "",
                f"собеседований впереди: {check['interviews']}" if check["interviews"] else "",
                f"групп ЦО: {check['groups']}" if check["groups"] else "",
            ]
            parts = [part for part in parts if part]
            return {
                "ok": False,
                "message": (
                    f"У {check['name']} есть работа ({', '.join(parts)}). "
                    "Выберите, кому её передать, — баллы сохранятся."
                ),
            }
        session.execute(delete(Users).where(Users.id == user_id))
        return {"ok": True, "name": check["name"], "moved": 0}
    if successor_id == user_id:
        return {
            "ok": False,
            "message": "Передать работу самому себе нельзя — выберите другого организатора.",
        }
    successor = session.execute(
        select(Users.id).where(
            Users.id == successor_id,
            Users.status == Userstatus.ACTIVE,
            exists().where(
                UserRoles.userId == Users.id,
                Roles.id == UserRoles.roleId,
                Roles.permissions.contains(["applications.review"]),
            ),
        )
    ).scalar_one_or_none()
    if successor is None:
        return {
            "ok": False,
            "message": "Принять работу может только активный мастер отбора — выберите другого.",
        }
    mine = session.execute(
        select(Reviews.id, Reviews.applicationId, Reviews.stageKind).where(Reviews.reviewerId == user_id)
    ).all()
    theirs = set(
        session.execute(
            select(Reviews.applicationId, Reviews.stageKind).where(Reviews.reviewerId == successor_id)
        ).all()
    )
    clashes = [row for row in mine if (row.applicationId, row.stageKind) in theirs]
    if clashes:
        return {
            "ok": False,
            "message": (
                f"У выбранного мастера уже есть свои оценки тех же кандидатов ({len(clashes)}). "
                "Выберите другого или сначала передайте эти анкеты вручную."
            ),
        }
    session.execute(update(Reviews).where(Reviews.reviewerId == user_id).values(reviewerId=successor_id))
    notes = session.execute(
        select(InterviewNotes.id, InterviewNotes.applicationId, InterviewNotes.questionId).where(
            InterviewNotes.authorId == user_id
        )
    ).all()
    for note in notes:
        exists_note = session.execute(
            select(InterviewNotes.id).where(
                InterviewNotes.applicationId == note.applicationId,
                InterviewNotes.questionId == note.questionId,
                InterviewNotes.authorId == successor_id,
            )
        ).scalar_one_or_none()
        if exists_note is None:
            session.execute(update(InterviewNotes).where(InterviewNotes.id == note.id).values(authorId=successor_id))
    slots = session.execute(
        select(SlotInterviewers.id, SlotInterviewers.slotId).where(SlotInterviewers.userId == user_id)
    ).all()
    for slot in slots:
        exists_slot = session.execute(
            select(SlotInterviewers.id).where(
                SlotInterviewers.slotId == slot.slotId, SlotInterviewers.userId == successor_id
            )
        ).scalar_one_or_none()
        if exists_slot is None:
            session.execute(update(SlotInterviewers).where(SlotInterviewers.id == slot.id).values(userId=successor_id))
    groups = (
        session.execute(select(t_assessment_experts.c.groupId).where(t_assessment_experts.c.userId == user_id))
        .scalars()
        .all()
    )
    if groups:
        session.execute(
            pg_insert(t_assessment_experts)
            .values([{"groupId": group_id, "userId": successor_id} for group_id in groups])
            .on_conflict_do_nothing()
        )
    session.execute(delete(Users).where(Users.id == user_id))
    return {"ok": True, "name": check["name"], "moved": len(mine)}


# --- Журнал действий --------------------------------------------------------


def _audit_subjects(session: Session, rows: list[AuditLogs]) -> dict[str, str]:
    def ids(entity_type: str) -> list[str]:
        return list({row.entityId for row in rows if row.entityType == entity_type and row.entityId})

    user_ids = ids("user")
    app_ids = ids("application")
    review_ids = ids("review")
    role_ids = ids("role")
    result: dict[str, str] = {}
    if user_ids:
        for user in session.execute(select(Users).where(Users.id.in_(user_ids))).scalars().all():
            result[f"user:{user.id}"] = display_name(user)
    if app_ids:
        for app in session.execute(select(Applications).where(Applications.id.in_(app_ids))).scalars().all():
            result[f"application:{app.id}"] = (
                " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени"
            )
    if review_ids:
        rows_reviews = session.execute(
            select(Reviews.id, Applications)
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(Reviews.id.in_(review_ids))
        ).all()
        for review_id, app in rows_reviews:
            result[f"review:{review_id}"] = (
                " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени"
            )
    if role_ids:
        for role in session.execute(select(Roles).where(Roles.id.in_(role_ids))).scalars().all():
            result[f"role:{role.id}"] = role.name
    return result


def list_audit(
    session: Session,
    action: str = "",
    actor_id: str = "",
    limit: int = AUDIT_PAGE,
    offset: int = 0,
    group: str = "",
    before: datetime | None = None,
) -> dict[str, Any]:
    query = select(AuditLogs)
    if action:
        query = query.where(AuditLogs.action == action)
    if group:
        query = query.where(AuditLogs.action.like(f"{group}.%"))
    if actor_id:
        query = query.where(AuditLogs.actorId == actor_id)
    if before is not None:
        query = query.where(AuditLogs.createdAt < before)
    query = query.order_by(AuditLogs.createdAt.desc(), AuditLogs.id.desc())
    rows = list(session.execute(query.offset(offset).limit(limit + 1)).scalars().all())
    more = len(rows) > limit
    page = rows[:limit]
    actor_ids = {row.actorId for row in page if row.actorId}
    actors = (
        {user.id: user for user in session.execute(select(Users).where(Users.id.in_(actor_ids))).scalars().all()}
        if actor_ids
        else {}
    )
    subjects = _audit_subjects(session, page)
    return {
        "rows": [
            {
                "id": row.id,
                "action": row.action,
                "label": audit_label(row.action),
                "actor": display_name(actors[row.actorId]) if row.actorId in actors else None,
                "subject": subjects.get(f"{row.entityType}:{row.entityId}") if row.entityId else None,
                "entityType": row.entityType,
                "entityId": row.entityId,
                "meta": row.meta,
                "ip": row.ip,
                "createdAt": row.createdAt,
            }
            for row in page
        ],
        "more": more,
        "nextOffset": offset + limit if more else None,
        "limit": limit,
    }


# --- Команда, коллеги, навигация и кабинет ----------------------------------


def team_people(session: Session) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Users)
            .where(or_(Users.isOwner.is_(True), exists().where(UserRoles.userId == Users.id)))
            .order_by(Users.lastName, Users.firstName)
        )
        .scalars()
        .all()
    )
    result: list[dict[str, Any]] = []
    for user in rows:
        roles = (
            session.execute(
                select(Roles)
                .join(UserRoles, UserRoles.roleId == Roles.id)
                .where(UserRoles.userId == user.id)
                .order_by(Roles.priority.desc(), Roles.name)
            )
            .scalars()
            .all()
        )
        result.append(
            {
                "id": user.id,
                "name": display_name(user),
                "email": user.email,
                "blocked": _val(user.status) == "BLOCKED",
                "isOwner": user.isOwner,
                "hasPassword": user.passwordHash is not None,
                "hasTelegram": user.telegramId is not None,
                "roles": [role.name for role in roles],
            }
        )
    result.sort(key=lambda item: str(item["name"]).casefold())
    return result


def colleagues(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Users).where(
                Users.status == Userstatus.ACTIVE,
                or_(
                    Users.isOwner.is_(True),
                    exists().where(
                        UserRoles.userId == Users.id,
                        Roles.id == UserRoles.roleId,
                        Roles.permissions.contains(["applications.review"]),
                    ),
                ),
            )
        )
        .scalars()
        .all()
    )
    result: list[dict[str, Any]] = []
    for user in rows:
        load = session.execute(
            select(func.count())
            .select_from(Reviews)
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(
                Reviews.reviewerId == user.id,
                Reviews.stageKind == "APPLICATION",
                Applications.seasonId == season_id,
            )
        ).scalar_one()
        result.append({"id": user.id, "name": display_name(user), "load": int(load)})
    result.sort(key=lambda item: str(item["name"]).casefold())
    return result


def _todo_for(session: Session, season_id: str, actor: CurrentUser, stage_kind: str) -> int:
    if not can(actor, "applications.review"):
        return 0
    criteria_count = session.execute(
        select(func.count())
        .select_from(Criteria)
        .where(Criteria.seasonId == season_id, Criteria.stageKind == stage_kind)
    ).scalar_one()
    statement = (
        select(Reviews, Applications)
        .join(Applications, Applications.id == Reviews.applicationId)
        .where(
            Reviews.reviewerId == actor.id,
            Reviews.stageKind == stage_kind,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    )
    if stage_kind == "HOMEWORK":
        statement = statement.where(
            exists().where(
                Submissions.applicationId == Applications.id,
                Submissions.stageKind == "HOMEWORK",
                Submissions.replacedAt.is_(None),
            )
        )
    elif stage_kind == "ASSESSMENT":
        statement = statement.where(
            exists().where(
                AssessmentMembers.applicationId == Applications.id,
                AssessmentGroups.id == AssessmentMembers.groupId,
                exists().where(
                    t_assessment_experts.c.groupId == AssessmentGroups.id,
                    t_assessment_experts.c.userId == actor.id,
                ),
            )
        )
    rows = session.execute(statement).all()
    result = 0
    for review, _app in rows:
        score_count = session.execute(
            select(func.count()).select_from(ReviewScores).where(ReviewScores.reviewId == review.id)
        ).scalar_one()
        if int(score_count) < int(criteria_count):
            result += 1
    return result


def staff_nav(session: Session, actor: CurrentUser) -> dict[str, Any]:
    season = current_season(session)
    season_id = str(season["id"]) if season is not None else None
    states: dict[str, str] = {}
    stages_value = season.get("stages") if season is not None else None
    if isinstance(stages_value, list):
        for stage in stages_value:
            if isinstance(stage, dict):
                states[str(_val(stage.get("kind")))] = str(stage.get("state") or "upcoming")
    todo = _todo_for(session, season_id, actor, "APPLICATION") if season_id else 0
    homework_todo = _todo_for(session, season_id, actor, "HOMEWORK") if season_id else 0
    assessment_todo = _todo_for(session, season_id, actor, "ASSESSMENT") if season_id else 0
    messages_count = 0
    if season_id and can(actor, "messages.reply"):
        messages_count = int(list_threads(session, season_id)["unread"])
    return {
        "todo": todo,
        "homeworkTodo": homework_todo,
        "assessmentTodo": assessment_todo,
        "messages": messages_count,
        "stages": {
            "APPLICATION": states.get("APPLICATION", "upcoming"),
            "HOMEWORK": states.get("APPLICATION", "upcoming"),
            "ASSESSMENT": states.get("ASSESSMENT", "upcoming"),
            "INTERVIEW": states.get("INTERVIEW", "upcoming"),
        },
        "can": {
            "review": can(actor, "applications.review"),
            "viewAll": can(actor, "applications.view_all"),
            "assign": can(actor, "applications.assign"),
            "stages": can(actor, "stages.manage"),
            "messages": can(actor, "messages.reply"),
            "decide": can(actor, "applications.decide"),
            "interviews": can(actor, "interviews.manage"),
            "dashboards": can(actor, "dashboards.view"),
            "roles": can(actor, "roles.manage"),
            "forms": can(actor, "forms.manage"),
            "broadcast": can(actor, "notifications.broadcast"),
            "audit": can(actor, "audit.view"),
            "team": can(actor, "users.manage"),
            "content": can(actor, "content.manage"),
        },
    }


def nav_counts(session: Session, actor: CurrentUser) -> dict[str, Any]:
    review_count = 0
    message_count = 0
    if can(actor, "applications.review"):
        review_count = int(
            session.execute(
                select(func.count())
                .select_from(Reviews)
                .where(Reviews.reviewerId == actor.id, Reviews.releasedAt.is_(None))
            ).scalar_one()
        )
    if can(actor, "messages.reply"):
        season_id = _current_season_id(session)
        if season_id:
            message_count = int(list_threads(session, season_id)["unread"])
    return {"review": review_count, "messages": message_count}


def staff_me(session: Session, actor: CurrentUser) -> dict[str, Any] | None:
    user = session.get(Users, actor.id)
    if user is None:
        return None
    season = current_season(session)
    season_id = str(season["id"]) if season is not None else None
    role_rows = (
        session.execute(select(Roles).join(UserRoles, UserRoles.roleId == Roles.id).where(UserRoles.userId == user.id))
        .scalars()
        .all()
    )
    reviews_rows: list[tuple[str, list[dict[str, Any]]]] = []
    if season_id:
        review_rows = session.execute(
            select(Reviews, Applications)
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(Reviews.reviewerId == user.id, Applications.seasonId == season_id)
        ).all()
        for review, _app in review_rows:
            scores = [
                {"criterionId": score.criterionId, "score": score.score}
                for score in session.execute(select(ReviewScores).where(ReviewScores.reviewId == review.id))
                .scalars()
                .all()
            ]
            reviews_rows.append((str(_val(review.stageKind)), scores))
    criteria_rows = (
        session.execute(select(Criteria).where(Criteria.seasonId == season_id)).scalars().all() if season_id else []
    )
    work: list[dict[str, Any]] = []
    for stage in STAGES_ME:
        mine = [scores for kind, scores in reviews_rows if kind == stage]
        if not mine:
            continue
        stage_criteria = [{"id": c.id, "maxScore": c.maxScore} for c in criteria_rows if _val(c.stageKind) == stage]
        done = sum(1 for scores in mine if review_summary(stage_criteria, scores)["status"] == "done")
        work.append({"stage": stage, "assigned": len(mine), "done": done})
    interviews = session.execute(
        select(func.count())
        .select_from(SlotInterviewers)
        .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
        .where(SlotInterviewers.userId == user.id, InterviewSlots.startsAt > utcnow())
    ).scalar_one()
    return {
        "firstName": user.firstName or "",
        "lastName": user.lastName or "",
        "email": user.email,
        "login": user.login,
        "telegram": {"linked": user.telegramId is not None, "username": user.telegramUsername},
        "passwordSetAt": user.passwordSetAt,
        "isOwner": user.isOwner,
        "since": user.createdAt,
        "roles": [{"name": role.name, "color": role.color} for role in role_rows],
        "work": work,
        "interviews": int(interviews),
    }


def update_me(session: Session, actor: CurrentUser, first_name: str, last_name: str) -> dict[str, Any]:
    user = session.get(Users, actor.id)
    if user is None:
        return {"ok": False, "message": "Человек не найден."}
    first = re.sub(r"\s+", " ", first_name.strip())
    last = re.sub(r"\s+", " ", last_name.strip())
    if not first or not last:
        return {"ok": False, "message": "Укажите имя и фамилию."}
    if not NAME_RE.fullmatch(first) or not NAME_RE.fullmatch(last):
        return {"ok": False, "message": "Имя и фамилия — только буквы, пробел и дефис."}
    user.firstName = first
    user.lastName = last
    user.updatedAt = utcnow()
    session.commit()
    return {"ok": True, "message": "Сохранено."}


def roles_catalog() -> list[dict[str, Any]]:
    return [
        {
            "key": group.key,
            "label": group.label,
            "permissions": [{"key": p.key, "label": p.label, "description": p.description} for p in group.permissions],
        }
        for group in PERMISSION_GROUPS
    ]


__all__ = [
    "AUDIT_LABELS",
    "AUDIT_PAGE",
    "PERMISSION_KEYS",
    "audit_label",
    "colleagues",
    "delete_check",
    "delete_organizer",
    "delete_role",
    "grant_role",
    "invite_organizer",
    "invite_person",
    "list_audit",
    "list_roles",
    "nav_counts",
    "reset_nick",
    "revoke_role",
    "role_name",
    "roles_catalog",
    "save_role",
    "search_people",
    "set_blocked",
    "set_telegram",
    "staff_me",
    "staff_nav",
    "team_people",
    "update_me",
]
