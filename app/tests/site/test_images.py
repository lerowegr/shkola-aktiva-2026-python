import io
from pathlib import Path

import pytest
from PIL import Image

from app.domain.site.images import (
    HEIC,
    IMAGE_WIDTHS,
    MAX_IMAGE_BYTES,
    NOT_IMAGE,
    TOO_BIG,
    delete_image_files,
    image_file,
    process_image,
    site_images_dir,
)


@pytest.fixture(autouse=True)
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))


def make_photo(width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", (width, height), (28, 99, 255))
    exif = Image.Exif()
    exif[0x8298] = "секрет"
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def test_large_photo_master_and_variants_without_exif() -> None:
    result = process_image(make_photo(3000, 2000))
    assert result.ok
    assert (result.width, result.height) == (2400, 1600)
    for width in IMAGE_WIDTHS:
        path = image_file(result.storage_key, width)
        assert path.exists()
        with Image.open(path) as image:
            assert image.format == "WEBP"
            assert image.width == width
            assert "exif" not in image.info
            assert len(image.getexif()) == 0
    with Image.open(image_file(result.storage_key, "master")) as master:
        assert master.format == "WEBP"
        assert master.size == (2400, 1600)
        assert "exif" not in master.info
    widths: tuple[int | str, ...] = (*IMAGE_WIDTHS, "master")
    assert result.bytes == sum(image_file(result.storage_key, width).stat().st_size for width in widths)


def test_small_photo_not_enlarged() -> None:
    result = process_image(make_photo(300, 200))
    assert result.ok
    with Image.open(image_file(result.storage_key, 1600)) as variant:
        assert variant.width == 300


def test_not_image_heic_and_too_big() -> None:
    assert process_image("просто текст, а не картинка".encode()).message == NOT_IMAGE
    heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
    assert process_image(heic).message == HEIC
    assert process_image(b"\x00" * (MAX_IMAGE_BYTES + 1)).message == TOO_BIG


def test_delete_removes_all_variants() -> None:
    result = process_image(make_photo(800, 600))
    assert result.ok
    delete_image_files(result.storage_key)
    leftovers = [p.name for p in site_images_dir().iterdir() if p.name.startswith(result.storage_key)]
    assert leftovers == []
