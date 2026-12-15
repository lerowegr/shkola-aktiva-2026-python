"""Baseline: прикладная схема, эквивалентная 38 миграциям Prisma.

SQL снят с базы, построенной всеми Prisma-миграциями, через pg_dump
--schema-only. DML из семи миграций сюда не входит: на восстановленной базе
он уже применён, на пустой его воспроизводит сид (тикет 03).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-15
"""

from __future__ import annotations

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    from pathlib import Path

    sql = (Path(__file__).resolve().parents[1] / "baseline_schema.sql").read_text(encoding="utf-8")
    op.execute(sql)


def downgrade() -> None:
    # Откат боевой базы делается восстановлением снимка, а не DROP.
    if os.environ.get("ALEMBIC_ALLOW_DESTRUCTIVE") != "1":
        raise RuntimeError(
            "Откат baseline удаляет все таблицы. Разрешён только на не-боевой базе: "
            "задайте ALEMBIC_ALLOW_DESTRUCTIVE=1. Боевую базу восстанавливают из снимка."
        )
    op.execute("DROP SCHEMA public CASCADE")
    op.execute("CREATE SCHEMA public")
