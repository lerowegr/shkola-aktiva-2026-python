"""Тексты лендинга: схема, значения по умолчанию и сборка из базы.

Модуль чистый — без базы: им пользуются и сервер, и форма в админке.

Значения по умолчанию — только правда о том, как устроен отбор на этой
платформе. Программу, роли, историю, место и контакты знают организаторы:
по умолчанию они пустые, и пустой раздел на сайте не показывается.
Выдуманная дата на лендинге хуже, чем отсутствие раздела.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

# Шаг ЦО появился позже остальных: у сохранённых текстов его нет, и без
# значения по умолчанию весь раздел «Отбор» откатился бы к умолчаниям.
ASSESSMENT_STEP = (
    "Очный групповой этап: задания в команде вместе с другими кандидатами. "
    "Корпус, аудиторию и время пришлём уведомлением."
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in type(self).model_fields


def _text(value: str, max_len: int, message: str | None = None) -> str:
    value = value.strip()
    if len(value) > max_len:
        raise ValueError(message or f"Слишком длинно: до {max_len} знаков.")
    return value


def _required(value: str, max_len: int, message: str, max_message: str | None = None) -> str:
    value = _text(value, max_len, max_message)
    if not value:
        raise ValueError(message)
    return value


class PhotoRef(_Model):
    """Ссылка на фото сайта (таблица site_images). Подпись — что на фото."""

    id: str
    alt: str

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9]{20,40}", value):
            raise ValueError("Фото не найдено — загрузите его заново.")
        return value

    @field_validator("alt")
    @classmethod
    def _check_alt(cls, value: str) -> str:
        return _text(value, 160)


class Hero(_Model):
    tagline: str

    @field_validator("tagline")
    @classmethod
    def _check_tagline(cls, value: str) -> str:
        return _text(value, 160)


class About(_Model):
    title: str
    text: str
    points: list[str]

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _text(value, 900)

    @field_validator("points")
    @classmethod
    def _check_points(cls, value: list[str]) -> list[str]:
        if len(value) > 4:
            raise ValueError("Не больше 4 пунктов.")
        return [_text(item, 140) for item in value]


class SelectionSteps(_Model):
    APPLICATION: str
    HOMEWORK: str
    ASSESSMENT: str = ASSESSMENT_STEP
    INTERVIEW: str
    RESULTS: str

    @field_validator("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW", "RESULTS")
    @classmethod
    def _check_step(cls, value: str) -> str:
        return _text(value, 300)


class Selection(_Model):
    title: str
    intro: str
    steps: SelectionSteps

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("intro")
    @classmethod
    def _check_intro(cls, value: str) -> str:
        return _text(value, 300)


class Card(_Model):
    title: str
    text: str

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _required(value, 60, "У пункта нужен заголовок.")

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _text(value, 240)


class Program(_Model):
    title: str
    items: list[Card]

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("items")
    @classmethod
    def _check_items(cls, value: list[Card]) -> list[Card]:
        if len(value) > 8:
            raise ValueError("Не больше 8 пунктов.")
        return value


class Person(_Model):
    name: str
    role: str
    photos: list[PhotoRef]

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return _required(value, 60, "Укажите имя.")

    @field_validator("role")
    @classmethod
    def _check_role(cls, value: str) -> str:
        return _text(value, 60)

    @field_validator("photos")
    @classmethod
    def _check_photos(cls, value: list[PhotoRef]) -> list[PhotoRef]:
        if len(value) > 8:
            raise ValueError("Не больше 8 пунктов.")
        return value


class People(_Model):
    title: str
    items: list[Person]

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("items")
    @classmethod
    def _check_items(cls, value: list[Person]) -> list[Person]:
        if len(value) > 60:
            raise ValueError("Не больше 60 пунктов.")
        return value


class HistoryItem(_Model):
    year: str
    title: str
    text: str
    photo: PhotoRef | None = None

    @field_validator("year")
    @classmethod
    def _check_year(cls, value: str) -> str:
        return _required(value, 16, "Укажите год.")

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _text(value, 300)


class History(_Model):
    title: str
    items: list[HistoryItem]

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("items")
    @classmethod
    def _check_items(cls, value: list[HistoryItem]) -> list[HistoryItem]:
        if len(value) > 40:
            raise ValueError("Не больше 40 пунктов.")
        return value


class Venue(_Model):
    title: str
    place: str
    dates: str
    text: str
    photos: list[PhotoRef] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("place")
    @classmethod
    def _check_place(cls, value: str) -> str:
        return _text(value, 120)

    @field_validator("dates")
    @classmethod
    def _check_dates(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("text")
    @classmethod
    def _check_text(cls, value: str) -> str:
        return _text(value, 400)

    @field_validator("photos")
    @classmethod
    def _check_photos(cls, value: list[PhotoRef]) -> list[PhotoRef]:
        if len(value) > 12:
            raise ValueError("Не больше 12 пунктов.")
        return value


class FaqItem(_Model):
    question: str
    answer: str

    @field_validator("question")
    @classmethod
    def _check_question(cls, value: str) -> str:
        return _required(value, 160, "Нужен вопрос.")

    @field_validator("answer")
    @classmethod
    def _check_answer(cls, value: str) -> str:
        return _required(value, 800, "Нужен ответ.")


class Faq(_Model):
    title: str
    items: list[FaqItem]

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        return _text(value, 80)

    @field_validator("items")
    @classmethod
    def _check_items(cls, value: list[FaqItem]) -> list[FaqItem]:
        if len(value) > 16:
            raise ValueError("Не больше 16 пунктов.")
        return value


class Contacts(_Model):
    telegram: str
    vk: str
    email: str

    @field_validator("telegram", "vk")
    @classmethod
    def _check_link(cls, value: str) -> str:
        value = value.strip()
        if len(value) > 200:
            raise ValueError("Слишком длинная ссылка.")
        if value and not re.fullmatch(r"https://\S+", value):
            raise ValueError("Ссылка должна начинаться с https://")
        return value

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        value = value.strip()
        if len(value) > 120:
            raise ValueError("Слишком длинно: до 120 знаков.")
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Почта указана неверно.")
        return value


class SiteContent(_Model):
    hero: Hero
    about: About
    selection: Selection
    program: Program
    people: People
    history: History
    venue: Venue
    faq: Faq
    contacts: Contacts


SECTIONS: dict[str, type[BaseModel]] = {
    "hero": Hero,
    "about": About,
    "selection": Selection,
    "program": Program,
    "people": People,
    "history": History,
    "venue": Venue,
    "faq": Faq,
    "contacts": Contacts,
}

SECTION_KEYS: tuple[str, ...] = tuple(SECTIONS)

SECTION_LABELS: dict[str, str] = {
    "hero": "Первый экран",
    "about": "О Школе",
    "selection": "Отбор",
    "program": "Программа",
    "people": "Люди",
    "history": "История",
    "venue": "Место и даты",
    "faq": "Вопросы",
    "contacts": "Контакты",
}

DEFAULT_CONTENT = SiteContent(
    hero=Hero(tagline="Анкета, домашнее задание и собеседование. Подавай заявку и следи за этапами в одном кабинете."),
    about=About(
        title="Что такое Школа Актива",
        text="",
        points=[],
    ),
    selection=Selection(
        title="Как попасть",
        intro="Отбор идёт по шагам. Результат каждого шага приходит в кабинет и в Telegram.",
        steps=SelectionSteps(
            APPLICATION=(
                "Расскажи о себе и выполни домашнее задание — оно последний шаг анкеты. "
                "Всё сохраняется само: можно заполнять в несколько заходов."
            ),
            HOMEWORK=(
                "Домашнее задание — последний шаг анкеты: ответ PDF-файлом или текстом, отправляется вместе с ней."
            ),
            ASSESSMENT=ASSESSMENT_STEP,
            INTERVIEW="Выбери удобное время в кабинете и приходи знакомиться. Перенести запись можно за 12 часов.",
            RESULTS="Итоги появятся в кабинете, а уведомление придёт на сайт и в Telegram.",
        ),
    ),
    program=Program(title="Программа", items=[]),
    people=People(title="Люди Школы", items=[]),
    history=History(title="История", items=[]),
    venue=Venue(title="Где и когда", place="", dates="", text="", photos=[]),
    faq=Faq(
        title="Частые вопросы",
        items=[
            FaqItem(
                question="Как подать заявку?",
                answer=(
                    "Нажми «Подать заявку», войди через Telegram или почту и заполни анкету в кабинете. "
                    "Черновик сохраняется сам."
                ),
            ),
            FaqItem(
                question="Можно ли поправить анкету после отправки?",
                answer="Нет. Отправленную анкету уже читают организаторы, поэтому перед отправкой проверь ответы.",
            ),
            FaqItem(
                question="Как сдать домашнее задание?",
                answer=(
                    "Одним файлом PDF до 20 МБ: в кабинете на сайте или отправь файл боту в Telegram. "
                    "До дедлайна можно пересдать, засчитается последняя версия."
                ),
            ),
            FaqItem(
                question="Можно перенести собеседование?",
                answer="Да, в кабинете, но не позже чем за 12 часов до начала.",
            ),
            FaqItem(
                question="Где задать вопрос организаторам?",
                answer=("В кабинете есть раздел «Сообщения». Можно написать и боту в Telegram: ответ придёт туда же."),
            ),
        ],
    ),
    contacts=Contacts(telegram="", vk="", email=""),
)


def parse_content(raw: object) -> SiteContent:
    """Разобрать тексты строго по схеме (неизвестные поля отбрасываются)."""
    return SiteContent.model_validate(raw)


def merge_content(raw: object) -> SiteContent:
    """Тексты из базы поверх значений по умолчанию — по разделам.

    Раздел, который не прошёл схему (старый формат, ручная правка базы),
    берётся по умолчанию: сломанный раздел не должен ронять главную страницу.
    """
    stored = raw.model_dump() if isinstance(raw, BaseModel) else raw
    if not isinstance(stored, dict):
        stored = {}
    result = deepcopy(DEFAULT_CONTENT)
    for key in SECTION_KEYS:
        if key not in stored:
            continue
        try:
            parsed = SECTIONS[key].model_validate(stored[key])
        except ValidationError:
            continue
        setattr(result, key, parsed)
    return result


def has_content(content: SiteContent, key: str) -> bool:
    """Есть ли что показать в разделе. Пустой раздел на сайте не рисуется."""
    if key == "about":
        return bool(content.about.text or content.about.points)
    if key == "program":
        return len(content.program.items) > 0
    if key == "people":
        return len(content.people.items) > 0
    if key == "history":
        return len(content.history.items) > 0
    if key == "faq":
        return len(content.faq.items) > 0
    if key == "venue":
        return bool(content.venue.place or content.venue.dates or content.venue.text or content.venue.photos)
    if key == "contacts":
        return bool(content.contacts.telegram or content.contacts.vk or content.contacts.email)
    return True


def photo_ids(content: SiteContent) -> list[str]:
    """Все фото, на которые ссылаются тексты, — для проверки и уборки."""
    ids: list[str] = []
    for person in content.people.items:
        ids.extend(photo.id for photo in person.photos)
    ids.extend(photo.id for photo in content.venue.photos)
    for item in content.history.items:
        if item.photo is not None:
            ids.append(item.photo.id)
    return list(dict.fromkeys(ids))


def content_dict(content: SiteContent) -> dict[str, Any]:
    return content.model_dump()


# Алиас на случай вызовов из кода миграции, где схема называлась siteContentSchema.
site_content_schema = SiteContent
