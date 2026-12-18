"""Аватарки: квадрат 256 webp без метаданных. Только загрузка, без импорта из Telegram."""

from __future__ import annotations

import io
import secrets
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from app.core.paths import uploads_dir

AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_SIZE = 256

TOO_BIG = "Фото больше 5 МБ — выберите поменьше."
NOT_IMAGE = "Это не фото. Подойдут JPEG, PNG или WebP."


def avatars_dir() -> Path:
    return uploads_dir() / "avatars"


def avatar_file(storage_key: str) -> Path:
    return avatars_dir() / f"{storage_key}.webp"


@dataclass(frozen=True)
class AvatarResult:
    ok: bool
    storage_key: str = ""
    message: str | None = None


def process_avatar(data: bytes) -> AvatarResult:
    if len(data) > AVATAR_MAX_BYTES:
        return AvatarResult(ok=False, message=TOO_BIG)
    try:
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source)
            has_alpha = "A" in image.getbands() or image.mode == "P" and "transparency" in image.info
            image = image.convert("RGBA" if has_alpha else "RGB")
            image = ImageOps.fit(image, (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, format="WEBP", quality=82)
    except Exception:
        return AvatarResult(ok=False, message=NOT_IMAGE)

    storage_key = secrets.token_hex(16)
    avatars_dir().mkdir(parents=True, exist_ok=True)
    avatar_file(storage_key).write_bytes(buffer.getvalue())
    return AvatarResult(ok=True, storage_key=storage_key)


def delete_avatar_files(storage_key: str) -> None:
    avatar_file(storage_key).unlink(missing_ok=True)
