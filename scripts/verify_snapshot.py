#!/usr/bin/env python3
"""Сверка снимков PostgreSQL без вывода персональных данных.

Скрипт подключается к двум базам (``source`` и ``target``), одинаково
настраивает сериализацию PostgreSQL и сравнивает:

* количество строк и SHA-256 канонизированных строк каждой таблицы;
  для таблиц с PK строки упорядочены по полному PK, для таблиц без PK
  сравнивается отсортированный набор хешей строк с учётом повторов;
* состояние последовательностей (``last_value``, ``is_called``);
* общие агрегаты по сезонам, статусам, решениям, броням, явке, очередям,
  оценкам и публикациям;
* бинарные поля BYTEA — длины и SHA-256 значений.

В отчёт попадают только имена таблиц/колонок, количества, хеши и агрегаты.
Содержимое строк, имена и контакты людей не выводятся.

Коды возврата:
  0 — снимки совпадают;
  1 — найдены расхождения;
  2 — ошибка запуска/подключения.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

DEFAULT_SETTINGS = {
    "TimeZone": "UTC",
    "DateStyle": "ISO, YMD",
    "bytea_output": "hex",
    "extra_float_digits": "3",
    "intervalstyle": "iso_8601",
    "standard_conforming_strings": "on",
    "client_encoding": "UTF8",
}

# alembic_version создаётся новой версией уже после восстановления снимка и
# поэтому по умолчанию не участвует в сравнении. _prisma_migrations остаётся.
DEFAULT_EXCLUDED_TABLES = ("alembic_version",)

_SETTING_SQL = {
    "TimeZone": "SET LOCAL TimeZone TO 'UTC'",
    "DateStyle": "SET LOCAL DateStyle TO 'ISO, YMD'",
    "bytea_output": "SET LOCAL bytea_output TO 'hex'",
    "extra_float_digits": "SET LOCAL extra_float_digits TO '3'",
    "intervalstyle": "SET LOCAL intervalstyle TO 'iso_8601'",
    "standard_conforming_strings": "SET LOCAL standard_conforming_strings TO 'on'",
    "client_encoding": "SET LOCAL client_encoding TO 'UTF8'",
}


def normalize_database_url(url: str) -> str:
    """Приводит postgres:// и postgresql:// к драйверу psycopg 3."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def apply_serialization_settings(conn: Connection) -> dict[str, str]:
    """Выставляет одинаковые GUC сериализации в текущей транзакции."""
    for name in DEFAULT_SETTINGS:
        conn.execute(text(_SETTING_SQL[name]))
    row = conn.execute(
        text(
            "SELECT current_setting('TimeZone'), current_setting('DateStyle'), "
            "current_setting('bytea_output'), current_setting('extra_float_digits'), "
            "current_setting('intervalstyle'), current_setting('client_encoding')"
        )
    ).one()
    return {
        "TimeZone": str(row[0]),
        "DateStyle": str(row[1]),
        "bytea_output": str(row[2]),
        "extra_float_digits": str(row[3]),
        "intervalstyle": str(row[4]),
        "client_encoding": str(row[5]),
    }


def _canonical_cell(value: Any) -> Any:
    """Канонизирует значение ячейки, полученное из SQL или в тесте."""
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "\\x" + bytes(value).hex()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="milliseconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "{" + ",".join(str(_canonical_cell(item)) for item in value) + "}"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(value)


def canonical_row(values: Sequence[Any]) -> str:
    """Одна строка в канонизированном JSON-виде (без переводов строк внутри)."""
    return json.dumps([_canonical_cell(value) for value in values], ensure_ascii=False, separators=(",", ":"))


def digest_ordered_rows(rows: Iterable[Sequence[Any]]) -> tuple[int, str]:
    """SHA-256 строк, идущих в заданном порядке (например, по полному PK)."""
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        line = canonical_row(row)
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
        count += 1
    return count, digest.hexdigest()


def digest_unordered_rows(rows: Iterable[Sequence[Any]]) -> tuple[int, str]:
    """SHA-256 отсортированного набора хешей строк с учётом повторов."""
    row_hashes: list[str] = []
    for row in rows:
        line = canonical_row(row)
        row_hashes.append(hashlib.sha256(line.encode("utf-8")).hexdigest())
    row_hashes.sort()
    digest = hashlib.sha256()
    for row_hash in row_hashes:
        digest.update(row_hash.encode("ascii"))
        digest.update(b"\n")
    return len(row_hashes), digest.hexdigest()


