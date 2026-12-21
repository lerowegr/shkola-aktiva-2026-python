"""Данные публичного лендинга: тексты, сезон, CTA и SEO.

Тексты и этапы приходят из БД (тикеты 09/24). Пока серверный API сайта
живёт в отдельных тикетах, страница читает те же таблицы через SQLAlchemy
и повторяет чистые правила `lib/site/content.ts`, `lib/site/landing.ts` и
`app/landing/cta.ts`. Внешний контракт — `SiteContent` и `landingCta`.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import MSK, msk_format
from app.domain.stages import current_season
from app.models import SiteContents

ASSESSMENT_STEP = (
    "Очный групповой этап: задания в команде вместе с другими кандидатами. "
    "Корпус, аудиторию и время пришлём уведомлением."
)

SECTION_KEYS = ("hero", "about", "selection", "program", "people", "history", "venue", "faq", "contacts")

DEFAULT_CONTENT: dict[str, Any] = {
    "hero": {
        "tagline": "Анкета, домашнее задание и собеседование. Подавай заявку и следи за этапами в одном кабинете.",
    },
    "about": {
        "title": "Что такое Школа Актива",
        "text": "",
        "points": [],
    },
    "selection": {
        "title": "Как попасть",
        "intro": "Отбор идёт по шагам. Результат каждого шага приходит в кабинет и в Telegram.",
        "steps": {
            "APPLICATION": (
                "Расскажи о себе и выполни домашнее задание — оно последний шаг анкеты. "
                "Всё сохраняется само: можно заполнять в несколько заходов."
            ),
            "HOMEWORK": (
                "Домашнее задание — последний шаг анкеты: ответ PDF-файлом или текстом, отправляется вместе с ней."
            ),
            "ASSESSMENT": ASSESSMENT_STEP,
            "INTERVIEW": "Выбери удобное время в кабинете и приходи знакомиться. Перенести запись можно за 12 часов.",
            "RESULTS": "Итоги появятся в кабинете, а уведомление придёт на сайт и в Telegram.",
        },
    },
    "program": {"title": "Программа", "items": []},
    "people": {"title": "Люди Школы", "items": []},
    "history": {"title": "История", "items": []},
    "venue": {"title": "Где и когда", "place": "", "dates": "", "text": "", "photos": []},
    "faq": {
        "title": "Частые вопросы",
        "items": [
            {
                "question": "Как подать заявку?",
                "answer": (
                    "Нажми «Подать заявку», войди через Telegram или почту и заполни анкету в кабинете. "
                    "Черновик сохраняется сам."
                ),
            },
            {
                "question": "Можно ли поправить анкету после отправки?",
                "answer": "Нет. Отправленную анкету уже читают организаторы, поэтому перед отправкой проверь ответы.",
            },
            {
                "question": "Как сдать домашнее задание?",
                "answer": (
                    "Одним файлом PDF до 20 МБ: в кабинете на сайте или отправь файл боту в Telegram. "
                    "До дедлайна можно пересдать, засчитается последняя версия."
                ),
            },
            {
                "question": "Можно ли перенести собеседование?",
                "answer": "Да, в кабинете, но не позже чем за 12 часов до начала.",
            },
            {
                "question": "Где задать вопрос организаторам?",
                "answer": (
                    "В кабинете есть раздел «Сообщения». Можно написать и боту в Telegram: ответ придёт туда же."
                ),
            },
        ],
    },
    "contacts": {"telegram": "", "vk": "", "email": ""},
}

SELECTION_LOOK: dict[str, dict[str, str]] = {
    "APPLICATION": {"tone": "bg-brand-green-soft", "object": "cursor-pixel"},
    "HOMEWORK": {"tone": "bg-brand-yellow-soft", "object": "star-pixel"},
    "ASSESSMENT": {"tone": "bg-brand-orange-soft", "object": "flame-pixel"},
    "INTERVIEW": {"tone": "bg-brand-purple-soft", "object": "smile-pixel"},
    "RESULTS": {"tone": "bg-brand-blue-soft", "object": "heart-pixel"},
}

STATE_LABEL: dict[str, tuple[str, str]] = {
    "open": ("Идёт сейчас", "bg-ink text-paper"),
    "upcoming": ("Скоро", "bg-card/70 text-ink"),
    "closed": ("Завершён", "bg-card/50 text-ink-soft"),
}

STICKER_NAMES: tuple[str, ...] = (
    "asterisk",
    "star",
    "smile",
    "cursor",
    "mascot-yellow",
    "heart",
    "flame",
    "logo-short",
    "mascot-blue",
    "logo",
)

ABOUT_STICKERS: tuple[dict[str, str], ...] = (
    {"tone": "bg-brand-green-soft", "turn": "-rotate-3", "mascot": "green"},
    {"tone": "bg-brand-yellow-soft", "turn": "rotate-2", "mascot": "yellow-b"},
    {"tone": "bg-brand-purple-soft", "turn": "-rotate-1", "mascot": "purple"},
    {"tone": "bg-brand-blue-soft", "turn": "rotate-3", "mascot": "blue-b"},
)

MASCOTS: tuple[dict[str, str], ...] = (
    {"tone": "bg-brand-yellow-soft", "mascot": "yellow-b"},
    {"tone": "bg-brand-blue-soft", "mascot": "blue-a"},
    {"tone": "bg-brand-orange-soft", "mascot": "orange"},
    {"tone": "bg-brand-purple-soft", "mascot": "purple"},
    {"tone": "bg-brand-green-soft", "mascot": "green"},
    {"tone": "bg-brand-red-soft", "mascot": "orange-angry"},
)

FINAL_MASCOTS: tuple[dict[str, str], ...] = (
    {"name": "green", "place": "-top-6 -left-16 w-24 -rotate-12 sm:-left-28 sm:w-32"},
    {"name": "purple", "place": "-top-4 -right-16 w-24 rotate-12 sm:-right-28 sm:w-32"},
    {"name": "blue-a", "place": "-bottom-6 -left-14 w-24 rotate-6 sm:-left-24 sm:w-28"},
    {"name": "yellow-b", "place": "-bottom-4 -right-14 w-24 -rotate-6 sm:-right-24 sm:w-28"},
)

_LINK = re.compile(r"^https://\S+$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHOTO_ID = re.compile(r"^[a-z0-9]{20,40}$")


class SupportsLandingUser(Protocol):
    @property
    def is_staff(self) -> bool: ...

    @property
    def needs_profile(self) -> bool: ...


def _clean(value: Any, max_len: int, *, required: bool = False) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if required and not cleaned:
        return None
    if len(cleaned) > max_len:
        return None
    return cleaned


def _valid_photo(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping):
        return None
    photo_id = raw.get("id")
    alt = _clean(raw.get("alt", ""), 160)
    if not isinstance(photo_id, str) or not _PHOTO_ID.match(photo_id) or alt is None:
        return None
    return {"id": photo_id, "alt": alt}


def _valid_photos(raw: Any, max_count: int) -> list[dict[str, str]] | None:
    if not isinstance(raw, list) or len(raw) > max_count:
        return None
    photos: list[dict[str, str]] = []
    for item in raw:
        photo = _valid_photo(item)
        if photo is None:
            return None
        photos.append(photo)
    return photos


def _valid_card(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, Mapping):
        return None
    title = _clean(raw.get("title"), 60, required=True)
    text = _clean(raw.get("text", ""), 240)
    if title is None or text is None:
        return None
    return {"title": title, "text": text}


def _valid_section(key: str, raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    if key == "hero":
        tagline = _clean(raw.get("tagline"), 160)
        return {"tagline": tagline} if tagline is not None else None
    if key == "about":
        title = _clean(raw.get("title"), 80)
        text = _clean(raw.get("text"), 900)
        points_raw = raw.get("points")
        if title is None or text is None or not isinstance(points_raw, list) or len(points_raw) > 4:
            return None
        points: list[str] = []
        for point in points_raw:
            cleaned = _clean(point, 140)
            if cleaned is None:
                return None
            points.append(cleaned)
        return {"title": title, "text": text, "points": points}
    if key == "selection":
        title = _clean(raw.get("title"), 80)
        intro = _clean(raw.get("intro"), 300)
        steps_raw = raw.get("steps")
        if title is None or intro is None or not isinstance(steps_raw, Mapping):
            return None
        steps = dict(DEFAULT_CONTENT["selection"]["steps"])
        for kind in steps:
            value = steps_raw.get(kind)
            if kind == "ASSESSMENT" and value is None:
                continue
            cleaned = _clean(value, 300)
            if cleaned is None:
                return None
            steps[kind] = cleaned
        return {"title": title, "intro": intro, "steps": steps}
    if key == "program":
        title = _clean(raw.get("title"), 80)
        items = raw.get("items")
        if title is None or not isinstance(items, list) or len(items) > 8:
            return None
        cards = [_valid_card(item) for item in items]
        if any(card is None for card in cards):
            return None
        return {"title": title, "items": [card for card in cards if card is not None]}
    if key == "people":
        title = _clean(raw.get("title"), 80)
        items = raw.get("items")
        if title is None or not isinstance(items, list) or len(items) > 60:
            return None
        people: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, Mapping):
                return None
            name = _clean(item.get("name"), 60, required=True)
            role = _clean(item.get("role", ""), 60)
            photos = _valid_photos(item.get("photos", []), 8)
            if name is None or role is None or photos is None:
                return None
            people.append({"name": name, "role": role, "photos": photos})
        return {"title": title, "items": people}
    if key == "history":
        title = _clean(raw.get("title"), 80)
        items = raw.get("items")
        if title is None or not isinstance(items, list) or len(items) > 40:
            return None
        events: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, Mapping):
                return None
            year = _clean(item.get("year"), 16, required=True)
            event_title = _clean(item.get("title", ""), 80)
            text = _clean(item.get("text", ""), 300)
            if year is None or event_title is None or text is None:
                return None
            photo_raw = item.get("photo")
            photo = None
            if photo_raw is not None:
                photo = _valid_photo(photo_raw)
                if photo is None:
                    return None
            events.append({"year": year, "title": event_title, "text": text, "photo": photo})
        return {"title": title, "items": events}
    if key == "venue":
        title = _clean(raw.get("title"), 80)
        place = _clean(raw.get("place", ""), 120)
        dates = _clean(raw.get("dates", ""), 80)
        text = _clean(raw.get("text", ""), 400)
        photos = _valid_photos(raw.get("photos", []), 12)
        if title is None or place is None or dates is None or text is None or photos is None:
            return None
        return {"title": title, "place": place, "dates": dates, "text": text, "photos": photos}
    if key == "faq":
        title = _clean(raw.get("title"), 80)
        items = raw.get("items")
        if title is None or not isinstance(items, list) or len(items) > 16:
            return None
        questions: list[dict[str, str]] = []
        for item in items:
            if not isinstance(item, Mapping):
                return None
            question = _clean(item.get("question"), 160, required=True)
            answer = _clean(item.get("answer"), 800, required=True)
            if question is None or answer is None:
                return None
            questions.append({"question": question, "answer": answer})
        return {"title": title, "items": questions}
    if key == "contacts":
        telegram_raw, vk_raw, email_raw = raw.get("telegram", ""), raw.get("vk", ""), raw.get("email", "")
        if not isinstance(telegram_raw, str) or not isinstance(vk_raw, str) or not isinstance(email_raw, str):
            return None
        telegram, vk, email = telegram_raw.strip(), vk_raw.strip(), email_raw.strip()
        if len(telegram) > 200 or len(vk) > 200 or len(email) > 120:
            return None
        if (telegram and not _LINK.match(telegram)) or (vk and not _LINK.match(vk)):
            return None
        if email and not _EMAIL.match(email):
            return None
        return {"telegram": telegram, "vk": vk, "email": email}
    return None


def merge_content(raw: Any) -> dict[str, Any]:
    """Тексты из базы поверх значений по умолчанию, по разделам."""
    stored = raw if isinstance(raw, Mapping) else {}
    result: dict[str, Any] = copy.deepcopy(DEFAULT_CONTENT)
    for key in SECTION_KEYS:
        if key not in stored:
            continue
        parsed = _valid_section(key, stored[key])
        if parsed is not None:
            result[key] = parsed
    return result


def has_content(content: Mapping[str, Any], key: str) -> bool:
    if key == "about":
        about = content["about"]
        return bool(about["text"] or about["points"])
    if key in {"program", "people", "history", "faq"}:
        return bool(content[key]["items"])
    if key == "venue":
        venue = content["venue"]
        return bool(venue["place"] or venue["dates"] or venue["text"] or venue["photos"])
    if key == "contacts":
        contacts = content["contacts"]
        return bool(contacts["telegram"] or contacts["vk"] or contacts["email"])
    return True


def _year_of(year: str) -> int | None:
    match = re.match(r"^\s*(\d{4})", year)
    return int(match.group(1)) if match else None


def latest_events(items: Sequence[Mapping[str, Any]], count: int | None = None) -> list[dict[str, Any]]:
    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: (-(_year_of(str(pair[1].get("year", ""))) or -(10**9)), pair[0]))
    result = [dict(item) for _, item in indexed]
    return result[:count] if count is not None else result


def _parse_dt(value: datetime | str | date) -> datetime:
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def days_left(closes_at: str | datetime | None, now: datetime | None = None) -> str | None:
    """«Осталось 13 дней», «остался 1 день», «последний день» — по Москве."""
    if not closes_at:
        return None
    end = _parse_dt(closes_at)
    current = now or datetime.now(UTC)
    if end <= current:
        return None
    days = (end.astimezone(MSK).date() - current.astimezone(MSK).date()).days
    if days <= 0:
        return "последний день"
    mod10, mod100 = days % 10, days % 100
    if mod10 == 1 and mod100 != 11:
        return f"остался {days} день"
    if 2 <= mod10 <= 4 and (mod100 < 12 or mod100 > 14):
        return f"осталось {days} дня"
    return f"осталось {days} дней"


def landing_cta(
    stages: Sequence[Mapping[str, Any]],
    user: Mapping[str, Any] | SupportsLandingUser | None,
    format_date: Callable[[str, str], str] = msk_format,
) -> dict[str, Any]:
    """Главная кнопка лендинга — порт app/landing/cta.ts."""
    application = next((stage for stage in stages if stage.get("kind") == "APPLICATION"), None)
    state = str(application.get("state", "upcoming")) if application else "upcoming"

    if state == "open":
        closes_at = application.get("closesAt") if application else None
        status = f"Анкета открыта до {format_date(str(closes_at), 'd MMMM')}" if closes_at else "Анкета открыта"
    elif state == "upcoming":
        opens_at = application.get("opensAt") if application else None
        status = f"Анкета откроется {format_date(str(opens_at), 'd MMMM')}" if opens_at else "Анкета скоро откроется"
    else:
        status = "Приём анкет завершён"

    is_staff = False
    needs_profile = False
    if user is not None:
        if isinstance(user, Mapping):
            is_staff = bool(user.get("isStaff"))
            needs_profile = bool(user.get("needsProfile"))
        else:
            is_staff = bool(user.is_staff)
            needs_profile = bool(user.needs_profile)

    if user is not None and needs_profile:
        return {"label": "Зарегистрироваться", "to": "/cabinet/welcome", "status": status, "live": state == "open"}
    if user is not None:
        if is_staff:
            return {"label": "Кабинет организатора", "to": "/staff", "status": status, "live": state == "open"}
        return {"label": "Мой кабинет", "to": "/cabinet", "status": status, "live": state == "open"}
    if state == "open":
        return {"label": "Подать заявку", "to": "/login", "status": status, "live": True}
    if state == "upcoming":
        return {"label": "Зарегистрироваться", "to": "/login", "status": status, "live": False}
    return {"label": "Войти в кабинет", "to": "/login", "status": status, "live": False}


def load_site_data(session: Session) -> dict[str, Any]:
    """Сезон и тексты сайта из БД (пустой сезон → DEFAULT_CONTENT)."""
    from app.core.serialization import json_ready

    season = current_season(session)
    raw_content: Any = {}
    if season is not None:
        row = session.execute(
            select(SiteContents).where(SiteContents.seasonId == str(season["id"])).limit(1)
        ).scalar_one_or_none()
        if row is not None:
            raw_content = row.data
    content = merge_content(raw_content)
    normalized_season = json_ready(season) if season is not None else None
    return {"season": normalized_season, "content": content}


def _landing_links(content: Mapping[str, Any], stages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"href": "#o-shkole", "label": "О Школе", "show": has_content(content, "about")},
        {"href": "#otbor", "label": "Отбор", "show": bool(stages)},
        {"href": "#programma", "label": "Программа", "show": has_content(content, "program")},
        {"href": "#lyudi", "label": "Люди", "show": has_content(content, "people")},
        {"href": "#mesto", "label": "Где и когда", "show": has_content(content, "venue")},
        {"href": "#voprosy", "label": "Вопросы", "show": has_content(content, "faq")},
    ]


def _stage_dates(stage: Mapping[str, Any]) -> str:
    opens_at, closes_at = stage.get("opensAt"), stage.get("closesAt")
    if opens_at and closes_at:
        return f"с {msk_format(str(opens_at), 'd MMMM')} по {msk_format(str(closes_at), 'd MMMM')}"
    if opens_at:
        return f"с {msk_format(str(opens_at), 'd MMMM')}"
    if closes_at:
        return f"до {msk_format(str(closes_at), 'd MMMM')}"
    return "Даты объявим позже"


def build_landing_context(
    site: Mapping[str, Any],
    user: Mapping[str, Any] | SupportsLandingUser | None,
    *,
    app_url: str,
    app_config: Mapping[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    content = merge_content(site.get("content"))
    season = site.get("season") if isinstance(site.get("season"), Mapping) else None
    stages = list(season.get("stages") or []) if season else []
    year = int(season.get("year") or 2026) if season else 2026
    base_url = app_url.rstrip("/")
    cta = landing_cta(stages, user, msk_format)
    closes_at = next((stage.get("closesAt") for stage in stages if stage.get("kind") == "APPLICATION"), None)
    description = str(content["hero"]["tagline"] or "Отбор в Школу Актива: анкета, задание и собеседование.")
    links = [link for link in _landing_links(content, stages) if link["show"]]

    user_dict: dict[str, Any] | None = None
    if user is not None:
        if hasattr(user, "to_dict"):
            user_dict = user.to_dict()
        elif isinstance(user, Mapping):
            user_dict = dict(user)
    from app.core.serialization import json_ready

    user_json = json_ready(user_dict) if user_dict is not None else None

    organization: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Школа Актива",
        "url": f"{base_url}/",
        "logo": f"{base_url}/brand/logo-sticker.webp",
        "sameAs": [value for value in (content["contacts"]["telegram"], content["contacts"]["vk"]) if value],
    }
    json_ld: list[dict[str, Any]] = [organization]
    if has_content(content, "faq"):
        json_ld.append(
            {
                "@context": "https://schema.org",
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": item["question"],
                        "acceptedAnswer": {"@type": "Answer", "text": item["answer"]},
                    }
                    for item in content["faq"]["items"]
                ],
            }
        )

    state_application = next((stage for stage in stages if stage.get("kind") == "APPLICATION"), None)
    state = str(state_application.get("state", "upcoming")) if state_application else "upcoming"
    telegram = str(content["contacts"]["telegram"] or "")
    if state == "open":
        finale_copy = {
            "title": "Ждём твою анкету",
            "text": "Заполнить можно в несколько заходов: черновик сохраняется сам.",
        }
    elif state == "upcoming":
        finale_copy = {
            "title": "Зарегистрируйся заранее",
            "text": "Пришлём уведомление, как только анкета откроется.",
        }
    else:
        finale_copy = {
            "title": "Приём анкет завершён",
            "text": "Новости о Школе публикуем в Telegram-канале."
            if telegram
            else "Новости о Школе появятся в кабинете.",
        }

    visible_stages = []
    for stage in stages:
        if stage.get("kind") == "HOMEWORK":
            continue
        kind = str(stage.get("kind", ""))
        look = SELECTION_LOOK.get(kind, SELECTION_LOOK["APPLICATION"])
        state_key = str(stage.get("state", "upcoming"))
        label, state_class = STATE_LABEL.get(state_key, STATE_LABEL["upcoming"])
        visible_stages.append(
            {
                "id": stage.get("id"),
                "kind": kind,
                "title": stage.get("title"),
                "state": state_key,
                "state_label": label,
                "state_class": state_class,
                "dates": _stage_dates(stage),
                "description": content["selection"]["steps"].get(kind, ""),
                "tone": look["tone"],
                "object": look["object"],
                "show_cta": kind == "APPLICATION" and state_key != "closed",
            }
        )

    about_paragraphs = [
        paragraph.strip() for paragraph in re.split(r"\n\s*\n", str(content["about"]["text"])) if paragraph.strip()
    ]
    about_points = [
        {
            "text": point,
            "tone": ABOUT_STICKERS[index % len(ABOUT_STICKERS)]["tone"],
            "turn": ABOUT_STICKERS[index % len(ABOUT_STICKERS)]["turn"],
            "mascot": ABOUT_STICKERS[index % len(ABOUT_STICKERS)]["mascot"],
        }
        for index, point in enumerate(content["about"]["points"])
    ]
    people_items = []
    for index, person in enumerate(content["people"]["items"]):
        mascot = MASCOTS[index % len(MASCOTS)]
        people_items.append({**person, "tone": mascot["tone"], "mascot": mascot["mascot"]})
    history_items = latest_events(content["history"]["items"])
    left = days_left(closes_at, now)
    if left:
        left = left[0].upper() + left[1:]

    landing_props = {
        "content": content,
        "stages": stages,
        "user": user_json,
        "year": year,
        "appUrl": base_url,
    }

    return {
        "html_class": "landing",
        "title_full": f"Школа Актива {year}",
        "description": description,
        "og_title": f"Школа Актива {year}",
        "og_description": description,
        "og_url": f"{base_url}/",
        "og_image": f"{base_url}/brand/og.jpg",
        "canonical": f"{base_url}/",
        "app_url": base_url,
        "app_config": app_config,
        "content": content,
        "season": season,
        "stages": stages,
        "visible_stages": visible_stages,
        "year": year,
        "cta": cta,
        "links": links,
        "closes_at": closes_at,
        "days_left": left,
        "user": user_json,
        "about_paragraphs": about_paragraphs,
        "about_points": about_points,
        "people_items": people_items,
        "history_items": history_items,
        "stickers": list(STICKER_NAMES),
        "finale_copy": finale_copy,
        "final_mascots": list(FINAL_MASCOTS),
        "json_ld": json_ld,
        "landing_props": landing_props,
        "is_staff": bool(user_json.get("isStaff")) if isinstance(user_json, Mapping) else False,
        "application_state": state,
    }


def build_test_context(
    *,
    app_url: str,
    app_config: Mapping[str, Any],
    user: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return {
        "html_class": "",
        "title": "Тест про ША",
        "description": "Проверь, насколько хорошо ты знаешь Школу Актива.",
        "app_url": app_url.rstrip("/"),
        "app_config": app_config,
        "user": user,
        "test_props": {"user": user},
    }


def build_error_context(*, app_config: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "html_class": "",
        "title": "Сайт временно недоступен",
        "description": "Не получилось загрузить сайт. Попробуйте обновить страницу чуть позже.",
        "app_config": app_config,
    }
