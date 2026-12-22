from __future__ import annotations

import importlib
import importlib.util
import json
import random
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_script(name: str) -> ModuleType:
    cached = sys.modules.get(f"run1_{name}")
    if cached is not None:
        return cached
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"run1_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


verify_snapshot = _load_script("verify_snapshot")
verify_uploads = _load_script("verify_uploads")
contract_compare = _load_script("contract_compare")


# ---------------------------------------------------------------------------
# verify_snapshot


def test_snapshot_canonical_hashing_order_and_duplicates() -> None:
    rows = [["b", "2"], ["a", "1"]]
    assert verify_snapshot.canonical_row(["a", None]) != verify_snapshot.canonical_row(["a", ""])
    assert "\n" not in verify_snapshot.canonical_row(["строка\nс переносом"])

    count, unordered_a = verify_snapshot.digest_unordered_rows(rows)
    count_rev, unordered_b = verify_snapshot.digest_unordered_rows(reversed(rows))
    assert (count, count_rev) == (2, 2)
    assert unordered_a == unordered_b

    _count, with_duplicate = verify_snapshot.digest_unordered_rows(rows + [rows[0]])
    assert with_duplicate != unordered_a

    count_pk, ordered_a = verify_snapshot.digest_ordered_rows(rows)
    _count_pk2, ordered_b = verify_snapshot.digest_ordered_rows(reversed(rows))
    assert count_pk == 2
    assert ordered_a != ordered_b


def test_snapshot_postgres_tables_sequences_bytea_and_compare(db: Session) -> None:
    schema = "verify_snap_test"
    conn = db.connection()
    conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
    conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        conn.execute(
            text(
                f"""
                CREATE TABLE "{schema}".items (
                    id text PRIMARY KEY,
                    "val" integer,
                    payload jsonb
                )
                """
            )
        )
        conn.execute(text(f'CREATE TABLE "{schema}".events (kind text, note text)'))
        conn.execute(text(f'CREATE TABLE "{schema}".blobs (id text PRIMARY KEY, data bytea)'))
        conn.execute(text(f'CREATE SEQUENCE "{schema}".counter'))
        conn.execute(
            text(f'INSERT INTO "{schema}".items (id, "val", payload) VALUES (:id, :val, CAST(:payload AS jsonb))'),
            [
                {"id": "c2", "val": 2, "payload": '{"b": 1, "a": 2}'},
                {"id": "c1", "val": 1, "payload": "[1, 2]"},
            ],
        )
        conn.execute(
            text(f'INSERT INTO "{schema}".events (kind, note) VALUES (:kind, :note)'),
            [{"kind": "a", "note": "one"}, {"kind": "a", "note": "one"}],
        )
        blob = b"%PDF-1.7\x00\xff" + bytes(range(32))
        conn.execute(text(f'INSERT INTO "{schema}".blobs (id, data) VALUES (:id, :data)'), {"id": "b1", "data": blob})

        first = verify_snapshot.snapshot_from_connection(conn, schema=schema, excluded_tables=())
        assert first["settings"]["TimeZone"] == "UTC"
        assert first["settings"]["DateStyle"].upper().startswith("ISO")
        assert first["settings"]["bytea_output"] == "hex"
        assert first["tables"]["items"]["rows"] == 2
        assert first["tables"]["items"]["pk"] == ["id"]
        assert first["tables"]["items"]["has_pk"] is True
        assert first["tables"]["events"]["has_pk"] is False
        assert first["tables"]["events"]["rows"] == 2
        assert first["sequences"]["counter"] == {"last_value": 1, "is_called": False}
        blob_report = first["bytea"]["blobs.data"]
        assert blob_report["non_null"] == 1
        assert blob_report["values"][0]["length"] == len(blob)
        assert len(blob_report["values"][0]["sha256"]) == 64

        # Изменение данных, дубль в таблице без PK и состояние последовательности.
        conn.execute(
            text(f'UPDATE "{schema}".items SET "val" = 3 WHERE id = :id'),
            {"id": "c1"},
        )
        conn.execute(
            text(f'INSERT INTO "{schema}".events (kind, note) VALUES (:kind, :note)'),
            {"kind": "a", "note": "one"},
        )
        conn.execute(text(f"""SELECT setval('"{schema}".counter', 5, true)"""))
        conn.execute(
            text(f'UPDATE "{schema}".blobs SET data = :data WHERE id = :id'),
            {"id": "b1", "data": blob + b"x"},
        )
        second = verify_snapshot.snapshot_from_connection(conn, schema=schema, excluded_tables=())
        assert second["sequences"]["counter"] == {"last_value": 5, "is_called": True}
        comparison = verify_snapshot.compare_snapshots(first, second)
        assert comparison["ok"] is False
        assert "table:items" in comparison["mismatches"]
        assert "table:events" in comparison["mismatches"]
        assert "sequence:counter" in comparison["mismatches"]
        assert "bytea:blobs.data" in comparison["mismatches"]

        third = verify_snapshot.snapshot_from_connection(conn, schema=schema, excluded_tables=())
        assert verify_snapshot.compare_snapshots(second, third)["ok"] is True
        assert verify_snapshot.render_markdown(comparison).startswith("# Сверка снимков")
    finally:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))


