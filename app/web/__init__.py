"""Веб-слой на Jinja2 + Vite: страницы, шаблоны, статика и заголовки.

Интегратору: в `app/main.py` после подключения API-роутеров вызвать
`include_web(app)`; при отсутствии собранного `.frontend-dist` приложение
намеренно не стартует (запустите `npm run build` в `frontend/`). Порядок
важен только для конфликтующих путей — у веб-роутера только `/`, `/test` и
статические префиксы, поэтому API-маршруты `/api/*` не перекрываются.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI

from app.web.headers import PrivateNoindexMiddleware
from app.web.pages import create_web_router
from app.web.static import create_static_router
from app.web.templating import (
    DEFAULT_PUBLIC_DIR,
    PROJECT_ROOT,
    FrontendManifestError,
    WebRenderer,
    frontend_dist_dir,
)


def legacy_public_dir() -> Path | None:
    raw = os.environ.get("LEGACY_PUBLIC_DIR")
    if raw:
        path = Path(raw)
        return path if path.is_absolute() else PROJECT_ROOT / path
    candidate = PROJECT_ROOT / "legacy-public"
    return candidate if candidate.is_dir() else None


def include_web(
    app: FastAPI,
    *,
    dist_dir: Path | str | None = None,
    public_dir: Path | str | None = None,
    legacy_dir: Path | str | None = None,
    require_manifest: bool = True,
) -> None:
    """Подключить страницы, статику, noindex и (опционально) проверить сборку."""
    resolved_dist = Path(dist_dir) if dist_dir is not None else frontend_dist_dir()
    renderer = WebRenderer(resolved_dist)
    if require_manifest:
        renderer.manifest.load()
        for required in ("sw.js", "manifest.webmanifest"):
            if not (resolved_dist / required).is_file():
                missing = resolved_dist / required
                raise FrontendManifestError(
                    f"Нет собранного клиента: отсутствует {missing}. Запустите `npm run build` в frontend/."
                )
    app.add_middleware(PrivateNoindexMiddleware)
    app.include_router(
        create_static_router(
            public_dir=public_dir if public_dir is not None else DEFAULT_PUBLIC_DIR,
            dist_dir=resolved_dist,
            legacy_dir=legacy_dir if legacy_dir is not None else legacy_public_dir(),
        )
    )
    app.include_router(create_web_router(renderer))


__all__ = [
    "FrontendManifestError",
    "PrivateNoindexMiddleware",
    "WebRenderer",
    "frontend_dist_dir",
    "include_web",
    "legacy_public_dir",
]