def list_tables(conn: Connection, schema: str) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relkind IN ('r', 'p')
            ORDER BY c.relname
            """
        ),
        {"schema": schema},
    ).scalars()
    return [str(name) for name in rows]


def table_columns(conn: Connection, schema: str, table: str) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT a.attname
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relname = :table
              AND a.attnum > 0 AND NOT a.attisdropped
            ORDER BY a.attnum
            """
        ),
        {"schema": schema, "table": table},
    ).scalars()
    return [str(name) for name in rows]


def primary_key_columns(conn: Connection, schema: str, table: str) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT a.attname
            FROM pg_index i
            JOIN pg_class c ON c.oid = i.indrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
            WHERE i.indisprimary AND n.nspname = :schema AND c.relname = :table
            ORDER BY k.ord
            """
        ),
        {"schema": schema, "table": table},
    ).scalars()
    return [str(name) for name in rows]


def table_fingerprint(
    conn: Connection,
    schema: str,
    table: str,
    *,
    columns: Sequence[str] | None = None,
    pk_columns: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Считает строки и SHA-256 таблицы, не загружая значения в отчёт."""
    cols = list(columns) if columns is not None else table_columns(conn, schema, table)
    pk = list(pk_columns) if pk_columns is not None else primary_key_columns(conn, schema, table)
    select_list = ", ".join(f"{quote_ident(col)}::text" for col in cols)
    query = f"SELECT {select_list} FROM {quote_ident(schema)}.{quote_ident(table)}"
    if pk:
        order_list = ", ".join(quote_ident(col) for col in pk)
        query += f" ORDER BY {order_list}"

    statement = text(query).execution_options(stream_results=True)
    result = conn.execute(statement)
    try:
        if pk:
            rows, digest = digest_ordered_rows(result)
        else:
            rows, digest = digest_unordered_rows(result)
    finally:
        result.close()

    return {
        "rows": rows,
        "sha256": digest,
        "has_pk": bool(pk),
        "pk": pk,
        "columns": cols,
    }


def snapshot_tables(
    conn: Connection,
    schema: str = "public",
    excluded_tables: Sequence[str] = DEFAULT_EXCLUDED_TABLES,
) -> dict[str, dict[str, Any]]:
    excluded = set(excluded_tables)
    result: dict[str, dict[str, Any]] = {}
    for table in list_tables(conn, schema):
        if table in excluded:
            continue
        result[table] = table_fingerprint(conn, schema, table)
    return result


def snapshot_sequences(conn: Connection, schema: str = "public") -> dict[str, dict[str, Any]]:
    names = [
        str(name)
        for name in conn.execute(
            text(
                """
                SELECT c.relname
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = :schema AND c.relkind = 'S'
                ORDER BY c.relname
                """
            ),
            {"schema": schema},
        ).scalars()
    ]
    result: dict[str, dict[str, Any]] = {}
    for name in names:
        row = conn.execute(
            text(f"SELECT last_value, is_called FROM {quote_ident(schema)}.{quote_ident(name)}")
        ).one()
        result[name] = {"last_value": int(row[0]), "is_called": bool(row[1])}
    return result


def snapshot_bytea(conn: Connection, schema: str = "public") -> dict[str, dict[str, Any]]:
    columns = conn.execute(
        text(
            """
            SELECT c.relname AS table_name, a.attname AS column_name
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_type t ON t.oid = a.atttypid
            WHERE n.nspname = :schema
              AND c.relkind IN ('r', 'p')
              AND t.typname = 'bytea'
              AND a.attnum > 0 AND NOT a.attisdropped
            ORDER BY c.relname, a.attname
            """
        ),
        {"schema": schema},
    ).all()
    result: dict[str, dict[str, Any]] = {}
    for table_name, column_name in columns:
        table = str(table_name)
        column = str(column_name)
        table_ref = f"{quote_ident(schema)}.{quote_ident(table)}"
        column_ref = quote_ident(column)
        total = int(conn.execute(text(f"SELECT count(*) FROM {table_ref}")).scalar_one())
        values = [
            (int(length), str(digest))
            for length, digest in conn.execute(
                text(
                    f"SELECT octet_length({column_ref}), encode(sha256({column_ref}), 'hex') "
                    f"FROM {table_ref} WHERE {column_ref} IS NOT NULL"
                )
            ).all()
        ]
        values.sort()
        combined = hashlib.sha256()
        for length, digest in values:
            combined.update(f"{length}:{digest}\n".encode("ascii"))
        result[f"{table}.{column}"] = {
            "non_null": len(values),
            "null": total - len(values),
            "total_bytes": sum(length for length, _digest in values),
            "sha256": combined.hexdigest(),
            "values": [{"length": length, "sha256": digest} for length, digest in values],
        }
    return result


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return str(value)


