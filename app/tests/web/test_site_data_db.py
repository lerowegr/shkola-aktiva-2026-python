from __future__ import annotations

import os

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import Seasons, SiteContents, Stagekind, Stagemode, Stages
from app.web.site_data import DEFAULT_CONTENT, build_landing_context, load_site_data

requires_db = pytest.mark.skipif(
    not (os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")),
    reason="нужна PostgreSQL (DATABASE_URL/TEST_DATABASE_URL)",
)


@requires_db
def test_load_site_data_empty_database_returns_defaults(db: Session) -> None:
    data = load_site_data(db)
    assert data["season"] is None
    assert data["content"] == DEFAULT_CONTENT


@requires_db
def test_load_site_data_merges_stored_content_and_computes_stage_state(db: Session) -> None:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(
        id=new_cuid(),
        slug=f"t-{new_cuid()[:8]}",
        title="Тест",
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
            mode=Stagemode.OPEN,
            updatedAt=utcnow(),
        )
    )
    db.add(
        SiteContents(
            id=new_cuid(),
            seasonId=season.id,
            data={
                "hero": {"tagline": "Своя строка из базы"},
                "faq": {"title": "Вопросы", "items": [{"question": "Q?", "answer": "A."}]},
            },
            updatedAt=utcnow(),
        )
    )
    db.flush()

    data = load_site_data(db)
    assert data["season"] is not None
    season_data = data["season"]
    assert isinstance(season_data, dict)
    assert season_data["year"] == 2026
    assert season_data["stages"][0]["state"] == "open"
    content = data["content"]
    assert content["hero"]["tagline"] == "Своя строка из базы"
    assert content["faq"]["items"] == [{"question": "Q?", "answer": "A."}]
    assert content["selection"] == DEFAULT_CONTENT["selection"]
    assert content["program"] == DEFAULT_CONTENT["program"]

    context = build_landing_context(
        data,
        None,
        app_url="https://sha.example/",
        app_config={"appUrl": "https://sha.example"},
    )
    assert context["title_full"] == "Школа Актива 2026"
    assert context["cta"]["label"] == "Подать заявку"
    assert context["cta"]["status"] == "Анкета открыта"
    assert context["cta"]["live"] is True
    assert context["landing_props"]["year"] == 2026
    assert context["landing_props"]["content"]["hero"]["tagline"] == "Своя строка из базы"
