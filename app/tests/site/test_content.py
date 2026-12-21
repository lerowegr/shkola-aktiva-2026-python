from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.api.actions import russian_message
from app.domain.site.content import (
    DEFAULT_CONTENT,
    HistoryItem,
    PhotoRef,
    has_content,
    merge_content,
    parse_content,
    photo_ids,
)


def first_message(error: ValidationError) -> str:
    return russian_message(error)


def test_trims_and_ignores_extra_fields() -> None:
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["hero"] = {"tagline": "  Привет  ", "lie": "лишнее"}
    parsed = parse_content(raw)
    assert parsed.hero.model_dump() == {"tagline": "Привет"}


def test_limits_and_russian_messages() -> None:
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["hero"] = {"tagline": "а" * 161}
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert first_message(error.value) == "Слишком длинно: до 160 знаков."

    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["about"]["points"] = ["1", "2", "3", "4", "5"]
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert first_message(error.value) == "Не больше 4 пунктов."


def test_links_only_https_email_like_email() -> None:
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["contacts"] = {"telegram": "javascript:alert(1)", "vk": "", "email": "не почта"}
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert error.value.errors()[0]["msg"].removeprefix("Value error, ") == "Ссылка должна начинаться с https://"
    assert error.value.errors()[1]["msg"].removeprefix("Value error, ") == "Почта указана неверно."


def test_merge_keeps_defaults_for_missing_and_broken_sections() -> None:
    merged = merge_content({"hero": {"tagline": "Своё"}, "faq": {"title": 1}})
    assert merged.hero.tagline == "Своё"
    assert merged.faq == DEFAULT_CONTENT.faq
    assert merged.selection == DEFAULT_CONTENT.selection
    assert merge_content(None) == DEFAULT_CONTENT


def test_people_photos_limits_and_required_name() -> None:
    photo: dict[str, object] = {"id": "cabcdefghijklmnopqrstuvw", "alt": ""}
    person: dict[str, object] = {"name": "Аня", "role": "Медиа", "photos": [photo]}
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["people"] = {"title": "", "items": [person]}
    assert parse_content(raw).people.items[0].name == "Аня"

    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["people"] = {"title": "", "items": [{**person, "name": " "}]}
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert first_message(error.value) == "Укажите имя."

    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["people"] = {"title": "", "items": [{**person, "photos": [photo] * 9}]}
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert first_message(error.value) == "Не больше 8 пунктов."

    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["venue"]["photos"] = [{**photo, "alt": "а" * 161}]
    with pytest.raises(ValidationError) as error:
        parse_content(raw)
    assert first_message(error.value) == "Слишком длинно: до 160 знаков."


def test_history_limits_and_old_roles_dropped() -> None:
    event = {"year": "2025", "title": "", "text": "", "photo": None}
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    raw["history"] = {"title": "", "items": [event] * 40}
    parsed = parse_content(raw)
    assert parsed.history.items[0].photo is None

    raw["history"] = {"title": "", "items": [event] * 41}
    with pytest.raises(ValidationError):
        parse_content(raw)

    merged = merge_content({"roles": {"title": "Роли", "items": [{"title": "Медиа", "text": ""}]}})
    assert "roles" not in merged.model_dump()
    assert merged.people == DEFAULT_CONTENT.people


def test_old_selection_without_assessment_step_gets_default() -> None:
    raw = deepcopy(DEFAULT_CONTENT.model_dump())
    del raw["selection"]["steps"]["ASSESSMENT"]
    parsed = parse_content(raw)
    assert parsed.selection.steps.ASSESSMENT.startswith("Очный групповой этап")


def test_has_content_and_photo_ids() -> None:
    assert has_content(DEFAULT_CONTENT, "program") is False
    assert has_content(DEFAULT_CONTENT, "venue") is False
    assert has_content(DEFAULT_CONTENT, "faq") is True
    venue = deepcopy(DEFAULT_CONTENT)
    venue.venue.dates = "июль"
    assert has_content(venue, "venue") is True
    with_photo = deepcopy(DEFAULT_CONTENT)
    with_photo.venue.photos = [PhotoRef(id="cabcdefghijklmnopqrstuvw", alt="")]
    assert has_content(with_photo, "venue") is True
    assert has_content(DEFAULT_CONTENT, "people") is False

    content = deepcopy(DEFAULT_CONTENT)
    photo = PhotoRef(id="cabcdefghijklmnopqrstuvw", alt="")
    content.venue.photos = [photo, photo]
    content.history.items = [
        HistoryItem(
            year="2024",
            title="",
            text="",
            photo=PhotoRef(id="dabcdefghijklmnopqrstuvw", alt=""),
        )
    ]
    assert photo_ids(content) == ["cabcdefghijklmnopqrstuvw", "dabcdefghijklmnopqrstuvw"]
