"""Загруженные файлы — домашние задания в PDF.

Лежат в UPLOADS_DIR (по умолчанию ./uploads), а не в public/: это личные
работы, и раздаёт их только обработчик с проверкой прав. Имя на диске —
случайное: по нему нельзя ни угадать чужой файл, ни подсунуть путь вида
../../etc. Настоящее имя хранится в базе и отдаётся заголовком.

Тип проверяем по содержимому, а не по расширению: PDF начинается с
«%PDF-». Переименованный exe с расширением .pdf сюда не пройдёт.
"""

from __future__ import annotations

import contextlib
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.paths import uploads_dir
from app.models import Uploads

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

EMPTY = "Файл пустой."
TOO_BIG = "Файл больше 20 МБ. Сожмите PDF или уберите лишние картинки."
NOT_PDF = "Нужен файл PDF. Сохраните работу в PDF и загрузите ещё раз."


def is_pdf(data: bytes) -> bool:
    return len(data) >= 5 and data[:5] == b"%PDF-"


def clean_filename(raw: str) -> str:
    """Имя для показа: без путей и управляющих символов, не длиннее 120 знаков."""
    base = re.split(r"[\\/]", raw)[-1] or ""
    cleaned = re.sub(r'[\x00-\x1f\x7f"]', "", base).strip()[-120:]
    named = cleaned or "работа.pdf"
    return named if re.search(r"\.pdf$", named, re.IGNORECASE) else f"{named}.pdf"


def safe_path(base: Path, name: str) -> Path | None:
    """Путь внутри base. Абсолютные пути, ../, \\ и NUL снаружи — None."""
    if not name or "\x00" in name or "\\" in name:
        return None
    try:
        root = base.resolve()
        candidate = Path(name)
        target = (candidate if candidate.is_absolute() else root / candidate).resolve()
    except (OSError, ValueError):
        return None
    if target == root or not target.is_relative_to(root):
        return None
    return target


def upload_path(storage_key: str) -> Path | None:
    return safe_path(uploads_dir(), storage_key)


safe_upload_path = safe_path


@dataclass(frozen=True)
class SaveResult:
    ok: bool
    upload_id: str = ""
    message: str | None = None


@dataclass(frozen=True)
class UploadedFile:
    upload: Uploads
    data: bytes


def save_pdf(session: Session, user_id: str, filename: str, data: bytes) -> SaveResult:
    if len(data) == 0:
        return SaveResult(ok=False, message=EMPTY)
    if len(data) > MAX_UPLOAD_BYTES:
        return SaveResult(ok=False, message=TOO_BIG)
    if not is_pdf(data):
        return SaveResult(ok=False, message=NOT_PDF)

    storage_key = f"{secrets.token_hex(16)}.pdf"
    target = upload_path(storage_key)
    if target is None:
        return SaveResult(ok=False, message=NOT_PDF)

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except Exception:
        target.unlink(missing_ok=True)
        raise

    upload_id = new_cuid()
    row = Uploads(
        id=upload_id,
        userId=user_id,
        filename=clean_filename(filename),
        mime="application/pdf",
        size=len(data),
        storageKey=storage_key,
    )
    try:
        session.add(row)
        session.commit()
    except Exception:
        session.rollback()
        target.unlink(missing_ok=True)
        raise
    return SaveResult(ok=True, upload_id=upload_id)


def read_upload(session: Session, upload_id: str) -> UploadedFile | None:
    upload = session.get(Uploads, upload_id)
    if upload is None:
        return None
    target = upload_path(upload.storageKey)
    if target is None:
        return None
    try:
        return UploadedFile(upload=upload, data=target.read_bytes())
    except OSError:
        return None


def remove_upload(session: Session, upload_id: str) -> None:
    upload = session.get(Uploads, upload_id)
    if upload is None:
        return
    target = upload_path(upload.storageKey)
    try:
        session.delete(upload)
        session.commit()
    except Exception:
        session.rollback()
        return
    if target is not None:
        with contextlib.suppress(OSError):
            target.unlink(missing_ok=True)
