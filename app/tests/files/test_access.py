import io
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.api.avatars import router as avatars_router
from app.api.files import router as files_router
from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.files.avatars import process_avatar
from app.domain.files.uploads import save_pdf
from app.domain.site.images import process_image
from app.main import create_app
from app.models import Roles, Seasons, SiteImages, UserRoles, Users, Userstatus
from app.web.public_routes import router as public_router

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"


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


def give_permissions(db: Session, user: Users, *permissions: str) -> None:
    role = Roles(
        id=new_cuid(),
        name=f"role-{new_cuid()[-6:]}",
        slug=f"role-{new_cuid()[-8:]}",
        isSystem=False,
        priority=0,
        permissions=list(permissions),
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    db.flush()


def client_for(db: Session, *routers: APIRouter) -> TestClient:
    app = create_app()
    for router in routers:
        app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def login(client: TestClient, db: Session, user: Users) -> None:
    token = start_session(db, user.id, Response(), secure=False)
    client.cookies.set(COOKIE, token)


def image_bytes(size: tuple[int, int] = (800, 600)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (20, 80, 200)).save(buffer, "PNG")
    return buffer.getvalue()


def test_file_download_access_and_headers(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    owner = make_user(db)
    reviewer = make_user(db)
    viewer = make_user(db)
    stranger = make_user(db)
    give_permissions(db, reviewer, "applications.review")
    give_permissions(db, viewer, "applications.view_all")
    saved = save_pdf(db, owner.id, "ДЗ_Смирнова.pdf", PDF)
    assert saved.ok

    owner_client = client_for(db, files_router)
    login(owner_client, db, owner)
    response = owner_client.get(f"/api/files/{saved.upload_id}")
    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-length"] == str(len(PDF))
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"
    encoded_name = quote("ДЗ_Смирнова.pdf", safe="-_.!~*'()")
    assert response.headers["content-disposition"] == f"inline; filename*=UTF-8''{encoded_name}"

    for user in (reviewer, viewer):
        client = client_for(db, files_router)
        login(client, db, user)
        assert client.get(f"/api/files/{saved.upload_id}").status_code == 200

    stranger_client = client_for(db, files_router)
    login(stranger_client, db, stranger)
    denied = stranger_client.get(f"/api/files/{saved.upload_id}")
    assert denied.status_code == 404
    assert denied.json() == {"statusCode": 404, "statusMessage": "Файл не найден."}
    assert stranger_client.get("/api/files/unknown").status_code == 404

    anonymous = client_for(db, files_router)
    unauth = anonymous.get(f"/api/files/{saved.upload_id}")
    assert unauth.status_code == 401
    assert unauth.json() == {"statusCode": 401, "statusMessage": "Нужно войти."}


def test_avatar_route(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    result = process_avatar(image_bytes((400, 300)))
    assert result.ok
    owner = make_user(db, avatarKey=result.storage_key)
    client = client_for(db, avatars_router)

    response = client.get(f"/api/avatars/{owner.avatarKey}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.content.startswith(b"RIFF")

    for bad in ("ABC", "0" * 32):
        missing = client.get(f"/api/avatars/{bad}")
        assert missing.status_code == 404
        assert missing.json() == {"statusCode": 404, "statusMessage": "Нет такой аватарки."}
    assert client.get("/api/avatars/../" + "0" * 32).status_code == 404

    (tmp_path / "avatars" / f"{result.storage_key}.webp").unlink()
    gone = client.get(f"/api/avatars/{result.storage_key}")
    assert gone.status_code == 404


def test_media_site_route(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    processed = process_image(image_bytes())
    assert processed.ok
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
    image_id = "c" + "a" * 23
    db.add(
        SiteImages(
            id=image_id,
            seasonId=season.id,
            storageKey=processed.storage_key,
            width=processed.width,
            height=processed.height,
            bytes=processed.bytes,
            createdAt=utcnow(),
        )
    )
    db.flush()
    client = client_for(db, public_router)

    response = client.get(f"/media/site/{image_id}/480.webp")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content.startswith(b"RIFF")

    for path in (
        f"/media/site/{image_id}/master.webp",
        f"/media/site/{image_id}/1000.webp",
        f"/media/site/{image_id}/480.png",
        "/media/site/short/480.webp",
        "/media/site/c" + "b" * 23 + "/480.webp",
    ):
        missing = client.get(path)
        assert missing.status_code == 404
        assert missing.json() == {"statusCode": 404, "statusMessage": "Фото не найдено."}
