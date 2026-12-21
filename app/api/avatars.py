"""Публичная раздача аватарок по случайному ключу."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.files.avatars import is_valid_avatar_key, read_avatar_file
from app.models import Users

router = APIRouter()


@router.get("/api/avatars/{key}")
def avatar_get(
    key: str,
    session: Annotated[Session, Depends(get_db)],
) -> Response:
    if not is_valid_avatar_key(key):
        raise HTTPException(status_code=404, detail="Нет такой аватарки.")
    owner = session.execute(select(Users.id).where(Users.avatarKey == key)).scalar_one_or_none()
    if owner is None:
        raise HTTPException(status_code=404, detail="Нет такой аватарки.")
    data = read_avatar_file(key)
    if data is None:
        raise HTTPException(status_code=404, detail="Нет такой аватарки.")
    return Response(
        content=data,
        headers={
            "Content-Type": "image/webp",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