def _query_rows(conn: Connection, sql: str) -> list[list[Any]]:
    return [[_json_value(value) for value in row] for row in conn.execute(text(sql)).all()]


def _query_scalar(conn: Connection, sql: str) -> Any:
    return _json_value(conn.execute(text(sql)).scalar_one())


def snapshot_aggregates(conn: Connection, schema: str = "public") -> dict[str, Any]:
    """Контрольные агрегаты по данным без персональных значений."""
    tables = set(list_tables(conn, schema))
    required = {
        "seasons",
        "applications",
        "users",
        "stage_decisions",
        "interview_bookings",
        "interview_slots",
        "assessment_invites",
        "assessment_sessions",
        "participation",
        "notification_deliveries",
        "notifications",
        "message_threads",
        "messages",
        "push_subscriptions",
        "review_scores",
        "reviews",
        "criteria",
        "markers",
        "game_results",
        "quiz_attempts",
        "daily_solutions",
        "final_decision_comments",
        "site_contents",
        "site_images",
        "uploads",
        "submissions",
    }
    missing = sorted(required - tables)
    if missing:
        return {"available": False, "missing_tables": missing}

    prefix = f"{quote_ident(schema)}."
    t = {name: prefix + quote_ident(name) for name in required}

    aggregates: dict[str, Any] = {
        "seasons": {
            "total": _query_scalar(conn, f"SELECT count(*) FROM {t['seasons']}"),
            "rows": _query_rows(
                conn,
                f"""
                SELECT s.slug, s.year, s."isCurrent",
                       count(a.id) AS applications,
                       count(a.id) FILTER (WHERE a.status = 'SUBMITTED') AS submitted
                FROM {t['seasons']} s
                LEFT JOIN {t['applications']} a ON a."seasonId" = s.id
                GROUP BY s.id, s.slug, s.year, s."isCurrent"
                ORDER BY s.slug NULLS FIRST, s.year NULLS FIRST
                """,
            ),
        },
        "statuses": {
            "users": _query_rows(
                conn,
                f'SELECT "status", count(*) FROM {t["users"]} GROUP BY 1 ORDER BY 1',
            ),
            "users_owner": _query_rows(
                conn,
                f'SELECT "isOwner", count(*) FROM {t["users"]} GROUP BY 1 ORDER BY 1',
            ),
            "applications": _query_rows(
                conn,
                f'SELECT "status", count(*) FROM {t["applications"]} GROUP BY 1 ORDER BY 1',
            ),
        },
        "decisions": _query_rows(
            conn,
            f"""
            SELECT "stageKind", "outcome", ("publishedAt" IS NOT NULL) AS published, count(*)
            FROM {t['stage_decisions']}
            GROUP BY 1, 2, 3
            ORDER BY 1, 2, 3
            """,
        ),
        "bookings": {
            "bookings": _query_rows(
                conn,
                f"""
                SELECT count(*),
                       count(*) FILTER (WHERE "cancelledAt" IS NULL),
                       count(*) FILTER (WHERE "cancelledAt" IS NOT NULL)
                FROM {t['interview_bookings']}
                """,
            ),
            "slots": _query_rows(
                conn,
                f"""
                SELECT count(*),
                       count(*) FILTER (WHERE "archivedAt" IS NOT NULL),
                       coalesce(sum(capacity), 0)
                FROM {t['interview_slots']}
                """,
            ),
            "assessment_invites": _query_rows(
                conn,
                f"""
                SELECT "answer", "attended", "reserveQueued", count(*)
                FROM {t['assessment_invites']}
                GROUP BY 1, 2, 3
                ORDER BY 1 NULLS FIRST, 2, 3
                """,
            ),
            "assessment_sessions": _query_scalar(conn, f"SELECT count(*) FROM {t['assessment_sessions']}"),
        },
        "attendance": {
            "assessment": _query_rows(
                conn,
                f"""
                SELECT "answer", "attended", count(*)
                FROM {t['assessment_invites']}
                GROUP BY 1, 2
                ORDER BY 1 NULLS FIRST, 2
                """,
            ),
            "participation": _query_rows(
                conn,
                f"""
                SELECT "attending", ("submittedAt" IS NOT NULL) AS submitted, count(*)
                FROM {t['participation']}
                GROUP BY 1, 2
                ORDER BY 1 NULLS FIRST, 2
                """,
            ),
        },
        "queues": {
            "deliveries_by_channel_status": _query_rows(
                conn,
                f"""
                SELECT "channel", "status", count(*)
                FROM {t['notification_deliveries']}
                GROUP BY 1, 2
                ORDER BY 1, 2
                """,
            ),
            "deliveries_totals": _query_rows(
                conn,
                f"""
                SELECT count(*), coalesce(sum("attempts"), 0),
                       count(*) FILTER (WHERE "status" = 'PENDING')
                FROM {t['notification_deliveries']}
                """,
            ),
            "notifications": _query_rows(
                conn,
                f'SELECT count(*), count(*) FILTER (WHERE "readAt" IS NOT NULL) FROM {t["notifications"]}',
            ),
            "message_threads": _query_scalar(conn, f"SELECT count(*) FROM {t['message_threads']}"),
            "messages": _query_scalar(conn, f"SELECT count(*) FROM {t['messages']}"),
            "push_subscriptions": _query_scalar(conn, f"SELECT count(*) FROM {t['push_subscriptions']}"),
        },
        "scores": {
            "by_stage": _query_rows(
                conn,
                f"""
                SELECT c."stageKind", count(*), coalesce(sum(rs.score), 0),
                       coalesce(min(rs.score), 0), coalesce(max(rs.score), 0)
                FROM {t['review_scores']} rs
                JOIN {t['reviews']} r ON r.id = rs."reviewId"
                JOIN {t['criteria']} c ON c.id = rs."criterionId"
                GROUP BY 1
                ORDER BY 1
                """,
            ),
            "reviews": _query_rows(
                conn,
                f"""
                SELECT "stageKind", count(*),
                       count(*) FILTER (WHERE comment IS NOT NULL AND comment <> '')
                FROM {t['reviews']}
                GROUP BY 1
                ORDER BY 1
                """,
            ),
            "criteria": _query_scalar(conn, f"SELECT count(*) FROM {t['criteria']}"),
            "markers": _query_scalar(conn, f"SELECT count(*) FROM {t['markers']}"),
            "game_results": _query_rows(
                conn, f'SELECT count(*), coalesce(sum(score), 0) FROM {t["game_results"]}'
            ),
            "quiz_attempts": _query_rows(
                conn,
                f'SELECT count(*), coalesce(sum(score), 0), coalesce(sum(total), 0) FROM {t["quiz_attempts"]}',
            ),
            "daily_solutions": _query_scalar(conn, f"SELECT count(*) FROM {t['daily_solutions']}"),
        },
        "publications": {
            "decisions": _query_rows(
                conn,
                f"""
                SELECT "stageKind", "outcome", count(*)
                FROM {t['stage_decisions']}
                WHERE "publishedAt" IS NOT NULL
                GROUP BY 1, 2
                ORDER BY 1, 2
                """,
            ),
            "final_comments": _query_scalar(conn, f"SELECT count(*) FROM {t['final_decision_comments']}"),
            "site_contents": _query_scalar(conn, f"SELECT count(*) FROM {t['site_contents']}"),
            "site_images": _query_scalar(conn, f"SELECT count(*) FROM {t['site_images']}"),
        },
        "files": {
            "uploads": _query_rows(
                conn, f'SELECT count(*), coalesce(sum(size), 0) FROM {t["uploads"]}'
            ),
            "submissions": _query_rows(
                conn,
                f'SELECT count(*), count(*) FILTER (WHERE "uploadId" IS NOT NULL) FROM {t["submissions"]}',
            ),
            "avatars": _query_scalar(
                conn, f'SELECT count(*) FROM {t["users"]} WHERE "avatarKey" IS NOT NULL'
            ),
        },
    }
    return {"available": True, **aggregates}


