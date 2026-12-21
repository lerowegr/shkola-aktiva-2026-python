"""Админка сайта: тексты лендинга и загрузка фото."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.actions import ActionPayload, action
from app.api.deps import current_user, require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.permissions import can
from app.domain.site.content import (
    DEFAULT_CONTENT,
    SECTION_LABELS,
    SiteContent,
    content_dict,
)
from app.domain.site.images import (
    MAX_IMAGE_BYTES,
    TOO_BIG,
    delete_image_files,
    process_image,
)
from app.domain.site.store import (
    images_meta,
    load_site_content,
    save_site_content,
)
from app.domain.users.actor import CurrentUser
from app.models import SiteImages

router = APIRouter()

IMAGE_UPLOAD_FORBIDDEN = "Загружать фото сайта может только тот, кто правит тексты сайта."


@router.get("/api/admin/site")
def site_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("content.manage"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    content = load_site_content(session, season_id)
    images = images_meta(session, season_id)
    return JSONResponse(
        json_ready(
            {
                "content": content_dict(content),
                "defaults": content_dict(DEFAULT_CONTENT),
                "images": images,
            }
        )
    )


@router.post("/api/admin/site/save")
def site_save(
    payload: Annotated[ActionPayload[SiteContent], Depends(action(SiteContent))],
    actor: Annotated[CurrentUser, Depends(require_permission("content.manage"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = save_site_content(
        payload.session,
        season_id,
        payload.body,
        actor.id,
    )
    if not result.ok:
        return {"ok": False, "message": result.message or "Не получилось сохранить тексты."}
    if not result.changed:
        return {"ok": True, "message": "Изменений нет."}

    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="content.update",
        entity_type="site",
        meta={
            "sections": result.changed,
            "label": ", ".join(SECTION_LABELS[key] for key in result.changed),
            "removedImages": result.removed_images,
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Сохранено. Сайт уже обновился."}


@router.post("/api/admin/site/images")
async def site_image_upload(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> JSONResponse:
    """Multipart-загрузка фото сайта мимо обёртки действия."""
    actor = current_user(request, session)
    if actor is None or actor.must_change_password or not can(actor, "content.manage"):
        return JSONResponse({"ok": False, "message": IMAGE_UPLOAD_FORBIDDEN}, status_code=403)

    raw_length = request.headers.get("content-length")
    try:
        length = int(raw_length) if raw_length else 0
    except ValueError:
        length = 0
    # Отказываем до чтения тела: не тянуть в память лишние мегабайты.
    if length > MAX_IMAGE_BYTES + 64 * 1024:
        return JSONResponse({"ok": False, "message": TOO_BIG}, status_code=400)

    form = await request.form()
    data: bytes | None = None
    for key, value in form.multi_items():
        if key != "file" or not isinstance(value, UploadFile):
            continue
        candidate = await value.read()
        if candidate:
            data = candidate
            break
    if data is None:
        return JSONResponse({"ok": False, "message": "Выберите фото."})

    result = await run_in_threadpool(process_image, data)
    if not result.ok:
        status = 400 if result.message == TOO_BIG else 200
        return JSONResponse({"ok": False, "message": result.message}, status_code=status)

    try:
        season_id = require_current_season_id(session)
    except Exception:
        delete_image_files(result.storage_key)
        raise

    image = SiteImages(
        id=new_cuid(),
        seasonId=season_id,
        storageKey=result.storage_key,
        width=result.width,
        height=result.height,
        bytes=result.bytes,
        createdById=actor.id,
        createdAt=utcnow(),
    )
    session.add(image)
    try:
        session.flush()
        audit(
            request,
            session,
            actor_id=actor.id,
            action="content.image_upload",
            entity_type="site_image",
            entity_id=image.id,
            meta={"width": image.width, "height": image.height},
            trusted=get_settings().trusted_proxy_list,
        )
        session.commit()
    except Exception:
        session.rollback()
        delete_image_files(result.storage_key)
        raise

    return JSONResponse(
        {
            "ok": True,
            "image": {"id": image.id, "width": image.width, "height": image.height},
        }
    )
