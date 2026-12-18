"""Редактор анкеты, критериев и маркеров.

Править можно всё, что не ломает уже собранное:
- вопрос с ответами не удалить и не сменить ему тип;
- выбранный вариант ответа не убрать;
- критерий с баллами не удалить, шкалу не сузить ниже поставленного;
- маркер с заметками не удалить;
- раздел с вопросами не удалить.

Разделы — шаги анкеты. Сквозной order вопросов всегда идёт по разделам.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Answers, Criteria, FormQuestions, FormSections, Markers, ReviewMarkers, ReviewScores

EVALUATED = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")
CHOICE = ("SINGLE_CHOICE", "MULTI_CHOICE")


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str | None = None


@dataclass
class SectionInput:
    title: str
    description: str | None
    homework: bool = False
    id: str | None = None


@dataclass
class QuestionInput:
    section: str
    type: str
    label: str
    help: str | None
    required: bool
    options: list[str]
    maxLength: int | None  # noqa: N815 - имена контракта
    minLength: int | None = None  # noqa: N815
    format: str | None = None
    id: str | None = None


@dataclass
class CriterionInput:
    stage: str
    title: str
    badge: str | None
    maxScore: int  # noqa: N815
    levels: list[dict[str, Any]]
    description: str | None = None
    indicators: str | None = None
    examples: str | None = None
    id: str | None = None


@dataclass
class MarkerInput:
    stage: str
    title: str
    example: str | None
    id: str | None = None


def load_editor(session: Session, season_id: str) -> dict[str, object]:
    sections = (
        session.execute(
            select(FormSections)
            .where(FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION")
            .order_by(FormSections.order)
        )
        .scalars()
        .all()
    )
    questions = (
        session.execute(
            select(FormQuestions)
            .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
            .order_by(FormQuestions.order)
        )
        .scalars()
        .all()
    )
    criteria = (
        session.execute(
            select(Criteria).where(Criteria.seasonId == season_id).order_by(Criteria.stageKind, Criteria.order)
        )
        .scalars()
        .all()
    )
    markers = (
        session.execute(select(Markers).where(Markers.seasonId == season_id).order_by(Markers.stageKind, Markers.order))
        .scalars()
        .all()
    )

    answers = dict(session.execute(select(Answers.questionId, func.count()).group_by(Answers.questionId)).all())
    scores = dict(
        session.execute(select(ReviewScores.criterionId, func.count()).group_by(ReviewScores.criterionId)).all()
    )
    notes = dict(session.execute(select(ReviewMarkers.markerId, func.count()).group_by(ReviewMarkers.markerId)).all())

    return {
        "sections": [
            {"id": s.id, "title": s.title, "description": s.description, "homework": s.homework} for s in sections
        ],
        "questions": [
            {
                "id": q.id,
                "section": q.section,
                "type": q.type,
                "label": q.label,
                "help": q.help,
                "required": q.required,
                "options": q.options or [],
                "maxLength": q.maxLength,
                "minLength": q.minLength,
                "format": q.format,
                "answers": answers.get(q.id, 0),
            }
            for q in questions
        ],
        "criteria": [
            {
                "id": c.id,
                "stageKind": c.stageKind,
                "title": c.title,
                "badge": c.badge,
                "description": c.description,
                "indicators": c.indicators,
                "examples": c.examples,
                "maxScore": c.maxScore,
                "levels": c.levels,
                "scores": scores.get(c.id, 0),
            }
            for c in criteria
        ],
        "markers": [
            {"id": m.id, "stageKind": m.stageKind, "title": m.title, "example": m.example, "notes": notes.get(m.id, 0)}
            for m in markers
        ],
    }


def _max_order(session: Session, model: Any, *conditions: Any) -> int:
    value = session.execute(select(func.max(model.order)).where(*conditions)).scalar()
    return int(value or 0)


def ensure_section(session: Session, season_id: str, title: str) -> FormSections:
    existing = session.execute(
        select(FormSections).where(
            FormSections.seasonId == season_id,
            FormSections.stageKind == "APPLICATION",
            FormSections.title == title,
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    section = FormSections(
        seasonId=season_id,
        stageKind="APPLICATION",
        title=title,
        order=_max_order(
            session, FormSections, FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION"
        )
        + 1,
    )
    session.add(section)
    session.flush()
    return section


def renumber_questions(session: Session, season_id: str) -> None:
    sections = session.execute(
        select(FormSections.title, FormSections.order).where(
            FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION"
        )
    ).all()
    questions = session.execute(
        select(FormQuestions.id, FormQuestions.section, FormQuestions.order).where(
            FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION"
        )
    ).all()
    rank = {row.title: row.order for row in sections}
    ordered = sorted(questions, key=lambda q: (rank.get(q.section, float("inf")), q.order))
    for index, question in enumerate(ordered, start=1):
        session.execute(update(FormQuestions).where(FormQuestions.id == question.id).values(order=index))


def save_section(session: Session, season_id: str, data: SectionInput) -> Result:
    title = data.title.strip()
    if not title:
        return Result(False, "Назовите раздел.")
    description = data.description.strip() if data.description and data.description.strip() else None

    twin = session.execute(
        select(FormSections.id).where(
            FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION", FormSections.title == title
        )
    ).scalar_one_or_none()
    if twin and twin != data.id:
        return Result(False, f"Раздел «{title}» уже есть — выберите другое название.")

    if data.id:
        current = session.execute(
            select(FormSections).where(FormSections.id == data.id, FormSections.seasonId == season_id)
        ).scalar_one_or_none()
        if current is None:
            return Result(False, "Раздел не найден — обновите страницу.")
        # Вопросы ссылаются на раздел по названию — переименовываем вместе.
        session.execute(
            update(FormQuestions)
            .where(
                FormQuestions.seasonId == season_id,
                FormQuestions.stageKind == "APPLICATION",
                FormQuestions.section == current.title,
            )
            .values(section=title)
        )
        current.title = title
        current.description = description
        current.homework = data.homework
        session.flush()
        return Result(True)

    session.add(
        FormSections(
            seasonId=season_id,
            stageKind="APPLICATION",
            title=title,
            description=description,
            homework=data.homework,
            order=_max_order(
                session, FormSections, FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION"
            )
            + 1,
        )
    )
    session.flush()
    return Result(True)


def delete_section(session: Session, season_id: str, section_id: str) -> Result:
    section = session.execute(
        select(FormSections).where(FormSections.id == section_id, FormSections.seasonId == season_id)
    ).scalar_one_or_none()
    if section is None:
        return Result(False, "Раздел не найден.")
    count = session.execute(
        select(func.count())
        .select_from(FormQuestions)
        .where(
            FormQuestions.seasonId == season_id,
            FormQuestions.stageKind == "APPLICATION",
            FormQuestions.section == section.title,
        )
    ).scalar_one()
    if count > 0:
        return Result(
            False, f"В разделе вопросов: {count}. Перенесите их в другой раздел или удалите — потом удалите раздел."
        )
    session.delete(section)
    session.flush()
    return Result(True)


def _used_options(session: Session, question_id: str) -> set[str]:
    values = session.execute(select(Answers.value).where(Answers.questionId == question_id)).scalars().all()
    used: set[str] = set()
    for value in values:
        items = value if isinstance(value, list) else [value]
        used.update(str(item) for item in items)
    return used


def save_question(session: Session, season_id: str, data: QuestionInput) -> Result:
    label = data.label.strip()
    if not label:
        return Result(False, "Напишите сам вопрос.")
    if data.format and data.type != "SHORT_TEXT":
        return Result(False, "Формат бывает только у вопроса «строка».")
    min_length = None if data.type in CHOICE else data.minLength
    if min_length is not None and min_length < 1:
        return Result(False, "Минимум — целое число знаков больше нуля, или пусто.")
    if min_length is not None and data.maxLength is not None and min_length > data.maxLength:
        return Result(False, f"Минимум {min_length} больше максимума {data.maxLength} — так ответить не получится.")

    options: list[str] = []
    for option in data.options:
        cleaned = option.strip()
        if cleaned and cleaned not in options:
            options.append(cleaned)
    if data.type in CHOICE and len(options) < 2:
        return Result(False, "Для выбора нужно хотя бы два варианта.")

    section = data.section.strip() or "Вопросы"
    values = {
        "section": section,
        "type": data.type,
        "label": label,
        "help": data.help.strip() if data.help and data.help.strip() else None,
        "required": data.required,
        "options": options if data.type in CHOICE else [],
        "maxLength": None if data.type in CHOICE else data.maxLength,
        "minLength": min_length,
        "format": data.format,
    }
    ensure_section(session, season_id, section)

    if data.id:
        current = session.execute(
            select(FormQuestions).where(FormQuestions.id == data.id, FormQuestions.seasonId == season_id)
        ).scalar_one_or_none()
        if current is None:
            return Result(False, "Вопрос не найден — обновите страницу.")
        answers = session.execute(
            select(func.count()).select_from(Answers).where(Answers.questionId == data.id)
        ).scalar_one()
        if answers > 0:
            if current.type != data.type:
                return Result(False, "На вопрос уже отвечали — тип ответа менять нельзя. Создайте новый вопрос.")
            if current.format != data.format:
                return Result(False, "На вопрос уже отвечали — формат менять нельзя: старые ответы ему не подойдут.")
            if data.type in CHOICE:
                removed = [option for option in _used_options(session, data.id) if option and option not in options]
                if removed:
                    return Result(False, f"Вариант «{removed[0]}» уже выбирали — убрать его нельзя.")
        old_section = current.section
        for key, value in values.items():
            setattr(current, key, value)
        session.flush()
        if old_section != section:
            renumber_questions(session, season_id)
        return Result(True)

    session.add(
        FormQuestions(
            seasonId=season_id,
            stageKind="APPLICATION",
            order=_max_order(
                session, FormQuestions, FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION"
            )
            + 1,
            **values,
        )
    )
    session.flush()
    renumber_questions(session, season_id)
    return Result(True)


def delete_question(session: Session, season_id: str, question_id: str) -> Result:
    question = session.execute(
        select(FormQuestions).where(FormQuestions.id == question_id, FormQuestions.seasonId == season_id)
    ).scalar_one_or_none()
    if question is None:
        return Result(False, "Вопрос не найден.")
    answers = session.execute(
        select(func.count()).select_from(Answers).where(Answers.questionId == question_id)
    ).scalar_one()
    if answers > 0:
        return Result(
            False,
            "На вопрос уже отвечали — удалить его нельзя, иначе пропадут ответы. Его можно сделать необязательным.",
        )
    session.delete(question)
    session.flush()
    return Result(True)


def item_title(session: Session, kind: str, item_id: str) -> str | None:
    model_by_kind = {"section": FormSections, "question": FormQuestions, "criterion": Criteria, "marker": Markers}
    model = model_by_kind.get(kind)
    if model is None:
        return None
    row = session.get(model, item_id)
    if row is None:
        return None
    return str(getattr(row, "title", None) or getattr(row, "label", ""))


def move(session: Session, kind: str, item_id: str, direction: int) -> Result:
    model_by_kind = {"question": FormQuestions, "criterion": Criteria, "marker": Markers, "section": FormSections}
    model: Any = model_by_kind.get(kind)
    if model is None:
        return Result(False, "Не найдено — обновите страницу.")
    item: Any = session.get(model, item_id)
    if item is None:
        return Result(False, "Не найдено — обновите страницу.")

    conditions = [model.seasonId == item.seasonId, model.stageKind == item.stageKind]
    if kind == "question":
        conditions.append(FormQuestions.section == item.section)
    siblings: list[Any] = list(session.execute(select(model).where(*conditions).order_by(model.order)).scalars().all())
    index = next((i for i, sibling in enumerate(siblings) if sibling.id == item_id), -1)
    other_index = index + direction
    if index < 0 or other_index < 0 or other_index >= len(siblings):
        return Result(True)

    reordered = list(siblings)
    reordered[index], reordered[other_index] = reordered[other_index], reordered[index]
    slots = sorted(sibling.order for sibling in siblings)
    for position, sibling in enumerate(reordered):
        sibling.order = slots[position] if kind == "question" else position + 1
    session.flush()
    if kind in ("section", "question"):
        renumber_questions(session, item.seasonId)
    return Result(True)


def save_criterion(session: Session, season_id: str, data: CriterionInput) -> Result:
    title = data.title.strip()
    if not title:
        return Result(False, "Назовите критерий.")
    if not (1 <= data.maxScore <= 10):
        return Result(False, "Шкала — от 0 до числа от 1 до 10.")

    levels = [
        {"score": level["score"], "text": str(level["text"]).strip()}
        for level in data.levels
        if str(level.get("text", "")).strip()
        and isinstance(level.get("score"), int)
        and 0 <= level["score"] <= data.maxScore
    ]
    levels.sort(key=lambda level: level["score"])

    description = data.description.strip() if data.description and data.description.strip() else None
    if description and len(description) > 1000:
        return Result(False, "Описание — до 1000 знаков.")
    indicators = data.indicators.strip() if data.indicators and data.indicators.strip() else None
    if indicators and len(indicators) > 3000:
        return Result(False, "Индикаторы — до 3000 знаков.")
    examples = data.examples.strip() if data.examples and data.examples.strip() else None
    if examples and len(examples) > 5000:
        return Result(False, "Примеры — до 5000 знаков.")

    values = {
        "title": title,
        "badge": data.badge.strip() if data.badge and data.badge.strip() else None,
        "description": description,
        "indicators": indicators,
        "examples": examples,
        "maxScore": data.maxScore,
        "levels": levels,
    }

    if data.id:
        top = (
            session.execute(select(func.max(ReviewScores.score)).where(ReviewScores.criterionId == data.id)).scalar()
            or 0
        )
        if top > data.maxScore:
            return Result(False, f"Уже стоит балл {top} — шкалу нельзя сделать меньше.")
        criterion = session.get(Criteria, data.id)
        if criterion is None:
            return Result(False, "Критерий не найден.")
        for key, value in values.items():
            setattr(criterion, key, value)
        session.flush()
        return Result(True)

    session.add(
        Criteria(
            seasonId=season_id,
            stageKind=data.stage,
            order=_max_order(session, Criteria, Criteria.seasonId == season_id, Criteria.stageKind == data.stage) + 1,
            **values,
        )
    )
    session.flush()
    return Result(True)


def delete_criterion(session: Session, criterion_id: str) -> Result:
    scores = session.execute(
        select(func.count()).select_from(ReviewScores).where(ReviewScores.criterionId == criterion_id)
    ).scalar_one()
    if scores > 0:
        return Result(False, "По критерию уже ставили баллы — удалить его нельзя.")
    criterion = session.get(Criteria, criterion_id)
    if criterion is not None:
        session.delete(criterion)
        session.flush()
    return Result(True)


def save_marker(session: Session, season_id: str, data: MarkerInput) -> Result:
    title = data.title.strip()
    if not title:
        return Result(False, "Назовите маркер.")
    example = data.example.strip() if data.example and data.example.strip() else None

    if data.id:
        marker = session.get(Markers, data.id)
        if marker is None:
            return Result(False, "Маркер не найден.")
        marker.title = title
        marker.example = example
        session.flush()
        return Result(True)

    session.add(
        Markers(
            seasonId=season_id,
            stageKind=data.stage,
            title=title,
            example=example,
            order=_max_order(session, Markers, Markers.seasonId == season_id, Markers.stageKind == data.stage) + 1,
        )
    )
    session.flush()
    return Result(True)


def delete_marker(session: Session, marker_id: str) -> Result:
    notes = session.execute(
        select(func.count()).select_from(ReviewMarkers).where(ReviewMarkers.markerId == marker_id)
    ).scalar_one()
    if notes > 0:
        return Result(False, "По маркеру уже писали заметки — удалить его нельзя.")
    marker = session.get(Markers, marker_id)
    if marker is not None:
        session.delete(marker)
        session.flush()
    return Result(True)
