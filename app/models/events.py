"""То, что раньше делал клиент Prisma.

- @default(cuid()) → CUID v1 генерируется перед вставкой;
- @updatedAt → значение выставляется при вставке и при каждом обновлении.

События висят на общей Base и наследуются всеми моделями, поэтому не нужно
трогать 52 класса.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Mapper

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.db.base import Base


@event.listens_for(Base, "before_insert", propagate=True)
def _fill_defaults(_mapper: Mapper[Any], _connection: Any, target: Any) -> None:
    if hasattr(target, "id") and getattr(target, "id", None) is None:
        target.id = new_cuid()
    if hasattr(target, "updatedAt") and getattr(target, "updatedAt", None) is None:
        target.updatedAt = utcnow()


@event.listens_for(Base, "before_update", propagate=True)
def _touch_updated_at(_mapper: Mapper[Any], _connection: Any, target: Any) -> None:
    if hasattr(target, "updatedAt"):
        target.updatedAt = utcnow()