def snapshot_from_connection(
    conn: Connection,
    *,
    schema: str = "public",
    excluded_tables: Sequence[str] = DEFAULT_EXCLUDED_TABLES,
) -> dict[str, Any]:
    settings = apply_serialization_settings(conn)
    db_row = conn.execute(text("SELECT current_database(), current_setting('server_version')")).one()
    tables = snapshot_tables(conn, schema, excluded_tables)
    sequences = snapshot_sequences(conn, schema)
    bytea = snapshot_bytea(conn, schema)
    aggregates = snapshot_aggregates(conn, schema)
    return {
        "database": str(db_row[0]),
        "server_version": str(db_row[1]),
        "settings": settings,
        "tables": tables,
        "sequences": sequences,
        "bytea": bytea,
        "aggregates": aggregates,
    }


def snapshot_database(
    url: str,
    *,
    schema: str = "public",
    excluded_tables: Sequence[str] = DEFAULT_EXCLUDED_TABLES,
) -> dict[str, Any]:
    engine: Engine = create_engine(normalize_database_url(url), pool_pre_ping=True)
    try:
        with engine.connect() as conn, conn.begin():
            return snapshot_from_connection(conn, schema=schema, excluded_tables=excluded_tables)
    finally:
        engine.dispose()


def _diff_paths(source: Any, target: Any, path: str, out: list[str], limit: int = 200) -> None:
    if len(out) >= limit:
        return
    if type(source) is not type(target):
        out.append(path)
        return
    if isinstance(source, dict):
        for key in sorted(set(source) | set(target)):
            child = f"{path}.{key}"
            if key not in source or key not in target:
                out.append(child)
            else:
                _diff_paths(source[key], target[key], child, out, limit)
            if len(out) >= limit:
                return
        return
    if isinstance(source, list):
        if len(source) != len(target):
            out.append(f"{path}[len]")
        for index, (left, right) in enumerate(zip(source, target, strict=False)):
            _diff_paths(left, right, f"{path}[{index}]", out, limit)
            if len(out) >= limit:
                return
        return
    if source != target:
        out.append(path)


