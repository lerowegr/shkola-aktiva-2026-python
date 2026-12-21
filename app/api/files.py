"""Отдача загруженных файлов — домашних заданий.

Только владельцу и организаторам, которые проверяют работы. Отдаём с
заголовками, которые не дают браузеру угадывать тип и кешировать чужую
работу на общем компьютере.
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import require_user
from app.db.session import get_db
from app.domain.files.uploads import read_upload
from app.domain.permissions import can_any
from app.domain.users.actor import CurrentUser
from app.models import Uploads

router = APIRouter()


@router.get("/api/files/{id}")
def file_get(
    id: str,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> Response:
    meta = session.get(Uploads, id)
    allowed = meta is not None and (
        meta.userId == user.id or can_any(user, ["applications.review", "applications.view_all"])
    )
    if not allowed:
        raise HTTPException(status_code=404, detail="Файл не найден.")

    file = read_upload(session, id)
    if file is None:
        raise HTTPException(status_code=404, detail="Файл не найден.")

    encoded_name = quote(file.upload.filename, safe="-_.!~*'()")
    headers = {
        "Content-Type": file.upload.mime,
        "Content-Length": str(len(file.data)),
        "Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return Response(content=file.data, headers=headers)
