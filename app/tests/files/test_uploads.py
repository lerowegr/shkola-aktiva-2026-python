from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.files.uploads import (
    EMPTY,
    MAX_UPLOAD_BYTES,
    NOT_PDF,
    TOO_BIG,
    clean_filename,
    is_pdf,
    read_upload,
    remove_upload,
    safe_path,
    save_pdf,
)
from app.models import Uploads, Users, Userstatus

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


def test_pdf_magic_and_clean_filename() -> None:
    assert is_pdf(PDF)
    assert not is_pdf(b"MZ\x90\x00 not pdf")
    assert not is_pdf(b"%PDF")
    assert clean_filename("../../etc/passwd") == "passwd.pdf"
    assert clean_filename("C:\\Users\\me\\Работа.PDF") == "Работа.PDF"
    assert clean_filename("") == "работа.pdf"
    assert clean_filename('a"b\x00c.pdf') == "abc.pdf"
    assert len(clean_filename("x" * 200 + ".pdf")) == 120


def test_safe_path_blocks_traversal(tmp_path: Path) -> None:
    base = tmp_path / "uploads"
    base.mkdir()
    assert safe_path(base, "file.pdf") == (base / "file.pdf").resolve()
    assert safe_path(base, "../secret") is None
    assert safe_path(base, "..\\secret") is None
    assert safe_path(base, "/etc/passwd") is None
    assert safe_path(base, "a\x00b") is None
    assert safe_path(base, "") is None
    assert safe_path(base, ".") is None


def test_save_read_remove_pdf(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    user = make_user(db)
    result = save_pdf(db, user.id, "ДЗ_Смирнова.pdf", PDF)
    assert result.ok and result.upload_id

    stored = read_upload(db, result.upload_id)
    assert stored is not None
    assert stored.upload.filename == "ДЗ_Смирнова.pdf"
    assert stored.upload.mime == "application/pdf"
    assert stored.data == PDF
    assert (tmp_path / "uploads" / stored.upload.storageKey).is_file()

    remove_upload(db, result.upload_id)
    assert read_upload(db, result.upload_id) is None
    assert not (tmp_path / "uploads" / stored.upload.storageKey).exists()
    assert db.get(Uploads, result.upload_id) is None


def test_save_rejects_fake_empty_and_big(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    user = make_user(db)
    assert save_pdf(db, user.id, "work.pdf", b"MZ\x90\x00 not pdf").message == NOT_PDF
    assert save_pdf(db, user.id, "empty.pdf", b"").message == EMPTY
    assert save_pdf(db, user.id, "big.pdf", PDF + b"x" * MAX_UPLOAD_BYTES).message == TOO_BIG
    assert db.execute(select(func.count()).select_from(Uploads)).scalar_one() == 0


def test_missing_file_row_and_disk(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    user = make_user(db)
    result = save_pdf(db, user.id, "work.pdf", PDF)
    assert result.ok
    row = db.get(Uploads, result.upload_id)
    assert row is not None
    (tmp_path / "uploads" / row.storageKey).unlink()
    assert read_upload(db, result.upload_id) is None
    assert read_upload(db, "missing") is None

    row = db.get(Uploads, result.upload_id)
    assert row is not None
    row.storageKey = "../escape.pdf"
    db.flush()
    assert read_upload(db, result.upload_id) is None