def compare_snapshots(source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    mismatches: list[str] = []

    table_names = sorted(set(source["tables"]) | set(target["tables"]))
    tables_report: dict[str, Any] = {}
    for name in table_names:
        left = source["tables"].get(name)
        right = target["tables"].get(name)
        same = (
            left is not None
            and right is not None
            and left["rows"] == right["rows"]
            and left["sha256"] == right["sha256"]
            and left["has_pk"] == right["has_pk"]
            and left["pk"] == right["pk"]
            and left["columns"] == right["columns"]
        )
        tables_report[name] = {"match": same, "source": left, "target": right}
        if not same:
            mismatches.append(f"table:{name}")

    sequence_names = sorted(set(source["sequences"]) | set(target["sequences"]))
    sequences_report: dict[str, Any] = {}
    for name in sequence_names:
        left = source["sequences"].get(name)
        right = target["sequences"].get(name)
        same = left is not None and right is not None and left == right
        sequences_report[name] = {"match": same, "source": left, "target": right}
        if not same:
            mismatches.append(f"sequence:{name}")

    bytea_names = sorted(set(source["bytea"]) | set(target["bytea"]))
    bytea_report: dict[str, Any] = {}
    for name in bytea_names:
        left = source["bytea"].get(name)
        right = target["bytea"].get(name)
        same = left is not None and right is not None and left == right
        bytea_report[name] = {"match": same, "source": left, "target": right}
        if not same:
            mismatches.append(f"bytea:{name}")

    aggregates_same = source["aggregates"] == target["aggregates"]
    aggregate_differences: list[str] = []
    if not aggregates_same:
        _diff_paths(source["aggregates"], target["aggregates"], "$", aggregate_differences)
        mismatches.append("aggregates")

    settings_same = source["settings"] == target["settings"]
    if not settings_same:
        mismatches.append("settings")

    return {
        "ok": not mismatches,
        "mismatches": mismatches,
        "settings": {
            "match": settings_same,
            "source": source["settings"],
            "target": target["settings"],
        },
        "tables": tables_report,
        "sequences": sequences_report,
        "bytea": bytea_report,
        "aggregates": {
            "match": aggregates_same,
            "differences": aggregate_differences,
            "source": source["aggregates"],
            "target": target["aggregates"],
        },
        "meta": {
            "source": {"database": source["database"], "server_version": source["server_version"]},
            "target": {"database": target["database"], "server_version": target["server_version"]},
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# Сверка снимков PostgreSQL")
    lines.append("")
    lines.append(f"Итог: {'OK — расхождений нет' if report['ok'] else 'FAIL — найдены расхождения'}")
    if report["mismatches"]:
        lines.append("")
        lines.append("Расхождения: " + ", ".join(f"`{item}`" for item in report["mismatches"]))
    lines.append("")
    lines.append("## Таблицы")
    lines.append("")
    lines.append("| Таблица | Строк (источник) | Строк (цель) | SHA-256 (источник) | SHA-256 (цель) | Совпало |")
    lines.append("|---|---:|---:|---|---|---|")
    for name, info in report["tables"].items():
        left = info["source"] or {}
        right = info["target"] or {}
        lines.append(
            f"| `{name}` | {left.get('rows', '—')} | {right.get('rows', '—')} | "
            f"`{left.get('sha256', '—')}` | `{right.get('sha256', '—')}` | "
            f"{'да' if info['match'] else 'НЕТ'} |"
        )
    lines.append("")
    lines.append("## Последовательности")
    lines.append("")
    lines.append("| Последовательность | Источник | Цель | Совпало |")
    lines.append("|---|---|---|---|")
    for name, info in report["sequences"].items():
        left = info["source"]
        right = info["target"]
        lines.append(
            f"| `{name}` | `{json.dumps(left, ensure_ascii=False)}` | "
            f"`{json.dumps(right, ensure_ascii=False)}` | {'да' if info['match'] else 'НЕТ'} |"
        )
    lines.append("")
    lines.append("## BYTEA")
    lines.append("")
    lines.append("| Поле | Не NULL | Байт | SHA-256 (источник) | SHA-256 (цель) | Совпало |")
    lines.append("|---|---:|---:|---|---|---|")
    for name, info in report["bytea"].items():
        left = info["source"] or {}
        right = info["target"] or {}
        lines.append(
            f"| `{name}` | {left.get('non_null', '—')} | {left.get('total_bytes', '—')} | "
            f"`{left.get('sha256', '—')}` | `{right.get('sha256', '—')}` | "
            f"{'да' if info['match'] else 'НЕТ'} |"
        )
    lines.append("")
    lines.append("## Агрегаты")
    lines.append("")
    aggregate_status = "Совпали: " + ("да" if report["aggregates"]["match"] else "НЕТ")
    if report["aggregates"]["differences"]:
        aggregate_status += "; различия: " + ", ".join(
            f"`{item}`" for item in report["aggregates"]["differences"]
        )
    lines.append(aggregate_status)
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(report["aggregates"]["source"], ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def _safe_error(exc: BaseException) -> str:
    message = str(exc)
    message = re.sub(r"://([^:/@\s]+):([^@\s]+)@", r"://\1:***@", message)
    return f"{type(exc).__name__}: {message}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Сверка двух снимков PostgreSQL по таблицам, последовательностям, BYTEA и агрегатам.",
        epilog="Коды возврата: 0 — совпало, 1 — есть расхождения, 2 — ошибка запуска/подключения.",
    )
    parser.add_argument("source", help="DATABASE_URL источника (старая база / снимок)")
    parser.add_argument("target", help="DATABASE_URL цели (восстановленная копия)")
    parser.add_argument("--schema", default="public", help="Схема PostgreSQL (по умолчанию public)")
    parser.add_argument(
        "--exclude-table",
        action="append",
        dest="exclude_tables",
        help="Не сравнивать таблицу (можно повторять; по умолчанию исключена alembic_version)",
    )
    parser.add_argument("--format", choices=("json", "markdown"), default="json", help="Формат отчёта")
    parser.add_argument("--output", type=Path, help="Файл отчёта (по умолчанию stdout)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    excluded = tuple(args.exclude_tables) if args.exclude_tables else DEFAULT_EXCLUDED_TABLES
    try:
        source = snapshot_database(args.source, schema=args.schema, excluded_tables=excluded)
        target = snapshot_database(args.target, schema=args.schema, excluded_tables=excluded)
    except (SQLAlchemyError, OSError, ValueError) as exc:
        print(f"Ошибка подключения/чтения: {_safe_error(exc)}", file=sys.stderr)
        return 2

    report = compare_snapshots(source, target)
    report["schema"] = args.schema
    report["excluded_tables"] = list(excluded)
    if args.format == "markdown":
        rendered = render_markdown(report)
    else:
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
