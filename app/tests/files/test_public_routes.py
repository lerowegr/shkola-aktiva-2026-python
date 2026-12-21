from copy import deepcopy
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.site.content import DEFAULT_CONTENT, Card, Person
from app.domain.site.store import save_site_content
from app.main import create_app
from app.models import Seasons, Stagekind, Stages
from app.web.public_routes import router as public_router


def create_app_with_routers() -> FastAPI:
    app = create_app()
    app.include_router(public_router)
    return app


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.include_router(public_router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_robots_and_sitemap() -> None:
    client = TestClient(create_app_with_routers())
    url = get_settings().app_url.removesuffix("/")

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert robots.headers["content-type"] == "text/plain; charset=utf-8"
    assert robots.text == "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            "Disallow: /cabinet",
            "Disallow: /staff",
            "Disallow: /login",
            "Disallow: /invite/",
            "Disallow: /tg",
            "Disallow: /api/",
            "",
            f"Sitemap: {url}/sitemap.xml",
            "",
        ]
    )

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap.headers["content-type"] == "application/xml; charset=utf-8"
    assert f"<loc>{url}/</loc>" in sitemap.text
    assert '<?xml version="1.0" encoding="UTF-8"?>' in sitemap.text


def test_llms_without_season(db: Session) -> None:
    client = client_for(db)
    url = get_settings().app_url.removesuffix("/")
    response = client.get("/llms.txt")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.text == f"# Школа Актива\n\nСайт: {url}/\n"


def test_llms_with_current_season_and_content(db: Session) -> None:
    season = Seasons(
        id=new_cuid(),
        slug=f"s-{new_cuid()[-6:]}",
        title="Школа Актива 2026",
        year=2026,
        isCurrent=True,
        updatedAt=utcnow(),
    )
    db.add(season)
    db.flush()
    db.add(
        Stages(
            id=new_cuid(),
            seasonId=season.id,
            kind=Stagekind.APPLICATION,
            title="Анкета",
            order=1,
            opensAt=datetime(2026, 10, 1, 9, 0),
            closesAt=datetime(2026, 10, 15, 20, 59),
            updatedAt=utcnow(),
        )
    )
    content = deepcopy(DEFAULT_CONTENT)
    content.about.text = "О школе"
    content.about.points = ["Первый пункт"]
    content.program.items = [Card(title="Лекции", text="Интересные")]
    content.people.items = [Person(name="Аня", role="Медиа", photos=[])]
    content.venue.place = "Лесное озеро"
    content.venue.dates = "27–29 ноября"
    content.venue.text = "Приезжайте"
    save_site_content(db, season.id, content, "actor")

    client = client_for(db)
    url = get_settings().app_url.removesuffix("/")
    response = client.get("/llms.txt")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    text = response.text
    assert text.startswith("# Школа Актива 2026\n\n> Анкета, домашнее задание")
    assert f"Сайт и регистрация: {url}/" in text
    assert "## Что такое Школа Актива\n\nО школе\n- Первый пункт\n" in text
    assert "## Как попасть" in text
    assert "- Анкета (с 1 октября 2026 г. по 15 октября 2026 г.):" in text
    assert "## Программа\n\n- Лекции: Интересные" in text
    assert "## Люди Школы\n\n- Аня — Медиа" in text
    assert "## Где и когда\n\nЛесное озеро, 27–29 ноября\nПриезжайте" in text
    assert "### Как подать заявку?\n\nНажми «Подать заявку»" in text
