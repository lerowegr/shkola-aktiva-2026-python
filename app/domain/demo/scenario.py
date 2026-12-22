# ruff: noqa: E501
"""Демо-сценарий: выдуманные организаторы и кандидаты на разных этапах."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.candidate import application_questions, application_sections
from app.domain.applications.submission import homework_text
from app.domain.assessment.groups import place_member as group_place_member
from app.domain.assessment.groups import save_group, set_experts
from app.domain.assessment.sessions import invite_session, save_session
from app.domain.decisions.decisions import publish_decisions, set_decision
from app.domain.interviews import create_slots
from app.domain.participation import QUESTIONS, invite_to_participation
from app.models import (
    Answers,
    Applications,
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentSessions,
    AssessmentTaskNotes,
    AssessmentTasks,
    Criteria,
    FinalDecisionComments,
    InterviewBookings,
    InterviewSlots,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Roles,
    Seasons,
    StageDecisions,
    Stages,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
)

DEMO_DOMAIN = "demo.local"
DAY = timedelta(days=1)
FACULTIES = ["СНиМК", "МЭО", "ФЭБ", "ЮФ", "ВШУ", "ИТиАБД", "НАБ", "ФФ"]
LONG = [
    "В школе я два года был в совете старшеклассников: мы готовили праздники и сбор макулатуры. Самым значимым было, что каждый отвечал за свою часть, а итог получался общий. Моя роль обычно — договариваться с людьми и держать сроки, и мне это нравится больше, чем делать всё одному.",
    "Для меня важнее интересы команды, если от результата зависят другие. Но я всегда сначала проговариваю, что мне неудобно, — так проще найти вариант, который устроит всех, и не копить обиды. Пример: однажды я перенёс свои планы, чтобы мы успели сдать общий проект вовремя.",
    "Сложнее всего было, когда половина группы пропала перед дедлайном. Я расписал задачи по людям, написал каждому лично и взял на себя самую большую часть. Работу сделали бы эффективнее общий чат с понятными сроками и короткие созвоны раз в неделю, чтобы не терять друг друга.",
    "Сильные стороны: я быстро нахожу общий язык, умею доводить дела до конца и не боюсь выступать. Слабые: беру на себя слишком много, иногда тороплюсь и не перепроверяю детали. Сильные стороны помогают в учёбе и в команде, а со слабыми учусь работать — веду список задач и прошу коллег проверять.",
    "От Школы Актива я жду новых знакомств и навыков, которых нет в учебном плане: как запускать проекты, как вести команду, как говорить так, чтобы тебя слушали. Хочу после неё прийти в студсовет и сделать что-то полезное для первокурсников, которым сейчас трудно освоиться в вузе.",
]

DEMO_STAFF: list[dict[str, str]] = [
    {
        "key": "admin",
        "firstName": "Демо",
        "lastName": "Админ",
        "about": "Тех.админ: все права, админка, люди, роли",
        "role": "admin",
    },
    {
        "key": "lead",
        "firstName": "Полина",
        "lastName": "Орлова",
        "about": "Главный организатор: этапы, решения, ЦО, ведёт собеседования",
        "role": "lead",
    },
    {
        "key": "katya",
        "firstName": "Катя",
        "lastName": "Белова",
        "about": "Мастер отбора, эксперт ЦО, собеседует вместе с Полиной",
        "role": "master",
    },
    {
        "key": "ilya",
        "firstName": "Илья",
        "lastName": "Воронов",
        "about": "Мастер отбора и эксперт ЦО",
        "role": "master",
    },
]

DEMO_CANDIDATES: list[dict[str, str]] = [
    {
        "key": "masha",
        "firstName": "Маша",
        "lastName": "Новикова",
        "about": "Только зарегистрировалась — экран знакомства",
    },
    {"key": "anya", "firstName": "Аня", "lastName": "Смирнова", "about": "Заполняет анкету — черновик"},
    {"key": "boris", "firstName": "Борис", "lastName": "Козлов", "about": "Приглашён на ЦО, выбрал резервный день"},
    {
        "key": "vika",
        "firstName": "Вика",
        "lastName": "Морозова",
        "about": "Приглашена на центр оценки — ещё не ответила",
    },
    {
        "key": "gleb",
        "firstName": "Глеб",
        "lastName": "Волков",
        "about": "На ЦО не сможет ни в один из дней — отсева между этапами нет",
    },
    {
        "key": "dasha",
        "firstName": "Даша",
        "lastName": "Лебедева",
        "about": "Придёт на центр оценки — видит место и время сбора",
    },
    {"key": "egor", "firstName": "Егор", "lastName": "Соколов", "about": "Прошёл ЦО, эксперты его оценили"},
    {"key": "zhenya", "firstName": "Женя", "lastName": "Попова", "about": "Записана на собеседование"},
    {"key": "igor", "firstName": "Игорь", "lastName": "Кузнецов", "about": "Собеседование прошло, итог не объявлен"},
    {
        "key": "kira",
        "firstName": "Кира",
        "lastName": "Павлова",
        "about": "Прошла в ША и получила приглашение с заявлением для несовершеннолетних",
    },
    {"key": "lyova", "firstName": "Лёва", "lastName": "Семёнов", "about": "Итоги: не прошёл"},
]

PARTICIPATION_INVITATION = {
    "title": "Ты прошёл отбор в Школу Актива!",
    "body": (
        "Поздравляем! Заполни анкету участника и сообщи, сможешь ли ты быть с нами все три дня, 27–29 ноября.\n\n"
        "Пожалуйста, отправь заполненную анкету до 07:59 МСК 19 ноября 2026 года. "
        "Если мы не получим ответ к этому сроку, твоё участие в Школе Актива может быть отменено."
    ),
}


def demo_email(key: str) -> str:
    return f"{key}@{DEMO_DOMAIN}"


def _answer_for(question: dict[str, Any], index: int) -> Any:
    q_type = str(question["type"])
    options = question.get("options") or []
    if q_type == "SINGLE_CHOICE":
        return options[index % len(options)] if options else ""
    if q_type == "MULTI_CHOICE":
        return options[:1]
    if q_type == "URL":
        return f"https://disk.yandex.ru/d/demo-{index + 1}-sha2026"
    fmt = question.get("format")
    if fmt == "GROUP":
        return f"ТЦБМ2{4 if index % 2 else 5}-{(index % 3) + 1}"
    if fmt == "VK":
        return f"https://vk.ru/demo_{index + 1}"
    if fmt == "TELEGRAM":
        return f"@demo_candidate_{index + 1}"
    if fmt == "PHONE":
        return f"+7 (900) 000-00-{10 + index:02d}"
    if fmt == "DIGITS":
        return str(190000 + index)
    if q_type == "LONG_TEXT":
        return LONG[index % len(LONG)]
    return "Из Telegram-канала Школы Актива"


def demo_accounts(session: Session) -> list[dict[str, Any]]:
    people = session.execute(select(Users).where(Users.email.like(f"%@{DEMO_DOMAIN}"))).scalars().all()
    by_email = {user.email: user for user in people}
    all_people: list[dict[str, Any]] = [
        *[{**person, "staff": True} for person in DEMO_STAFF],
        *[{**person, "staff": False} for person in DEMO_CANDIDATES],
    ]
    result = []
    for person in all_people:
        account_user = by_email.get(demo_email(str(person["key"])))
        if account_user is None:
            continue
        name = " ".join(part for part in (account_user.lastName, account_user.firstName) if part) or "Без имени"
        result.append(
            {
                "id": account_user.id,
                "name": name,
                "about": person["about"],
                "staff": person["staff"],
            }
        )
    return result


def _iso_z(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


def reset_demo(session: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        raise RuntimeError("Сезон ещё не заведён")
    season_id = season.id

    session.execute(delete(AssessmentSessions).where(AssessmentSessions.seasonId == season_id))
    session.execute(delete(AssessmentGroups).where(AssessmentGroups.seasonId == season_id))
    session.execute(delete(InterviewSlots).where(InterviewSlots.seasonId == season_id))
    demo_app_ids = (
        select(Applications.id).join(Users, Users.id == Applications.userId).where(Users.email.like(f"%@{DEMO_DOMAIN}"))
    )
    session.execute(delete(FinalDecisionComments).where(FinalDecisionComments.applicationId.in_(demo_app_ids)))
    session.execute(delete(StageDecisions).where(StageDecisions.applicationId.in_(demo_app_ids)))
    session.execute(delete(Users).where(Users.email.like(f"%@{DEMO_DOMAIN}")))
    session.commit()

    stages = session.execute(select(Stages).where(Stages.seasonId == season_id)).scalars().all()
    dates = {
        "APPLICATION": (-10, 4),
        "HOMEWORK": (-10, 4),
        "ASSESSMENT": (-2, 6),
        "INTERVIEW": (-1, 10),
        "RESULTS": (12, 14),
    }
    for stage in stages:
        kind = str(stage.kind.value if hasattr(stage.kind, "value") else stage.kind)
        start_day, end_day = dates.get(kind, (0, 0))
        stage.mode = "AUTO" if kind == "RESULTS" else "OPEN"  # type: ignore[assignment]
        stage.opensAt = now + timedelta(days=start_day)
        stage.closesAt = now + timedelta(days=end_day)
        if kind == "ASSESSMENT":
            stage.description = (
                "Очный групповой этап: задания в команде вместе с другими кандидатами, около трёх часов. "
                "Возьмите студенческий."
            )
        stage.updatedAt = now
    session.commit()

    roles = session.execute(select(Roles)).scalars().all()
    role_by_slug = {role.slug: role.id for role in roles}
    staff: dict[str, str] = {}
    for person in DEMO_STAFF:
        user = Users(
            id=new_cuid(),
            email=demo_email(person["key"]),
            firstName=person["firstName"],
            lastName=person["lastName"],
            status=Userstatus.ACTIVE,
            isOwner=False,
            mustChangePassword=False,
            createdAt=now,
            updatedAt=now,
        )
        session.add(user)
        session.flush()
        session.add(
            UserRoles(
                id=new_cuid(),
                userId=user.id,
                roleId=role_by_slug[person["role"]],
                assignedAt=now,
            )
        )
        staff[person["key"]] = user.id
    session.commit()

    questions = application_questions(session, season_id)
    sections = application_sections(session, season_id, questions)
    homework_sections = {section["title"] for section in sections if section.get("homework")}
    criteria = session.execute(select(Criteria).where(Criteria.seasonId == season_id)).scalars().all()
    markers = session.execute(select(Markers).where(Markers.seasonId == season_id)).scalars().all()

    candidate: dict[str, dict[str, Any]] = {}
    for index, person in enumerate(DEMO_CANDIDATES):
        onboarded = person["key"] != "masha"
        user = Users(
            id=new_cuid(),
            email=demo_email(person["key"]),
            firstName=person["firstName"],
            lastName=person["lastName"],
            status=Userstatus.ACTIVE,
            isOwner=False,
            mustChangePassword=False,
            createdAt=now,
            updatedAt=now,
            course=str((index % 2) + 1) if onboarded else None,
            faculty=FACULTIES[index % len(FACULTIES)] if onboarded else None,
            studentId=str(190000 + index) if onboarded else None,
            phone=f"+7 (900) 000-00-{10 + index:02d}" if onboarded else None,
            onboardedAt=now - (12 - index) * DAY if onboarded else None,
        )
        session.add(user)
        session.flush()
        candidate[person["key"]] = {"userId": user.id, "applicationId": None}
        if not onboarded:
            continue
        submitted = person["key"] != "anya"
        answered = questions if submitted else questions[: (len(questions) + 1) // 2]
        answers_map = {question["id"]: _answer_for(question, index + i) for i, question in enumerate(answered)}
        application = Applications(
            id=new_cuid(),
            seasonId=season_id,
            userId=user.id,
            status="SUBMITTED" if submitted else "DRAFT",
            submittedAt=now - (9 - (index % 6)) * DAY if submitted else None,
            lastName=person["lastName"],
            firstName=person["firstName"],
            studentId=str(190000 + index),
            updatedAt=now,
            createdAt=now,
        )
        session.add(application)
        session.flush()
        for question_id, value in answers_map.items():
            session.add(
                Answers(
                    id=new_cuid(),
                    applicationId=application.id,
                    questionId=question_id,
                    value=value,
                    updatedAt=now,
                )
            )
        candidate[person["key"]]["applicationId"] = application.id
        if submitted:
            text = homework_text(questions, homework_sections, answers_map)
            if text:
                session.add(
                    Submissions(
                        id=new_cuid(),
                        applicationId=application.id,
                        stageKind="HOMEWORK",
                        text=text,
                        via="SITE",
                        submittedAt=now,
                    )
                )
    session.commit()

    def app_id(key: str) -> str:
        return str(candidate[key]["applicationId"])

    def master(index: int) -> str:
        return staff["ilya"] if index % 2 else staff["katya"]

    def review(
        application_id: str,
        stage_kind: str,
        reviewer_id: str,
        level: str,
    ) -> None:
        existing = session.execute(
            select(Reviews).where(
                Reviews.applicationId == application_id,
                Reviews.stageKind == stage_kind,
                Reviews.reviewerId == reviewer_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            created = Reviews(
                id=new_cuid(),
                applicationId=application_id,
                stageKind=stage_kind,
                reviewerId=reviewer_id,
                assignedById=staff["lead"],
                assignedAt=now,
                updatedAt=now,
            )
            session.add(created)
            session.flush()
        else:
            created = existing
        if level == "none":
            return
        stage_criteria = [
            criterion
            for criterion in criteria
            if str(criterion.stageKind.value if hasattr(criterion.stageKind, "value") else criterion.stageKind)
            == stage_kind
        ]
        for criterion in stage_criteria:
            score = criterion.maxScore if level == "high" else 0
            already = session.execute(
                select(ReviewScores.id).where(
                    ReviewScores.reviewId == created.id,
                    ReviewScores.criterionId == criterion.id,
                )
            ).scalar_one_or_none()
            if already is None:
                session.add(
                    ReviewScores(
                        id=new_cuid(),
                        reviewId=created.id,
                        criterionId=criterion.id,
                        score=score,
                    )
                )
        marker = next(
            (
                item
                for item in markers
                if str(item.stageKind.value if hasattr(item.stageKind, "value") else item.stageKind) == stage_kind
            ),
            None,
        )
        if marker is not None:
            session.add(
                ReviewMarkers(
                    id=new_cuid(),
                    reviewId=created.id,
                    markerId=marker.id,
                    note="Ярко проявился — запомнился" if level == "high" else "Почти не проявился",
                )
            )
        created.comment = (
            "Сильные ответы, видна мотивация и опыт." if level == "high" else "Ответы короткие, мало конкретики."
        )
        created.updatedById = reviewer_id
        created.updatedAt = now

    session.commit()

    sent = [person for person in DEMO_CANDIDATES if person["key"] not in ("masha", "anya")]
    for index, person in enumerate(sent):
        level = "none" if person["key"] == "boris" else ("low" if person["key"] == "gleb" else "high")
        review(app_id(person["key"]), "APPLICATION", master(index), level)
        review(app_id(person["key"]), "HOMEWORK", master(index), level)
    session.commit()

    def at(offset_days: int, hour: int) -> datetime:
        date = now + offset_days * DAY
        return date.replace(hour=hour - 3, minute=0, second=0, microsecond=0)

    past_keys = ["egor", "zhenya", "igor", "kira", "lyova"]
    past_faculties = []
    for key in past_keys:
        past_user = session.get(Users, candidate[key]["userId"])
        if past_user is not None and past_user.faculty and past_user.faculty not in past_faculties:
            past_faculties.append(past_user.faculty)
    past_result = save_session(
        session,
        season_id,
        {
            "title": "Первый сбор",
            "building": "Главный",
            "room": "Актовый зал",
            "startsAt": at(-2, 15),
            "note": "",
            "faculties": past_faculties,
            "reserve": False,
        },
    )
    next_result = save_session(
        session,
        season_id,
        {
            "title": "Второй сбор: все факультеты",
            "building": "2",
            "room": "Лекционная 305",
            "startsAt": at(2, 18),
            "note": "Возьмите студенческий и визуальные материалы к инициативе.",
            "faculties": list(FACULTIES),
            "reserve": False,
        },
    )
    save_session(
        session,
        season_id,
        {
            "title": "Резервный день",
            "building": "2",
            "room": "410",
            "startsAt": at(5, 12),
            "note": "",
            "faculties": [],
            "reserve": True,
        },
    )

    def answer(key: str, value: str) -> None:
        invite_row = session.execute(
            select(AssessmentInvites).where(AssessmentInvites.applicationId == app_id(key))
        ).scalar_one_or_none()
        if invite_row is not None:
            invite_row.answer = value  # type: ignore[assignment]
            invite_row.answeredAt = now
            session.commit()

    past_id = str((past_result.data or {}).get("id") or "")
    if past_result.ok and past_id:
        invite_session(session, season_id, past_id, [app_id(key) for key in past_keys])
        for key in past_keys:
            answer(key, "GOING")
        group_id = save_group(
            session,
            season_id,
            {"sessionId": past_id, "title": "Подгруппа 1", "faculty": None},
        )
        set_experts(session, group_id, [staff["katya"]])
        for key in past_keys:
            group_place_member(session, group_id, app_id(key))
        for key in past_keys:
            review(app_id(key), "ASSESSMENT", staff["katya"], "low" if key == "lyova" else "high")
        session.commit()
        tasks = (
            session.execute(
                select(AssessmentTasks)
                .where(AssessmentTasks.seasonId == season_id, AssessmentTasks.active.is_(True))
                .order_by(AssessmentTasks.order)
                .limit(2)
            )
            .scalars()
            .all()
        )
        notes = [
            "Предложил идею первым, команда подхватила.",
            "Взял на себя роль ведущего, следил за временем.",
        ]
        for index, task in enumerate(tasks):
            session.add(
                AssessmentTaskNotes(
                    id=new_cuid(),
                    taskId=task.id,
                    applicationId=app_id("egor"),
                    authorId=staff["katya"],
                    text=notes[index],
                    updatedAt=now,
                )
            )
        egor_review = session.execute(
            select(Reviews).where(
                Reviews.applicationId == app_id("egor"),
                Reviews.stageKind == "ASSESSMENT",
                Reviews.reviewerId == staff["katya"],
            )
        ).scalar_one_or_none()
        if egor_review is not None:
            score = session.execute(
                select(ReviewScores).where(ReviewScores.reviewId == egor_review.id).limit(1)
            ).scalar_one_or_none()
            if score is not None:
                score.comment = "Собрал команду вокруг своей идеи и довёл до показа."
        session.add(
            AssessmentGroupNotes(
                id=new_cuid(),
                groupId=group_id,
                authorId=staff["katya"],
                text="Группа быстро разогрелась, на «Креативщиках» все включились. Лёва держался в стороне.",
                updatedAt=now,
            )
        )
        session.commit()

    next_id = str((next_result.data or {}).get("id") or "")
    if next_result.ok and next_id:
        invite_session(session, season_id, next_id)
        answer("dasha", "GOING")
        answer("boris", "RESERVE")
        answer("gleb", "CANT")
        first_group = save_group(
            session,
            season_id,
            {"sessionId": next_id, "title": "Подгруппа А", "faculty": "ИТиАБД"},
        )
        second_group = save_group(
            session,
            season_id,
            {"sessionId": next_id, "title": "Подгруппа Б", "faculty": "ЮФ"},
        )
        set_experts(session, first_group, [staff["katya"], staff["ilya"]])
        set_experts(session, second_group, [staff["ilya"]])
        group_place_member(session, first_group, app_id("dasha"))
        session.commit()

    def slot(offset_days: int, hour: int) -> dict[str, datetime]:
        starts_at = at(offset_days, hour)
        return {"startsAt": starts_at, "endsAt": starts_at + timedelta(minutes=20)}

    slots_result = create_slots(
        session,
        season_id,
        staff["lead"],
        starts=[slot(-1, 16), slot(-1, 17), slot(-1, 18), slot(2, 16), slot(2, 17)],
        location="Корпус 2",
        interviewer_ids=[staff["katya"]],
        capacity=1,
    )
    slot_ids = list(slots_result.get("ids") or [])
    bookings = [
        ("igor", slot_ids[0] if len(slot_ids) > 0 else None),
        ("kira", slot_ids[1] if len(slot_ids) > 1 else None),
        ("lyova", slot_ids[2] if len(slot_ids) > 2 else None),
        ("zhenya", slot_ids[3] if len(slot_ids) > 3 else None),
    ]
    for key, slot_id in bookings:
        if slot_id is None:
            continue
        session.add(
            InterviewBookings(
                id=new_cuid(),
                slotId=slot_id,
                applicationId=app_id(key),
                createdAt=now - 3 * DAY,
            )
        )
        done = key != "zhenya"
        review(
            app_id(key),
            "INTERVIEW",
            staff["katya"],
            ("low" if key == "lyova" else "high") if done else "none",
        )
    session.commit()

    set_decision(session, app_id("kira"), "INTERVIEW", "PASSED", staff["lead"])
    set_decision(session, app_id("lyova"), "INTERVIEW", "REJECTED", staff["lead"])
    publish_decisions(session, season_id, "INTERVIEW")
    invite_to_participation(
        session,
        season_id,
        PARTICIPATION_INVITATION["title"],
        PARTICIPATION_INVITATION["body"],
        QUESTIONS,
    )
    write_audit(
        session,
        actor_id=staff["admin"],
        action="demo.reset",
        meta={"at": _iso_z(now)},
    )
    session.commit()
    return {"staff": len(DEMO_STAFF), "candidates": len(DEMO_CANDIDATES)}
