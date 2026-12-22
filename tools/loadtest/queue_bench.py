"""Замер разбора синтетической очереди уведомлений.

Обрабатываются только доставки пользователей домена ``@loadtest.local``:
реальные строки очереди не читаются и не меняются. Внешние отправки не
выполняются — проверяется скорость транзакций «выбрать пачку → отметить
SENT», как у worker, но без сети.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import make_url

from tools.loadtest.scenarios import SYNTHETIC_DOMAIN


def normalize_database_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def is_local_database_url(url: str) -> bool:
    try:
        parsed = make_url(normalize_database_url(url))
    except Exception:
        return False
    return parsed.host in (None, "localhost", "127.0.0.1", "::1") or str(parsed.host).startswith("/")


def drain_synthetic_queue(
    database_url: str,
    *,
    limit: int = 1000,
    batch_size: int = 100,
    domain: str = SYNTHETIC_DOMAIN,
) -> dict[str, Any]:
    """Отмечает SENT доставки только синтетических пользователей и считает скорость."""
    if limit <= 0 or batch_size <= 0:
        raise ValueError("limit и batch_size должны быть положительными")
    engine = create_engine(normalize_database_url(database_url), pool_pre_ping=True)
    pattern = f"%@{domain}"
    processed = 0
    batches = 0
    started = time.perf_counter()
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(text("SET LOCAL TimeZone TO 'UTC'"))
            remaining = limit
            while remaining > 0:
                size = min(batch_size, remaining)
                ids: Sequence[str] = [
                    str(row[0])
                    for row in conn.execute(
                        text(
                            """
                                SELECT d.id
                                FROM notification_deliveries d
                                JOIN users u ON u.id = d."userId"
                                WHERE d.status = 'PENDING' AND u.email LIKE :pattern
                                ORDER BY d."scheduledAt", d.id
                                LIMIT :size
                                """
                        ),
                        {"pattern": pattern, "size": size},
                    ).all()
                ]
                if not ids:
                    break
                statement = text(
                    """
                        UPDATE notification_deliveries
                        SET status = 'SENT', attempts = attempts + 1, "sentAt" = :now
                        WHERE id IN :ids AND status = 'PENDING'
                        """
                ).bindparams(bindparam("ids", expanding=True))
                result = conn.execute(
                    statement,
                    {"ids": list(ids), "now": datetime.now(UTC).replace(tzinfo=None)},
                )
                updated = int(result.rowcount or 0)
                batches += 1
                processed += updated
                remaining -= len(ids)
                if updated == 0:
                    break
    finally:
        engine.dispose()
    elapsed = max(time.perf_counter() - started, 1e-9)
    return {
        "processed": processed,
        "batches": batches,
        "elapsed_seconds": round(elapsed, 4),
        "rows_per_second": round(processed / elapsed, 2),
        "domain": domain,
    }
