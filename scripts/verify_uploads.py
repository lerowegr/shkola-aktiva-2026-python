#!/usr/bin/env python3
"""Сверка тома загруженных файлов и ссылок базы без вывода содержимого.

Проверяет:

* полный манифест каталога ``UPLOADS_DIR`` (относительные пути, размеры,
  SHA-256), включая файлы без ссылок из БД;
* сопоставление ссылок БД с файлами: ``uploads``, ``users.avatarKey``,
  ``site_images`` (варианты 480/960/1600/master), ``submissions.uploadId``;
* сравнение двух каталогов (источник/цель);
* внешние ссылки участников из ответов анкеты и текстов сдач — только
  SHA-256 и доступность, без самих URL и содержимого; при явном запросе
  доступные файлы можно сохранить в закрытый архив вне репозитория.

Коды возврата: 0 — проверки пройдены, 1 — найдены расхождения, 2 — ошибка.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

try:  # httpx нужен только для --check-external / --archive-external
    import httpx
except Exception:  # pragma: no cover - окружение без httpx
    httpx = None  # type: ignore[assignment]

SITE_VARIANTS = ("480", "960", "1600", "master")
UPLOAD_NAME_RE = re.compile(r"^[0-9a-f]{32}\.pdf$")
AVATAR_NAME_RE = re.compile(r"^avatars/([0-9a-f]{32})\.webp$")
SITE_NAME_RE = re.compile(r"^site/([0-9a-f]{32})-(480|960|1600|master)\.webp$")
URL_RE = re.compile(r"https?://[^\s<>\"'\\]+", re.IGNORECASE)
REPO_ROOT = Path(__file__).resolve().parents[1]


def normalize_database_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def classify_path(rel_path: str) -> str:
    if UPLOAD_NAME_RE.fullmatch(rel_path):
        return "upload"
    if AVATAR_NAME_RE.fullmatch(rel_path):
        return "avatar"
    if SITE_NAME_RE.fullmatch(rel_path):
        return "site_image"
    return "other"


def scan_directory(root: str | Path) -> dict[str, Any]:
    """Манифест всех файлов каталога: относительный путь, размер, SHA-256."""
    base = Path(root)
    if not base.exists() or not base.is_dir():
        raise ValueError(f"Каталог не найден: {base}")
    entries: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames.sort()
        filenames.sort()
        directory = Path(dirpath)
        for filename in filenames:
            full = directory / filename
            rel = full.relative_to(base).as_posix()
            if full.is_symlink():
                target = os.readlink(full)
                entries.append(
                    {
                        "path": rel,
                        "size": 0,
                        "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest(),
                        "kind": "symlink",
                        "symlink": True,
                    }
                )
                continue
            if not full.is_file():
                continue
            size = full.stat().st_size
            entries.append(
                {
                    "path": rel,
                    "size": size,
                    "sha256": sha256_file(full),
                    "kind": classify_path(rel),
                }
            )
    entries.sort(key=lambda item: item["path"])
    digest = hashlib.sha256()
    for entry in entries:
        digest.update(f"{entry['path']}\0{entry['size']}\0{entry['sha256']}\n".encode())
    return {
        "root_name": base.name,
        "files": entries,
        "total_files": len(entries),
        "total_bytes": sum(int(entry["size"]) for entry in entries),
        "manifest_sha256": digest.hexdigest(),
    }


def safe_storage_path(storage_key: str) -> str | None:
    if not storage_key or "\x00" in storage_key or "\\" in storage_key:
        return None
    candidate = PurePosixPath(storage_key)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    return candidate.as_posix()


def _table_exists(conn: Connection, schema: str, table: str) -> bool:
    return (
        conn.execute(
            text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema = :schema AND table_name = :table"
            ),
            {"schema": schema, "table": table},
        ).first()
        is not None
    )


def load_db_references(database_url: str, schema: str = "public") -> dict[str, Any]:
    """Ссылки БД на файлы; возвращает только ключи и размеры, без имён людей."""
    engine = create_engine(normalize_database_url(database_url), pool_pre_ping=True)
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(text("SET LOCAL TimeZone TO 'UTC'"))
            prefix = f"{quote_ident(schema)}."
            uploads: dict[str, int] = {}
            if _table_exists(conn, schema, "uploads"):
                for storage_key, size in conn.execute(
                    text(f'SELECT "storageKey", size FROM {prefix}{quote_ident("uploads")}')
                ).all():
                    uploads[str(storage_key)] = int(size)
            avatars: list[str] = []
            if _table_exists(conn, schema, "users"):
                avatars = [
                    str(key)
                    for key in conn.execute(
                        text(
                            f'SELECT "avatarKey" FROM {prefix}{quote_ident("users")} '
                            'WHERE "avatarKey" IS NOT NULL ORDER BY "avatarKey"'
                        )
                    ).scalars()
                ]
            site_images: dict[str, int] = {}
            if _table_exists(conn, schema, "site_images"):
                for storage_key, size in conn.execute(
                    text(
                        f'SELECT "storageKey", bytes FROM {prefix}{quote_ident("site_images")} '
                        'ORDER BY "storageKey"'
                    )
                ).all():
                    site_images[str(storage_key)] = int(size)
            submission_uploads: list[str] = []
            if _table_exists(conn, schema, "submissions") and _table_exists(conn, schema, "uploads"):
                submission_uploads = [
                    str(storage_key)
                    for storage_key in conn.execute(
                        text(
                            f'SELECT DISTINCT u."storageKey" FROM {prefix}{quote_ident("submissions")} s '
                            f'JOIN {prefix}{quote_ident("uploads")} u ON u.id = s."uploadId" '
                            'WHERE s."uploadId" IS NOT NULL ORDER BY u."storageKey"'
                        )
                    ).scalars()
                ]
            return {
                "uploads": uploads,
                "avatars": avatars,
                "site_images": site_images,
                "submission_uploads": submission_uploads,
            }
    finally:
        engine.dispose()


def validate_manifest(manifest: Mapping[str, Any], refs: Mapping[str, Any]) -> dict[str, Any]:
    """Сопоставляет файлы каталога со ссылками БД."""
    files_by_path = {entry["path"]: entry for entry in manifest["files"]}
    expected: dict[str, dict[str, Any]] = {}
    invalid_references: list[dict[str, str]] = []

    for storage_key, size in sorted(refs.get("uploads", {}).items()):
        rel = safe_storage_path(storage_key)
        if rel is None:
            invalid_references.append({"source": "uploads"})
            continue
        expected[rel] = {"source": "uploads", "expected_size": int(size)}

    for key in refs.get("avatars", []):
        rel = safe_storage_path(f"avatars/{key}.webp")
        if rel is None:
            invalid_references.append({"source": "users.avatarKey"})
            continue
        expected[rel] = {"source": "users.avatarKey"}

    site_report: list[dict[str, Any]] = []
    for key, expected_bytes in sorted(refs.get("site_images", {}).items()):
        variant_paths: dict[str, str | None] = {}
        for variant in SITE_VARIANTS:
            rel = safe_storage_path(f"site/{key}-{variant}.webp")
            variant_paths[variant] = rel
            if rel is not None:
                expected[rel] = {"source": "site_images"}
        present = {
            variant: rel for variant, rel in variant_paths.items() if rel is not None and rel in files_by_path
        }
        missing_variants = [
            variant
            for variant, rel in variant_paths.items()
            if rel is None or rel not in present.values()
        ]
        actual_bytes = sum(int(files_by_path[rel]["size"]) for rel in present.values())
        site_report.append(
            {
                "storage_key": key,
                "expected_bytes": int(expected_bytes),
                "actual_bytes": actual_bytes,
                "missing_variants": missing_variants,
                "ok": not missing_variants and actual_bytes == int(expected_bytes),
            }
        )

    missing_files: list[dict[str, str]] = []
    size_mismatches: list[dict[str, Any]] = []
    for rel, info in sorted(expected.items()):
        actual = files_by_path.get(rel)
        if actual is None:
            missing_files.append({"path": rel, "source": info["source"]})
            continue
        if "expected_size" in info and int(actual["size"]) != int(info["expected_size"]):
            size_mismatches.append(
                {
                    "path": rel,
                    "expected_size": int(info["expected_size"]),
                    "actual_size": int(actual["size"]),
                }
            )

    unreferenced = [
        {"path": entry["path"], "size": entry["size"], "sha256": entry["sha256"], "kind": entry["kind"]}
        for entry in manifest["files"]
        if entry["path"] not in expected
    ]
    unlinked_uploads = sorted(set(refs.get("uploads", {})) - set(refs.get("submission_uploads", [])))
    ok = (
        not missing_files
        and not size_mismatches
        and not invalid_references
        and all(item["ok"] for item in site_report)
    )
    return {
        "ok": ok,
        "referenced_files": len(expected),
        "uploads_rows": len(refs.get("uploads", {})),
        "avatars_rows": len(refs.get("avatars", [])),
        "site_images_rows": len(refs.get("site_images", {})),
        "missing_files": missing_files,
        "size_mismatches": size_mismatches,
        "invalid_references": invalid_references,
        "site_images": site_report,
        "unreferenced_files": unreferenced,
        "unlinked_uploads_count": len(unlinked_uploads),
        "unlinked_uploads": unlinked_uploads,
    }


def compare_manifests(source: Mapping[str, Any], target: Mapping[str, Any]) -> dict[str, Any]:
    left = {entry["path"]: entry for entry in source["files"]}
    right = {entry["path"]: entry for entry in target["files"]}
    only_source = sorted(set(left) - set(right))
    only_target = sorted(set(right) - set(left))
    changed: list[dict[str, Any]] = []
    for path in sorted(set(left) & set(right)):
        a, b = left[path], right[path]
        if a["size"] != b["size"] or a["sha256"] != b["sha256"] or a["kind"] != b["kind"]:
            changed.append(
                {
                    "path": path,
                    "source_size": a["size"],
                    "target_size": b["size"],
                    "source_sha256": a["sha256"],
                    "target_sha256": b["sha256"],
                    "source_kind": a["kind"],
                    "target_kind": b["kind"],
                }
            )
    ok = not only_source and not only_target and not changed
    return {
        "ok": ok,
        "source_manifest_sha256": source["manifest_sha256"],
        "target_manifest_sha256": target["manifest_sha256"],
        "source_total_files": source["total_files"],
        "target_total_files": target["total_files"],
        "only_in_source": only_source,
        "only_in_target": only_target,
        "changed": changed,
    }


def extract_external_links(texts: Iterable[tuple[str, str]]) -> dict[str, dict[str, Any]]:
    """Собирает хеши URL без сохранения самих ссылок в публичной части."""
    found: dict[str, dict[str, Any]] = {}
    for source, raw_text in texts:
        if not isinstance(raw_text, str):
            continue
        for match in URL_RE.findall(raw_text):
            url = match.rstrip(".,;:!?)]}")
            if not url:
                continue
            digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
            info = found.setdefault(
                digest,
                {"sha256": digest, "occurrences": 0, "sources": set(), "url": url},
            )
            info["occurrences"] += 1
            info["sources"].add(source)
    result: dict[str, dict[str, Any]] = {}
    for digest, info in sorted(found.items()):
        result[digest] = {
            "sha256": digest,
            "occurrences": info["occurrences"],
            "sources": sorted(info["sources"]),
            "url": info["url"],
        }
    return result


def load_external_links_from_db(database_url: str, schema: str = "public") -> dict[str, dict[str, Any]]:
    engine = create_engine(normalize_database_url(database_url), pool_pre_ping=True)
    texts: list[tuple[str, str]] = []
    try:
        with engine.connect() as conn, conn.begin():
            if _table_exists(conn, schema, "answers"):
                for (value,) in conn.execute(
                    text(f'SELECT value::text FROM {quote_ident(schema)}."answers"')
                ):
                    if isinstance(value, str):
                        texts.append(("answers", value))
            if _table_exists(conn, schema, "submissions"):
                for (text_value,) in conn.execute(
                    text(
                        f'SELECT text FROM {quote_ident(schema)}."submissions" '
                        "WHERE text IS NOT NULL"
                    )
                ):
                    if isinstance(text_value, str):
                        texts.append(("submissions", text_value))
    finally:
        engine.dispose()
    return extract_external_links(texts)


def _public_external_entries(links: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "sha256": item["sha256"],
            "occurrences": item["occurrences"],
            "sources": list(item["sources"]),
            "available": item.get("available"),
            "http_status": item.get("http_status"),
            "archived": item.get("archived", False),
            "content_sha256": item.get("content_sha256"),
            "content_size": item.get("content_size"),
        }
        for item in links.values()
    ]


def check_or_archive_links(
    links: dict[str, dict[str, Any]],
    *,
    check_http: bool = False,
    archive_dir: str | Path | None = None,
    timeout: float = 5.0,
    max_bytes: int = 50 * 1024 * 1024,
) -> None:
    if not check_http and archive_dir is None:
        return
    if httpx is None:
        raise RuntimeError("Для проверки внешних ссылок нужен httpx")
    archive_path: Path | None = None
    if archive_dir is not None:
        archive_path = Path(archive_dir).resolve()
        if archive_path == REPO_ROOT or archive_path.is_relative_to(REPO_ROOT):
            raise ValueError("Архив внешних файлов нельзя сохранять внутри репозитория")
        archive_path.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(archive_path, 0o700)

    headers = {"User-Agent": "sha-verify-uploads/1"}
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        for digest, info in links.items():
            url = info["url"]
            available: bool | None = None
            status_code: int | None = None
            try:
                parsed = urlsplit(url)
                if parsed.scheme not in ("http", "https"):
                    raise ValueError("unsupported scheme")
                with client.stream("GET", url) as response:
                    status_code = response.status_code
                    available = response.status_code < 400
                    if archive_path is not None and available:
                        target = archive_path / f"{digest}.bin"
                        total = 0
                        content_hash = hashlib.sha256()
                        too_big = False
                        with target.open("wb") as handle:
                            for chunk in response.iter_bytes():
                                if not chunk:
                                    continue
                                total += len(chunk)
                                if total > max_bytes:
                                    too_big = True
                                    break
                                content_hash.update(chunk)
                                handle.write(chunk)
                        if too_big:
                            target.unlink(missing_ok=True)
                            available = False
                        else:
                            os.chmod(target, 0o600)
                            info["archived"] = True
                            info["content_sha256"] = content_hash.hexdigest()
                            info["content_size"] = total
            except Exception:  # noqa: BLE001 - недоступность ссылки не должна ронять весь отчёт
                available = False if (check_http or archive_path is not None) else None
            info["available"] = available
            info["http_status"] = status_code

    if archive_path is not None:
        # Манифест без URL: только хеши, размеры и статусы.
        manifest = {
            "files": _public_external_entries(links),
        }
        manifest_path = archive_path / "external-links.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(manifest_path, 0o600)


def compare_external_links(
    source: Mapping[str, Mapping[str, Any]],
    target: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    left = {key: (value["occurrences"], tuple(value["sources"])) for key, value in source.items()}
    right = {key: (value["occurrences"], tuple(value["sources"])) for key, value in target.items()}
    only_source = sorted(set(left) - set(right))
    only_target = sorted(set(right) - set(left))
    changed = sorted(key for key in set(left) & set(right) if left[key] != right[key])
    return {
        "ok": not only_source and not only_target and not changed,
        "source_links": len(left),
        "target_links": len(right),
        "only_in_source": only_source,
        "only_in_target": only_target,
        "changed": changed,
    }


def verify_uploads(
    source_dir: str | Path,
    *,
    target_dir: str | Path | None = None,
    source_db: str | None = None,
    target_db: str | None = None,
    schema: str = "public",
    check_external: bool = False,
    archive_external: str | Path | None = None,
    external_timeout: float = 5.0,
    fail_on_unreferenced: bool = False,
) -> dict[str, Any]:
    source_manifest = scan_directory(source_dir)
    result: dict[str, Any] = {
        "ok": True,
        "problems": [],
        "source": {"manifest": source_manifest, "database": None, "external_links": None},
        "target": None,
        "comparison": None,
    }
    if target_dir is not None:
        target_manifest = scan_directory(target_dir)
        result["target"] = {"manifest": target_manifest, "database": None, "external_links": None}
        comparison = compare_manifests(source_manifest, target_manifest)
        result["comparison"] = {"files": comparison}
        if not comparison["ok"]:
            result["problems"].append("files:directories_differ")
            result["ok"] = False
    elif target_db is not None:
        raise ValueError("--target-db требует указания целевого каталога")

    source_links: dict[str, dict[str, Any]] | None = None
    if source_db:
        refs = load_db_references(source_db, schema)
        validation = validate_manifest(source_manifest, refs)
        source_links = load_external_links_from_db(source_db, schema)
        check_or_archive_links(
            source_links,
            check_http=check_external,
            archive_dir=archive_external,
            timeout=external_timeout,
        )
        result["source"]["database"] = validation
        result["source"]["external_links"] = {
            "count": len(source_links),
            "entries": _public_external_entries(source_links),
        }
        if not validation["ok"]:
            result["problems"].append("database:source_mismatch")
            result["ok"] = False
        if fail_on_unreferenced and validation["unreferenced_files"]:
            result["problems"].append("database:source_unreferenced_files")
            result["ok"] = False
    elif archive_external is not None or check_external:
        raise ValueError("Проверка внешних ссылок требует --source-db")

    target_links: dict[str, dict[str, Any]] | None = None
    if target_db:
        assert target_dir is not None
        target_manifest = result["target"]["manifest"]
        refs = load_db_references(target_db, schema)
        validation = validate_manifest(target_manifest, refs)
        target_links = load_external_links_from_db(target_db, schema)
        check_or_archive_links(
            target_links,
            check_http=check_external,
            archive_dir=None,
            timeout=external_timeout,
        )
        result["target"]["database"] = validation
        result["target"]["external_links"] = {
            "count": len(target_links),
            "entries": _public_external_entries(target_links),
        }
        if not validation["ok"]:
            result["problems"].append("database:target_mismatch")
            result["ok"] = False
        if fail_on_unreferenced and validation["unreferenced_files"]:
            result["problems"].append("database:target_unreferenced_files")
            result["ok"] = False

    if source_links is not None and target_links is not None:
        external_comparison = compare_external_links(source_links, target_links)
        assert result["comparison"] is not None
        result["comparison"]["external_links"] = external_comparison
        if not external_comparison["ok"]:
            result["problems"].append("external_links:differ")
            result["ok"] = False
    return result


def render_markdown(report: Mapping[str, Any]) -> str:
    lines: list[str] = ["# Сверка файлов и ссылок", ""]
    lines.append("Итог: " + ("OK — расхождений нет" if report["ok"] else "FAIL — есть расхождения"))
    if report["problems"]:
        lines.append("")
        lines.append("Проблемы: " + ", ".join(f"`{item}`" for item in report["problems"]))
    for side in ("source", "target"):
        section = report.get(side)
        if not section:
            continue
        manifest = section["manifest"]
        lines.extend(
            [
                "",
                f"## {side}: каталог `{manifest['root_name']}`",
                "",
                f"Файлов: {manifest['total_files']}, байт: {manifest['total_bytes']}, "
                f"манифест SHA-256: `{manifest['manifest_sha256']}`",
                "",
                "| Путь | Размер | SHA-256 | Тип |",
                "|---|---:|---|---|",
            ]
        )
        for entry in manifest["files"]:
            lines.append(
                f"| `{entry['path']}` | {entry['size']} | `{entry['sha256']}` | {entry['kind']} |"
            )
        validation = section.get("database")
        if validation:
            lines.extend(
                [
                    "",
                    f"БД: ссылок {validation['referenced_files']}, "
                    f"пропущено файлов {len(validation['missing_files'])}, "
                    f"расхождений размера {len(validation['size_mismatches'])}, "
                    f"файлов без ссылок {len(validation['unreferenced_files'])}, "
                    f"сайт-фото с ошибками {sum(1 for item in validation['site_images'] if not item['ok'])}",
                ]
            )
            for item in validation["missing_files"]:
                lines.append(f"- нет файла: `{item['path']}` ({item['source']})")
            for item in validation["size_mismatches"]:
                lines.append(
                    f"- размер: `{item['path']}` ожидалось {item['expected_size']}, "
                    f"фактически {item['actual_size']}"
                )
            for item in validation["site_images"]:
                if not item["ok"]:
                    missing = ", ".join(item["missing_variants"]) or "—"
                    lines.append(
                        f"- фото сайта `{item['storage_key']}`: ожидалось {item['expected_bytes']} байт, "
                        f"фактически {item['actual_bytes']}, нет вариантов: {missing}"
                    )
            for item in validation["unreferenced_files"]:
                lines.append(
                    f"- без ссылки из БД: `{item['path']}` ({item['size']} б, `{item['sha256']}`)"
                )
        external = section.get("external_links")
        if external:
            lines.extend(
                [
                    "",
                    f"Внешних ссылок: {external['count']} (уникальных хешей)",
                    "",
                    "| SHA-256 ссылки | Вхождений | Источники | Доступна |Статус |",
                    "|---|---:|---|---|---|",
                ]
            )
            for item in external["entries"]:
                lines.append(
                    f"| `{item['sha256']}` | {item['occurrences']} | {', '.join(item['sources'])} | "
                    f"{item['available']} | {item['http_status']} |"
                )
    comparison = report.get("comparison")
    if comparison:
        files = comparison["files"]
        lines.extend(
            [
                "",
                "## Сравнение каталогов",
                "",
                f"Совпали: {'да' if files['ok'] else 'НЕТ'}; только в источнике: "
                f"{len(files['only_in_source'])}, только в цели: {len(files['only_in_target'])}, "
                f"изменено: {len(files['changed'])}",
            ]
        )
        for path in files["only_in_source"]:
            lines.append(f"- только в источнике: `{path}`")
        for path in files["only_in_target"]:
            lines.append(f"- только в цели: `{path}`")
        for item in files["changed"]:
            lines.append(
                f"- изменён: `{item['path']}` ({item['source_size']} → {item['target_size']} б, "
                f"`{item['source_sha256']}` → `{item['target_sha256']}`)"
            )
        external_cmp = comparison.get("external_links")
        if external_cmp:
            lines.append(
                f"Внешние ссылки: {'совпали' if external_cmp['ok'] else 'различаются'}"
            )
    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Сверка тома UPLOADS_DIR, ссылок БД и внешних ссылок без вывода содержимого.",
        epilog="Коды возврата: 0 — проверки пройдены, 1 — расхождения, 2 — ошибка запуска.",
    )
    parser.add_argument("source_dir", help="Каталог файлов источника (UPLOADS_DIR)")
    parser.add_argument("target_dir", nargs="?", help="Каталог файлов цели для сравнения")
    parser.add_argument("--source-db", help="DATABASE_URL источника для сверки ссылок")
    parser.add_argument("--target-db", help="DATABASE_URL цели (только вместе с target_dir)")
    parser.add_argument("--schema", default="public", help="Схема PostgreSQL (по умолчанию public)")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--output", type=Path, help="Файл отчёта (по умолчанию stdout)")
    parser.add_argument(
        "--check-external",
        action="store_true",
        help="Проверить доступность внешних ссылок (без скачивания содержимого)",
    )
    parser.add_argument(
        "--archive-external",
        type=Path,
        help="Сохранить доступные внешние файлы в закрытый каталог вне репозитория",
    )
    parser.add_argument("--external-timeout", type=float, default=5.0)
    parser.add_argument(
        "--fail-on-unreferenced",
        action="store_true",
        help="Считать файлы без ссылок из БД ошибкой",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = verify_uploads(
            args.source_dir,
            target_dir=args.target_dir,
            source_db=args.source_db,
            target_db=args.target_db,
            schema=args.schema,
            check_external=args.check_external,
            archive_external=args.archive_external,
            external_timeout=args.external_timeout,
            fail_on_unreferenced=args.fail_on_unreferenced,
        )
    except (SQLAlchemyError, OSError, ValueError, RuntimeError) as exc:
        message = re.sub(r"://([^:/@\s]+):([^@\s]+)@", r"://\1:***@", str(exc))
        print(f"Ошибка: {type(exc).__name__}: {message}", file=sys.stderr)
        return 2
    rendered = (
        render_markdown(report)
        if args.format == "markdown"
        else json.dumps(report, ensure_ascii=False, indent=2)
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
