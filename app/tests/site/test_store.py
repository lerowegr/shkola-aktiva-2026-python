from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.site.content import DEFAULT_CONTENT, PhotoRef
from app.domain.site.store import images_meta, load_site_content, save_site_content
from app.models import SiteContents, SiteImages, Users, Userstatus


def make_user(db: Session) -> Users:
    values: dict[str, Any] = {
        "id": new_cuid(),
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_season(db: Session) -> str:
    from app.models import Seasons

    season = Seasons(
        id=new_cuid(),
        slug=f"s-{new_cuid()[-6:]}",
        title="Сезон",
        year=2026,
        isCurrent=True,
        updatedAt=utcnow(),
    )
    db.add(season)
    db.flush()
    return season.id


def test_load_defaults_save_and_changed_sections(db: Session) -> None:
    season_id = make_season(db)
    user = make_user(db)
    assert load_site_content(db, season_id) == DEFAULT_CONTENT

    content = deepcopy(DEFAULT_CONTENT)
    content.venue.dates = "июль"
    result = save_site_content(db, season_id, content, user.id)
    assert result.ok
    assert result.changed == ["venue"]
    assert result.removed_images == 0
    assert load_site_content(db, season_id).venue.dates == "июль"

    again = save_site_content(db, season_id, content, user.id)
    assert again.ok
    assert again.changed == []
    assert again.removed_images == 0


def test_unknown_photo_rejected_without_changes(db: Session) -> None:
    season_id = make_season(db)
    user = make_user(db)
    content = deepcopy(DEFAULT_CONTENT)
    content.venue.photos = [PhotoRef(id="cabcdefghijklmnopqrstuvw", alt="")]
    result = save_site_content(db, season_id, content, user.id)
    assert not result.ok
    assert result.message == "Фото не найдено — загрузите его заново."
    assert load_site_content(db, season_id) == DEFAULT_CONTENT
    assert db.execute(select(SiteContents)).scalar_one_or_none() is None


def test_orphan_cleanup_keeps_used_and_fresh(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    season_id = make_season(db)
    user = make_user(db)

    def add_image(created_at: datetime, with_file: bool = False) -> SiteImages:
        storage_key = new_cuid().replace("c", "a", 1)
        if with_file:
            from app.domain.site.images import image_file

            image_file(storage_key, 480).parent.mkdir(parents=True, exist_ok=True)
            image_file(storage_key, 480).write_bytes(b"webp")
        row = SiteImages(
            id=new_cuid(),
            seasonId=season_id,
            storageKey=storage_key,
            width=10,
            height=10,
            bytes=1,
            createdAt=created_at,
        )
        db.add(row)
        db.flush()
        return row

    now = datetime(2026, 10, 2, 12, 0)
    used = add_image(datetime(2026, 10, 1, 12, 0))
    old = add_image(datetime(2026, 10, 1, 12, 0), with_file=True)
    fresh = add_image(datetime(2026, 10, 2, 11, 30))

    content = deepcopy(DEFAULT_CONTENT)
    content.venue.photos = [PhotoRef(id=used.id, alt="Корпус")]
    result = save_site_content(db, season_id, content, user.id, now=now)
    assert result.ok
    assert result.changed == ["venue"]
    assert result.removed_images == 1

    left = sorted(db.execute(select(SiteImages.id)).scalars().all())
    assert left == sorted([used.id, fresh.id])
    from app.domain.site.images import image_file

    assert not image_file(old.storageKey, 480).exists()


def test_images_meta(db: Session) -> None:
    season_id = make_season(db)
    row = SiteImages(
        id=new_cuid(),
        seasonId=season_id,
        storageKey="a" * 32,
        width=1200,
        height=800,
        bytes=100,
        createdAt=utcnow(),
    )
    db.add(row)
    db.flush()
    meta = images_meta(db, season_id)
    assert meta[row.id] == {"width": 1200, "height": 800}
    assert images_meta(db, season_id, [row.id]) == meta
    assert images_meta(db, season_id, ["other"]) == {}
    db.execute(delete(SiteImages).where(SiteImages.id == row.id))


def test_now_grace_boundary(db: Session) -> None:
    season_id = make_season(db)
    user = make_user(db)
    now = datetime(2026, 10, 2, 12, 0)
    exact = SiteImages(
        id=new_cuid(),
        seasonId=season_id,
        storageKey="b" * 32,
        width=1,
        height=1,
        bytes=1,
        createdAt=now - timedelta(hours=1),
    )
    db.add(exact)
    db.flush()
    result = save_site_content(db, season_id, deepcopy(DEFAULT_CONTENT), user.id, now=now)
    assert result.removed_images == 0
    assert db.get(SiteImages, exact.id) is not None
