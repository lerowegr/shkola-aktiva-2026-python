from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.tests.web.helpers import make_client, make_fixture, make_user
from app.web.headers import PrivateNoindexMiddleware, is_private_path
from app.web.pages import (
    PageConfig,
    SiteDataResult,
    get_landing_user,
    get_site_data,
    get_test_user,
    page_config,
)
from app.web.site_data import DEFAULT_CONTENT, days_left, landing_cta, merge_content
from app.web.templating import FrontendManifestError, WebRenderer


def _json_script(html: str, island: str) -> dict[str, Any]:
    pattern = rf'<script type="application/json"[^>]*data-island-props="{island}"[^>]*>(.*?)</script>'
    match = re.search(pattern, html, re.S)
    assert match, f"Нет JSON-острова {island}"
    data = json.loads(match.group(1).replace("\\u003c", "<").replace("\\u003e", ">").replace("\\u0026", "&"))
    assert isinstance(data, dict)
    return data


def test_asset_url_reads_vite_manifest(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    manifest = fixture.renderer.manifest
    assert manifest.asset_url("landing") == "/assets/landing-abc.js"
    assert manifest.asset_url("landing", "style") == "/assets/landing-abc.css"
    assert manifest.asset_url("pwa") == "/assets/pwa-abc.js"
    assert manifest.asset_url("src/entries/test.ts") == "/assets/test-abc.js"
    tags = str(manifest.tags("landing"))
    assert '<script type="module" src="/assets/landing-abc.js"></script>' in tags
    assert '<link rel="stylesheet" href="/assets/main-abc.css">' in tags
    assert '<link rel="modulepreload" href="/assets/mount-abc.js">' in tags


def test_asset_url_fails_loudly_without_manifest_or_entry(tmp_path: Path) -> None:
    renderer = WebRenderer(tmp_path / "missing")
    with pytest.raises(FrontendManifestError):
        renderer.manifest.asset_url("landing")
    fixture = make_fixture(tmp_path)
    with pytest.raises(FrontendManifestError):
        fixture.renderer.manifest.asset_url("unknown-entry")


def test_autoescape_and_json_script_escape(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    content = merge_content({"about": {"title": "</script><script>alert(1)</script>", "text": "Текст", "points": []}})
    client = make_client(fixture, site=SiteDataResult(data={"season": None, "content": content}))
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "</script><script>alert(1)</script>" not in html
    props = _json_script(html, "landing")
    assert props["content"]["about"]["title"] == "</script><script>alert(1)</script>"
    raw_script = re.search(r'id="island-props-landing"[^>]*>(.*?)</script>', html, re.S)
    assert raw_script is not None
    assert "\\u003c/script\\u003e" in raw_script.group(1)


def test_landing_renders_defaults_without_season(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    client = make_client(fixture)
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "charset=utf-8" in response.headers["content-type"].lower()
    html = response.text
    assert '<html lang="ru" class="landing">' in html
    assert "<title>Школа Актива 2026</title>" in html
    assert "Анкета скоро откроется" in html
    assert "Зарегистрироваться" in html
    assert "Как подать заявку?" in html
    assert html.count("<h1") == 1
    assert "Анкета, домашнее задание и собеседование." in html
    assert "Как попасть" in html
    assert 'rel="canonical" href="https://sha.example/"' in html
    assert 'property="og:title" content="Школа Актива 2026"' in html
    assert 'property="og:image" content="https://sha.example/brand/og.jpg"' in html
    assert 'name="twitter:card" content="summary_large_image"' in html
    assert '"@type":"Organization"' in html or '"@type": "Organization"' in html
    assert '"@type":"FAQPage"' in html or '"@type": "FAQPage"' in html
    assert 'href="/assets/landing-abc.css"' in html
    assert 'src="/assets/landing-abc.js"' in html
    assert "fonts.googleapis.com" not in html
    assert "X-Robots-Tag" not in response.headers
    props = _json_script(html, "landing")
    assert props["year"] == 2026
    assert props["stages"] == []
    assert props["user"] is None
    assert props["content"]["faq"]["items"] == DEFAULT_CONTENT["faq"]["items"]


def test_landing_renders_filled_content_and_open_stage(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    content = merge_content(
        {
            "hero": {"tagline": "Своя строка первого экрана"},
            "about": {"title": "О школе", "text": "Первый абзац.\n\nВторой абзац.", "points": ["Тезис"]},
            "program": {"title": "Программа", "items": [{"title": "Медиа", "text": "Снимаем кино"}]},
            "people": {
                "title": "Команда",
                "items": [
                    {"name": "Аня", "role": "Медиа", "photos": [{"id": "cabcdefghijklmnopqrstuvw", "alt": "Аня"}]}
                ],
            },
            "history": {
                "title": "История",
                "items": [{"year": "2025", "title": "Событие", "text": "Было", "photo": None}],
            },
            "venue": {
                "title": "Место",
                "place": "Лесное озеро",
                "dates": "27–29 ноября",
                "text": "Приезжайте",
                "photos": [],
            },
            "faq": {"title": "Вопросы", "items": [{"question": "Свой вопрос?", "answer": "Свой ответ."}]},
            "contacts": {
                "telegram": "https://t.me/schoolofactivity",
                "vk": "https://vk.ru/schoolofactivity",
                "email": "",
            },
        }
    )
    season = {
        "id": "season-1",
        "slug": "2026",
        "title": "Школа Актива 2026",
        "year": 2026,
        "stages": [
            {
                "id": "st-1",
                "kind": "APPLICATION",
                "title": "Анкета",
                "order": 1,
                "opensAt": "2026-10-01T09:00:00.000Z",
                "closesAt": "2027-01-15T20:59:00.000Z",
                "state": "open",
            },
            {
                "id": "st-2",
                "kind": "HOMEWORK",
                "title": "Домашнее задание",
                "order": 2,
                "opensAt": None,
                "closesAt": None,
                "state": "open",
            },
            {
                "id": "st-3",
                "kind": "INTERVIEW",
                "title": "Собеседование",
                "order": 3,
                "opensAt": None,
                "closesAt": None,
                "state": "upcoming",
            },
        ],
    }
    client = make_client(fixture, site=SiteDataResult(data={"season": season, "content": content}))
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert "О школе" in html
    assert "Первый абзац." in html
    assert "Тезис" in html
    assert "Снимаем кино" in html
    assert "Команда" in html
    assert "/media/site/cabcdefghijklmnopqrstuvw/960.webp" in html
    assert "Событие" in html
    assert "Лесное озеро" in html
    assert "Свой вопрос?" in html
    assert "Анкета открыта до 15 января" in html
    assert "Подать заявку" in html
    assert "Собеседование" in html
    assert html.count('class="stage-card') == 2  # HOMEWORK не показывается отдельной карточкой
    assert ">Домашнее задание</h3>" not in html
    assert 'id="istoriya"' in html
    props = _json_script(html, "landing")
    assert props["year"] == 2026
    assert len(props["stages"]) == 3
    assert props["content"]["hero"]["tagline"] == "Своя строка первого экрана"


def test_landing_hides_empty_sections(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    content = merge_content(
        {
            "faq": {"title": "Вопросы", "items": []},
            "program": {"title": "Программа", "items": []},
            "people": {"title": "Люди", "items": []},
            "history": {"title": "История", "items": []},
            "venue": {"title": "Место", "place": "", "dates": "", "text": "", "photos": []},
            "about": {"title": "О школе", "text": "", "points": []},
        }
    )
    client = make_client(fixture, site=SiteDataResult(data={"season": None, "content": content}))
    html = client.get("/").text
    for marker in ('id="o-shkole"', 'id="programma"', 'id="lyudi"', 'id="istoriya"', 'id="mesto"', 'id="voprosy"'):
        assert marker not in html


def test_landing_uses_session_user_but_guest_on_session_error(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    staff = make_user(is_staff=True, permissions=["applications.review"])
    html = make_client(fixture, landing_user=staff).get("/").text
    assert "Кабинет организатора" in html
    newcomer = make_user(needs_profile=True)
    html = make_client(fixture, landing_user=newcomer).get("/").text
    assert "Зарегистрироваться" in html
    assert 'href="/cabinet/welcome"' in html


def test_landing_returns_503_with_generic_message_on_site_error(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    client = make_client(fixture, site=SiteDataResult(error=True))
    response = client.get("/")
    assert response.status_code == 503
    assert "text/html" in response.headers["content-type"]
    assert "Не получилось загрузить сайт" in response.text
    assert "Traceback" not in response.text
    assert "X-Robots-Tag" not in response.headers


def test_test_page_redirects_without_session_and_with_temp_password(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    client = make_client(fixture, test_user=None)
    response = client.get("/test", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert response.headers["location"] == "/login?from=%2Ftest"

    temp = make_user(must_change_password=True)
    response = make_client(fixture, test_user=temp).get("/test", follow_redirects=False)
    assert response.status_code in (302, 303)
    assert response.headers["location"] == "/password"


def test_test_page_renders_island_and_props_without_answers(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    candidate = make_user(needs_profile=True)
    client = make_client(fixture, test_user=candidate)
    response = client.get("/test")
    assert response.status_code == 200
    html = response.text
    assert "<title>Тест про ША — Школа Актива</title>" in html
    assert "Загружаем тест…" in html
    assert 'href="/tg"' in html
    assert 'src="/assets/test-abc.js"' in html
    assert "X-Robots-Tag" not in response.headers
    props = _json_script(html, "test")
    user = props["user"]
    assert isinstance(user, dict)
    assert user["id"] == "user-1"
    assert user["needsProfile"] is True
    assert "questions" not in props
    assert "correct" not in json.dumps(props)
    assert "Вариант" not in html


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/cabinet", True),
        ("/cabinet/application", True),
        ("/staff", True),
        ("/staff/decisions", True),
        ("/login", True),
        ("/invite/abc", True),
        ("/tg", True),
        ("/", False),
        ("/test", False),
        ("/login-help", False),
    ],
)
def test_private_paths_get_noindex(path: str, expected: bool) -> None:
    assert is_private_path(path) is expected
    app = FastAPI()
    app.add_middleware(PrivateNoindexMiddleware)

    @app.get("/{full_path:path}")
    def any_path(full_path: str) -> dict[str, str]:
        return {"path": full_path}

    response = TestClient(app).get(path)
    if expected:
        assert response.headers.get("X-Robots-Tag") == "noindex"
    else:
        assert "X-Robots-Tag" not in response.headers


def test_landing_cta_contract_cases() -> None:
    def fmt(value: str, pattern: str) -> str:
        del pattern
        return value[5:10]

    open_stage = [
        {
            "id": "a",
            "kind": "APPLICATION",
            "title": "Анкета",
            "opensAt": "2026-11-01T09:00:00Z",
            "closesAt": "2026-11-15T20:59:00Z",
            "state": "open",
        }
    ]
    assert landing_cta(open_stage, None, fmt) == {
        "label": "Подать заявку",
        "to": "/login",
        "status": "Анкета открыта до 11-15",
        "live": True,
    }
    upcoming = [{**open_stage[0], "state": "upcoming"}]
    assert landing_cta(upcoming, None, fmt)["status"] == "Анкета откроется 11-01"
    not_opened = [{**open_stage[0], "state": "upcoming", "opensAt": None}]
    assert landing_cta(not_opened, None, fmt)["status"] == "Анкета скоро откроется"
    closed = [{**open_stage[0], "state": "closed"}]
    assert landing_cta(closed, None, fmt)["label"] == "Войти в кабинет"
    assert landing_cta(open_stage, {"isStaff": False}, fmt)["to"] == "/cabinet"
    assert landing_cta(open_stage, {"isStaff": True}, fmt)["to"] == "/staff"
    assert landing_cta(open_stage, {"isStaff": False, "needsProfile": True}, fmt)["to"] == "/cabinet/welcome"
    assert landing_cta([], None, fmt)["status"] == "Анкета скоро откроется"


def test_days_left_plurals_and_moscow_day() -> None:
    closes = "2026-10-15T20:59:00Z"
    from datetime import UTC, datetime

    assert days_left(closes, datetime(2026, 10, 14, 9, tzinfo=UTC)) == "остался 1 день"
    assert days_left(closes, datetime(2026, 10, 13, 9, tzinfo=UTC)) == "осталось 2 дня"
    assert days_left(closes, datetime(2026, 10, 10, 9, tzinfo=UTC)) == "осталось 5 дней"
    assert days_left(closes, datetime(2026, 10, 14, 21, 30, tzinfo=UTC)) == "последний день"
    assert days_left(closes, datetime(2026, 10, 15, 21, 0, tzinfo=UTC)) is None
    assert days_left(None) is None


def test_merge_content_keeps_defaults_for_broken_sections() -> None:
    merged = merge_content({"hero": {"tagline": "Своё"}, "faq": {"title": 1}, "contacts": {"telegram": "javascript:x"}})
    assert merged["hero"]["tagline"] == "Своё"
    assert merged["faq"] == DEFAULT_CONTENT["faq"]
    assert merged["contacts"] == DEFAULT_CONTENT["contacts"]


def test_staff_layout_template_renders_chrome(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    html = fixture.renderer.render_string(
        "layouts/staff.html.j2",
        {
            "html_class": "",
            "title": "Кабинет",
            "description": "Кабинет организатора",
            "app_config": {
                "appUrl": "https://sha.example",
                "telegramBotUsername": "",
                "vapidPublicKey": "",
                "demo": False,
                "pwaDev": False,
            },
        },
    )
    assert 'data-island-root="AppHeader"' in html
    assert 'data-island-root="StaffNav"' in html
    assert 'src="/assets/shared-abc.js"' in html
    assert 'href="/assets/main-abc.css"' in html


def test_include_web_requires_manifest(tmp_path: Path) -> None:
    from app.web import include_web

    app = FastAPI()
    with pytest.raises(FrontendManifestError):
        include_web(app, dist_dir=tmp_path / "missing")

    fixture = make_fixture(tmp_path)
    include_web(
        app,
        dist_dir=fixture.dist,
        public_dir=fixture.public,
        legacy_dir=fixture.legacy,
        require_manifest=True,
    )
    config = PageConfig("https://sha.example", "", "", False, False)
    app.dependency_overrides[page_config] = lambda: config
    app.dependency_overrides[get_site_data] = lambda: SiteDataResult(data={"season": None, "content": {}})
    app.dependency_overrides[get_landing_user] = lambda: None
    app.dependency_overrides[get_test_user] = lambda: None
    response = TestClient(app).get("/")
    assert response.status_code == 200
