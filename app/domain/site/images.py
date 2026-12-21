"""Фото для лендинга: проверить, уменьшить, сохранить варианты.

Фото с телефона весит 3–5 МБ — главная с десятками таких не откроется на
мобильном интернете. Поэтому храним не исходник, а webp-варианты под
ширину экрана (480, 960, 1600) и «мастер» до 2400 px — на случай, если
понадобятся другие размеры.

Декодирование заодно проверяет, что это вообще изображение. Метаданные
(EXIF, в том числе координаты съёмки) выбрасываются: фото уходит на
публичный сайт.
"""

from __future__ import annotations

import io
import secrets
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from app.core.paths import uploads_dir

MAX_IMAGE_BYTES = 15 * 1024 * 1024
IMAGE_WIDTHS: tuple[int, ...] = (480, 960, 1600)
MASTER_SIZE = 2400
MAX_IMAGE_PIXELS = 100_000_000

TOO_BIG = "Фото больше 15 МБ — уменьшите его или выберите другое."
HEIC = "Фото в формате HEIC — сохраните его как JPEG (на iPhone: Настройки → Камера → Форматы → Наиболее совместимый)."
NOT_IMAGE = "Это не фото. Подойдут JPEG, PNG или WebP."

IMAGE_ERRORS: dict[str, str] = {
    "too_big": TOO_BIG,
    "tooBig": TOO_BIG,
    "heic": HEIC,
    "not_image": NOT_IMAGE,
    "notImage": NOT_IMAGE,
}


def site_images_dir() -> Path:
    return uploads_dir() / "site"


def image_file(storage_key: str, width: int | str) -> Path:
    return site_images_dir() / f"{storage_key}-{width}.webp"


def is_heic(data: bytes) -> bool:
    """Контейнер HEIC (ISO BMFF): «ftyp» и марка HEVC-изображения."""
    if len(data) < 12:
        return False
    box = data[4:8].decode("latin1")
    brand = data[8:12].decode("latin1")
    return box == "ftyp" and brand in {"heic", "heix", "hevc", "hevx", "heim", "heis", "mif1", "msf1"}


@dataclass(frozen=True)
class ProcessResult:
    ok: bool
    storage_key: str = ""
    width: int = 0
    height: int = 0
    bytes: int = 0
    message: str | None = None


def _has_alpha(image: Image.Image) -> bool:
    if "A" in image.getbands():
        return True
    if image.mode == "P" and "transparency" in image.info:
        return True
    return image.mode in {"LA", "PA"}


def _prepare(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    has_alpha = _has_alpha(image)
    if image.mode not in {"RGB", "RGBA"}:
        image = image.convert("RGBA" if has_alpha else "RGB")
    elif has_alpha and image.mode != "RGBA":
        image = image.convert("RGBA")
    elif not has_alpha and image.mode != "RGB":
        image = image.convert("RGB")
    # Метаданные источника (EXIF, ICC, XMP) не переносим на публичный сайт.
    cleaned = image.copy()
    cleaned.info = {}
    return cleaned


def _resize_width(image: Image.Image, max_width: int) -> Image.Image:
    if image.width <= max_width:
        return image.copy()
    ratio = max_width / image.width
    height = max(1, round(image.height * ratio))
    return image.resize((max_width, height), Image.Resampling.LANCZOS)


def _resize_inside(image: Image.Image, max_width: int, max_height: int) -> Image.Image:
    ratio = min(max_width / image.width, max_height / image.height, 1.0)
    if ratio >= 1.0:
        return image.copy()
    width = max(1, round(image.width * ratio))
    height = max(1, round(image.height * ratio))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _webp_bytes(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="WEBP", quality=quality)
    return buffer.getvalue()


def _decode(data: bytes) -> Image.Image | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.width * source.height > MAX_IMAGE_PIXELS:
                    return None
                source.load()
                return _prepare(source)
    except Exception:
        # Любое неожиданное содержимое файла — «это не фото», а не 500.
        return None


def process_image(data: bytes) -> ProcessResult:
    if len(data) > MAX_IMAGE_BYTES:
        return ProcessResult(ok=False, message=TOO_BIG)

    decoded = _decode(data)
    if decoded is None:
        return ProcessResult(ok=False, message=HEIC if is_heic(data) else NOT_IMAGE)

    master_image = _resize_inside(decoded, MASTER_SIZE, MASTER_SIZE)
    master_bytes = _webp_bytes(master_image, 86)

    master_for_variants = _decode(master_bytes)
    if master_for_variants is None:
        return ProcessResult(ok=False, message=NOT_IMAGE)

    variants: list[tuple[int, bytes]] = []
    for width in IMAGE_WIDTHS:
        variant = _resize_width(master_for_variants, width)
        variants.append((width, _webp_bytes(variant, 80)))

    storage_key = secrets.token_hex(16)
    directory = site_images_dir()
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        master_path = image_file(storage_key, "master")
        master_path.write_bytes(master_bytes)
        written.append(master_path)
        for width, variant_bytes in variants:
            path = image_file(storage_key, width)
            path.write_bytes(variant_bytes)
            written.append(path)
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise

    total = len(master_bytes) + sum(len(variant) for _width, variant in variants)
    return ProcessResult(
        ok=True,
        storage_key=storage_key,
        width=master_image.width,
        height=master_image.height,
        bytes=total,
    )


def delete_image_files(storage_key: str) -> None:
    # Ключ создаём сами; всё же не даём пути выйти из каталога фото.
    if not storage_key or "\x00" in storage_key:
        return
    try:
        base = site_images_dir().resolve()
    except OSError:
        return
    for width in (*IMAGE_WIDTHS, "master"):
        try:
            target = (base / f"{storage_key}-{width}.webp").resolve()
            if target.is_relative_to(base):
                target.unlink(missing_ok=True)
        except (OSError, ValueError):
            continue
