"""Все модели платформы.

Файл `_generated.py` получен интроспекцией эталонной схемы PostgreSQL
(sqlacodegen) и вручную приведён к общей Base; имена таблиц, колонок и
ограничений сохранены. Он не редактируется автогенератором Alembic.
"""

from app.db.base import Base
from app.models import events  # noqa: F401 - регистрирует CUID и updatedAt
from app.models._generated import *  # noqa: F403

__all__ = ["Base"]
