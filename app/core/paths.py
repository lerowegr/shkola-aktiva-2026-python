"""Пути файлового хранилища.

Загруженные файлы лежат вне public/ и раздаются только обработчиками с
проверкой прав. Каталог задаётся UPLOADS_DIR.
"""

from __future__ import annotations

import os
from pathlib import Path


def uploads_dir() -> Path:
    return Path(os.environ.get("UPLOADS_DIR", "uploads")).resolve()