# ---------------------------------------------------------------------------
# verify_uploads


def _make_upload_tree(root: Path) -> tuple[str, str, str, bytes, bytes, list[int]]:
    upload_key = "a" * 32 + ".pdf"
    avatar_key = "b" * 32
    site_key = "c" * 32
    pdf = b"%PDF-1.4 synthetic\n"
    avatar = b"RIFF-avatar"
    variant_sizes = [100, 200, 300, 400]
    (root / "avatars").mkdir(parents=True)
    (root / "site").mkdir()
    (root / upload_key).write_bytes(pdf)
    (root / "avatars" / f"{avatar_key}.webp").write_bytes(avatar)
    for variant, size in zip(("480", "960", "1600", "master"), variant_sizes, strict=True):
        (root / "site" / f"{site_key}-{variant}.webp").write_bytes(b"x" * size)
    (root / "unreferenced.bin").write_bytes(b"orphan")
    return upload_key, avatar_key, site_key, pdf, avatar, variant_sizes


def test_verify_uploads_manifest_references_and_unreferenced(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    upload_key, avatar_key, site_key, pdf, _avatar, sizes = _make_upload_tree(source)
    manifest = verify_uploads.scan_directory(source)
    kinds = {entry["path"]: entry["kind"] for entry in manifest["files"]}
    assert kinds[upload_key] == "upload"
    assert kinds[f"avatars/{avatar_key}.webp"] == "avatar"
    assert kinds[f"site/{site_key}-master.webp"] == "site_image"
    assert kinds["unreferenced.bin"] == "other"
    assert manifest["total_files"] == 7

    refs = {
        "uploads": {upload_key: len(pdf)},
        "avatars": [avatar_key],
        "site_images": {site_key: sum(sizes)},
        "submission_uploads": [upload_key],
    }
    validation = verify_uploads.validate_manifest(manifest, refs)
    assert validation["ok"] is True
    assert validation["referenced_files"] == 6
    assert [item["path"] for item in validation["unreferenced_files"]] == ["unreferenced.bin"]
    assert validation["unlinked_uploads_count"] == 0

    broken = {
        "uploads": {upload_key: len(pdf) + 1, "d" * 32 + ".pdf": 10},
        "avatars": [avatar_key],
        "site_images": {site_key: sum(sizes)},
        "submission_uploads": [],
    }
    bad = verify_uploads.validate_manifest(manifest, broken)
    assert bad["ok"] is False
    assert bad["size_mismatches"][0]["path"] == upload_key
    assert any(item["path"].endswith(".pdf") for item in bad["missing_files"])
    assert bad["unlinked_uploads_count"] == 2

    (source / "site" / f"{site_key}-master.webp").unlink()
    manifest_missing = verify_uploads.scan_directory(source)
    site_check = verify_uploads.validate_manifest(manifest_missing, refs)
    assert site_check["ok"] is False
    assert site_check["site_images"][0]["missing_variants"] == ["master"]

    target = tmp_path / "target"
    target.mkdir()
    _make_upload_tree(target)
    target_manifest = verify_uploads.scan_directory(target)
    assert verify_uploads.compare_manifests(manifest, target_manifest)["ok"] is True
    (target / "new.txt").write_text("new", encoding="utf-8")
    (target / upload_key).write_bytes(pdf + b"!")
    changed = verify_uploads.compare_manifests(manifest, verify_uploads.scan_directory(target))
    assert changed["ok"] is False
    assert changed["only_in_target"] == ["new.txt"]
    assert changed["changed"][0]["path"] == upload_key

    other = verify_uploads.scan_directory(target)
    report = verify_uploads.verify_uploads(source, target_dir=target)
    assert report["ok"] is False
    assert other["manifest_sha256"] != manifest["manifest_sha256"]


def test_verify_uploads_external_links_hashes_only_and_archive_guard(tmp_path: Path) -> None:
    links = verify_uploads.extract_external_links(
        [
            ("answers", "Работа: https://example.test/folder/a?x=1 и ещё https://example.test/folder/a?x=1."),
            ("submissions", "Ссылка https://drive.example.test/report.pdf."),
        ]
    )
    assert len(links) == 2
    by_source = sorted(len(item["sources"]) for item in links.values())
    assert by_source == [1, 1]
    occurrence_counts = sorted(item["occurrences"] for item in links.values())
    assert occurrence_counts == [1, 2]
    public = verify_uploads._public_external_entries(links)
    dumped = json.dumps(public, ensure_ascii=False)
    assert "example.test" not in dumped
    assert "report.pdf" not in dumped
    assert all(len(item["sha256"]) == 64 for item in public)

    # Архив внешних файлов внутри репозитория запрещён.
    with pytest.raises(ValueError):
        verify_uploads.check_or_archive_links(links, archive_dir=ROOT / "artifacts_should_not_exist")
    assert not (ROOT / "artifacts_should_not_exist").exists()
    assert tmp_path.exists()


# ---------------------------------------------------------------------------
# contract_compare


def test_contract_compare_json_csv_normalization_and_no_pii() -> None:
    old_json = {"b": [1, 2], "a": 1, "text": "секрет"}
    new_json = {"a": 1.0, "b": [1, 2], "text": "секрет"}
    same = contract_compare.compare_json_payload(old_json, new_json)
    assert same["ok"] is True
    assert same["diff_count"] == 0

    changed = contract_compare.compare_json_payload(old_json, {**new_json, "text": "другое"})
    assert changed["ok"] is False
    assert changed["diffs"][0]["path"] == "$.text"
    dumped = json.dumps(changed, ensure_ascii=False)
    assert "секрет" not in dumped and "другое" not in dumped

    old_csv = "\ufeffA;B\r\n1;Иванова\r\n2;Петрова\r\n".encode()
    new_csv = "\ufeffA;B\r\n1;Сидорова\r\n2;Петрова\r\n".encode()
    csv_same = contract_compare.compare_csv_bytes(old_csv, old_csv)
    assert csv_same["ok"] is True
    csv_diff = contract_compare.compare_csv_bytes(old_csv, new_csv)
    assert csv_diff["ok"] is False
    assert csv_diff["diff_count"] == 1
    assert csv_diff["diffs"][0]["line"] == 1
    csv_dump = json.dumps(csv_diff, ensure_ascii=False)
    assert "Иванова" not in csv_dump and "Сидорова" not in csv_dump

    headers = contract_compare.compare_header_maps(
        {"content-type": "text/csv; charset=utf-8", "cache-control": "no-store"},
        {"content-type": "text/csv; charset=utf-8", "cache-control": "private, no-store"},
    )
    assert headers[0]["header"] == "cache-control"


def _workbook_bytes(
    *,
    value: Any = "X",
    number: Any = 1,
    sheet_name: str = "Берём",
    fill: str = "FF242424",
    second_sheet: bool = True,
) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = sheet_name
    sheet.freeze_panes = "C2"
    sheet.append(["Заголовок", "Число"])
    sheet["A1"].font = Font(bold=True, color="FFFFFFFF")
    sheet["A1"].fill = PatternFill(fill_type="solid", start_color=fill, end_color=fill)
    sheet["A1"].alignment = Alignment(vertical="center", wrap_text=True)
    sheet.append([value, number])
    sheet["A2"].alignment = Alignment(vertical="top", wrap_text=True)
    sheet.column_dimensions["A"].width = 7
    sheet.column_dimensions["B"].width = 42
    sheet.row_dimensions[1].height = 30
    sheet.auto_filter.ref = "A1:B2"
    if second_sheet:
        other = book.create_sheet("Резерв")
        other.append(["Заголовок"])
        other.append(["Y"])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_contract_compare_xlsx_cells_styles_and_no_pii() -> None:
    base = _workbook_bytes()
    assert contract_compare.compare_xlsx_bytes(base, base)["ok"] is True

    same_values = contract_compare.compare_xlsx_bytes(_workbook_bytes(value=None), _workbook_bytes(value=""))
    assert same_values["ok"] is True
    numbers = contract_compare.compare_xlsx_bytes(_workbook_bytes(number=1), _workbook_bytes(number=1.0))
    assert numbers["ok"] is True

    changed_value = contract_compare.compare_xlsx_bytes(
        _workbook_bytes(value="Секретная"), _workbook_bytes(value="Другая")
    )
    assert changed_value["ok"] is False
    diff = next(item for item in changed_value["diffs"] if item["kind"] == "cell_value")
    assert diff["cell"] == "A2"
    dumped = json.dumps(changed_value, ensure_ascii=False)
    assert "Секретная" not in dumped and "Другая" not in dumped

    changed_style = contract_compare.compare_xlsx_bytes(
        _workbook_bytes(fill="FF242424"), _workbook_bytes(fill="FF112233")
    )
    assert changed_style["ok"] is False
    assert any(item["kind"] == "cell_style" and item["field"] == "fill_color" for item in changed_style["diffs"])

    changed_sheet = contract_compare.compare_xlsx_bytes(_workbook_bytes(), _workbook_bytes(sheet_name="Другой"))
    assert changed_sheet["ok"] is False
    assert any(item["kind"] == "sheet_names" for item in changed_sheet["diffs"])

    # ExcelJS пишет одну <col min..max> на группу одинаковых ширин; openpyxl
    # хранит её под первой колонкой диапазона, но ширина относится ко всем.
    fake_ws = SimpleNamespace(
        column_dimensions={"B": SimpleNamespace(min=2, max=4, width=12.5)},
    )
    assert contract_compare._width_of(fake_ws, 2) == 12.5
    assert contract_compare._width_of(fake_ws, 3) == 12.5
    assert contract_compare._width_of(fake_ws, 4) == 12.5
    assert contract_compare._width_of(fake_ws, 5) is None


def test_contract_compare_filter_matrix() -> None:
    payload = {
        "faculties": [{"faculty": "ЮФ"}, {"faculty": None}],
        "assessment": {"options": [{"day": "2026-11-01"}]},
        "interviews": {"options": [{"day": "2026-11-02"}]},
        "today": {"day": "2026-11-03", "places": [{"location": "Корпус"}]},
        "masters": [{"id": "cmaster0001", "name": "Мастер"}],
        "daily": [{"day": "2026-10-01"}, {"day": "2026-10-30"}],
    }
    cases = contract_compare.derive_filter_matrix(payload)
    assert {} in cases
    assert {"faculty": "ЮФ"} in cases
    assert {"faculty": "none"} in cases
    assert {"assessmentDay": "2026-11-01"} in cases
    assert {"interviewDay": "2026-11-02"} in cases
    assert {"day": "2026-11-03"} in cases
    assert {"building": "Корпус"} in cases
    assert {"master": "cmaster0001"} in cases
    assert {"from": "2026-10-01", "to": "2026-10-30"} in cases
    projected = contract_compare.project_csv_filters(cases)
    assert all(set(item) <= {"faculty", "course", "day"} for item in projected)
    assert {"faculty": "none"} in projected
    assert {"master": "cmaster0001"} not in projected


# ---------------------------------------------------------------------------
# loadtest и CLI


def test_loadtest_synthetic_helpers_and_thresholds() -> None:
    loadtest = importlib.import_module("tools.loadtest.loadtest")
    scenarios = importlib.import_module("tools.loadtest.scenarios")
    queue_bench = importlib.import_module("tools.loadtest.queue_bench")
    assert callable(loadtest.main)
    assert scenarios.synthetic_email("abc", 3) == "lt-abc-c3@loadtest.local"
    person = scenarios.synthetic_person(4)
    assert person["lastName"] == "Нагрузкин"
    question = {"type": "MULTI_CHOICE", "options": ["А", "Б", "В"]}
    first_answer = scenarios.synthetic_answer(question, random.Random(1))
    assert first_answer == scenarios.synthetic_answer(question, random.Random(1))
    assert scenarios.synthetic_answer({"type": "URL"}, random.Random(1)).startswith("https://")
    assert scenarios.percentile([10, 20, 30, 40], 0.95) == 40
    summary = scenarios.metric_summary([10.0, 20.0, 30.0], errors=1, business_errors=2)
    assert summary["requests"] == 3 and summary["error_rate"] > 0.3
    verdict = scenarios.evaluate_thresholds(
        {"error_rate": 0.01, "p95_ms": 100.0, "rps": 5.0},
        max_error_rate=0.05,
        max_p95_ms=200.0,
        min_rps=1.0,
    )
    assert verdict["ok"] is True
    failed = scenarios.evaluate_thresholds(
        {"error_rate": 0.2, "p95_ms": 500.0, "rps": 0.1},
        max_error_rate=0.05,
        max_p95_ms=200.0,
        min_rps=1.0,
    )
    assert failed["ok"] is False
    assert {item["metric"] for item in failed["violations"]} == {"error_rate", "p95_ms", "rps"}
    assert queue_bench.is_local_database_url("postgresql://egor@localhost:5432/sha_run1_f") is True
    assert queue_bench.is_local_database_url("postgresql://user@db.example.test:5432/sha") is False


@pytest.mark.parametrize(
    "args",
    [
        ["--help"],
        ["run", "--help"],
        ["seed", "--help"],
        ["clean", "--help"],
        ["queue", "--help"],
    ],
)
def test_loadtest_cli_help(args: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "tools.loadtest.loadtest", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "usage" in result.stdout.lower()
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "script",
    ["scripts/verify_snapshot.py", "scripts/verify_uploads.py", "scripts/contract_compare.py"],
)
def test_verification_scripts_cli_help(script: str) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / script), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "usage" in result.stdout.lower()
