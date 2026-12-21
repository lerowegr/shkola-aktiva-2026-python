import io
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.api.admin.site import router as site_router
from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.site.content import DEFAULT_CONTENT
from app.domain.site.images import HEIC, MAX_IMAGE_BYTES, TOO_BIG, image_file
from app.main import create_app
from app.models import AuditLogs, Roles, Seasons, SiteContents, SiteImages, UserRoles, Users, Userstatus

FORBIDDEN_PHOTO = "Загружать фото сайта может только тот, кто правит тексты сайта."


def make_user(db: Session, **fields: Any) -> Users:
    values: dict[str, Any] = {
        "id": new_cuid(),
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(fields)
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_season(db: Session) -> Seasons:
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
    return season


def make_content_manager(db: Session) -> Users:
    user = make_user(db)
    role = Roles(
        id=new_cuid(),
        name=f"content-{new_cuid()[-6:]}",
        slug=f"content-{new_cuid()[-8:]}",
        isSystem=False,
        priority=0,
        permissions=["content.manage"],
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    db.flush()
    return user


def client_for(db: Session, user: Users | None = None) -> TestClient:
    app = create_app()
    app.include_router(site_router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    if user is not None:
        token = start_session(db, user.id, Response(), secure=False)
        client.cookies.set(COOKIE, token)
    return client


def png_bytes(size: tuple[int, int] = (800, 600)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (20, 80, 200)).save(buffer, "PNG")
    return buffer.getvalue()


def test_site_get_permissions_and_payload(db: Session) -> None:
    season = make_season(db)
    manager = make_content_manager(db)
    db.add(
        SiteImages(
            id=new_cuid(),
            seasonId=season.id,
            storageKey="a" * 32,
            width=1200,
            height=800,
            bytes=100,
            createdAt=utcnow(),
        )
    )
    db.flush()

    anonymous = client_for(db)
    denied = anonymous.get("/api/admin/site")
    assert denied.status_code == 403
    assert denied.json() == {"statusCode": 403, "statusMessage": "Нужно войти."}

    plain = make_user(db)
    denied = client_for(db, plain).get("/api/admin/site")
    assert denied.status_code == 403
    assert denied.json()["statusMessage"] == "Недостаточно прав для этого действия."

    response = client_for(db, manager).get("/api/admin/site")
    assert response.status_code == 200
    payload = response.json()
    assert payload["content"] == DEFAULT_CONTENT.model_dump()
    assert payload["defaults"] == DEFAULT_CONTENT.model_dump()
    assert len(payload["images"]) == 1
    image_meta = next(iter(payload["images"].values()))
    assert image_meta == {"width": 1200, "height": 800}


def test_site_save_validation_audit_and_no_changes(db: Session) -> None:
    season = make_season(db)
    manager = make_content_manager(db)
    client = client_for(db, manager)

    invalid = deepcopy(DEFAULT_CONTENT.model_dump())
    invalid["hero"]["tagline"] = "а" * 161
    response = client.post("/api/admin/site/save", json=invalid)
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["message"] == "Слишком длинно: до 160 знаков."

    missing_photo = deepcopy(DEFAULT_CONTENT.model_dump())
    missing_photo["venue"]["photos"] = [{"id": "cabcdefghijklmnopqrstuvw", "alt": ""}]
    response = client.post("/api/admin/site/save", json=missing_photo)
    assert response.status_code == 200
    assert response.json() == {"ok": False, "message": "Фото не найдено — загрузите его заново."}

    payload = deepcopy(DEFAULT_CONTENT.model_dump())
    payload["venue"]["dates"] = "июль"
    payload["hero"]["unknown"] = "игнорируется"
    response = client.post("/api/admin/site/save", json=payload)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "message": "Сохранено. Сайт уже обновился."}
    saved = db.execute(select(SiteContents).where(SiteContents.seasonId == season.id)).scalar_one()
    saved_data = saved.data
    assert isinstance(saved_data, dict)
    assert saved_data["venue"]["dates"] == "июль"

    logs = db.execute(select(AuditLogs).where(AuditLogs.action == "content.update")).scalars().all()
    assert len(logs) == 1
    assert logs[0].actorId == manager.id
    assert logs[0].entityType == "site"
    assert logs[0].meta == {
        "sections": ["venue"],
        "label": "Место и даты",
        "removedImages": 0,
    }

    response = client.post("/api/admin/site/save", json=payload)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "message": "Изменений нет."}
    logs = db.execute(select(AuditLogs).where(AuditLogs.action == "content.update")).scalars().all()
    assert len(logs) == 1


def test_site_image_upload_errors_and_success(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    make_season(db)
    manager = make_content_manager(db)
    anonymous = client_for(db)
    denied = anonymous.post("/api/admin/site/images", files={"file": ("a.png", png_bytes(), "image/png")})
    assert denied.status_code == 403
    assert denied.json() == {"ok": False, "message": FORBIDDEN_PHOTO}

    client = client_for(db, manager)
    no_file = client.post("/api/admin/site/images", data={"other": "x"})
    assert no_file.status_code == 200
    assert no_file.json() == {"ok": False, "message": "Выберите фото."}

    heic = client.post(
        "/api/admin/site/images",
        files={"file": ("photo.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64, "image/heic")},
    )
    assert heic.status_code == 200
    assert heic.json() == {"ok": False, "message": HEIC}

    too_big = client.post(
        "/api/admin/site/images",
        files={"file": ("photo.png", png_bytes(), "image/png")},
        headers={"content-length": str(MAX_IMAGE_BYTES + 65 * 1024)},
    )
    assert too_big.status_code == 400
    assert too_big.json() == {"ok": False, "message": TOO_BIG}

    response = client.post("/api/admin/site/images", files={"file": ("photo.png", png_bytes(), "image/png")})
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    image = data["image"]
    assert image["width"] == 800 and image["height"] == 600
    row = db.get(SiteImages, image["id"])
    assert row is not None and row.createdById == manager.id
    for width in (480, 960, 1600, "master"):
        assert image_file(row.storageKey, width).is_file()

    logs = db.execute(select(AuditLogs).where(AuditLogs.action == "content.image_upload")).scalars().all()
    assert len(logs) == 1
    assert logs[0].entityType == "site_image"
    assert logs[0].entityId == image["id"]
    assert logs[0].meta == {"width": 800, "height": 600}
