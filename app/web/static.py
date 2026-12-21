"""Раздача hashed-ассетов Vite, публичной статики и старых файлов Nuxt.

Все ответы получают явный Content-Type и Cache-Control:
- `/assets/*` (сборка Vite) — `public, max-age=31536000, immutable`;
- `/sw.js`, `/manifest.webmanifest`, `/offline.html` — `no-cache`;
- публичные картинки/шрифты/иконки — короткий публичный кеш;
- старые `/_nuxt/*` и `/_fonts/*` из read-only каталога прошлого релиза
  (LEGACY_PUBLIC_DIR) — доступны на переходный период.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STAFF_STATIC_DIR = PROJECT_ROOT / "app" / "static" / "staff"

IMMUTABLE = "public, max-age=31536000, immutable"
NO_CACHE = "no-cache"
PUBLIC_CACHE = "public, max-age=86400"

CONTENT_TYPES: dict[str, str] = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
}


def content_type_for(path: Path) -> str:
    return CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")


def _safe_file(root: Path, relative: str) -> Path | None:
    if not relative or "\x00" in relative:
        return None
    try:
        root_resolved = root.resolve()
        candidate = (root / relative).resolve()
        candidate.relative_to(root_resolved)
    except (OSError, ValueError):
        return None
    return candidate if candidate.is_file() else None


def _response(path: Path, cache_control: str) -> FileResponse:
    return FileResponse(
        path,
        headers={"Cache-Control": cache_control, "Content-Type": content_type_for(path)},
        content_disposition_type="inline",
    )


def _serve(roots: tuple[Path, ...], relative: str, cache_control: str) -> FileResponse:
    for root in roots:
        if not root.exists():
            continue
        found = _safe_file(root, relative)
        if found is not None:
            return _response(found, cache_control)
    raise HTTPException(status_code=404, detail="Файл не найден.")


def create_static_router(
    *,
    public_dir: Path | str,
    dist_dir: Path | str,
    legacy_dir: Path | str | None = None,
) -> APIRouter:
    public_root = Path(public_dir)
    dist_root = Path(dist_dir)
    legacy_root = Path(legacy_dir) if legacy_dir is not None else None
    public_roots = (dist_root, public_root)
    router = APIRouter(include_in_schema=False)

    @router.get("/assets/{asset_path:path}")
    def vite_asset(asset_path: str) -> FileResponse:
        return _serve((dist_root / "assets",), asset_path, IMMUTABLE)

    @router.get("/sw.js")
    def service_worker() -> FileResponse:
        return _serve((dist_root,), "sw.js", NO_CACHE)

    @router.get("/manifest.webmanifest")
    def web_manifest() -> FileResponse:
        return _serve((dist_root, public_root), "manifest.webmanifest", NO_CACHE)

    @router.get("/offline.html")
    def offline_page() -> FileResponse:
        return _serve(public_roots, "offline.html", NO_CACHE)

    @router.get("/favicon-32.png")
    def favicon() -> FileResponse:
        return _serve(public_roots, "favicon-32.png", PUBLIC_CACHE)

    @router.get("/icons/{file_path:path}")
    def icons(file_path: str) -> FileResponse:
        return _serve(public_roots, f"icons/{file_path}", PUBLIC_CACHE)

    @router.get("/fonts/{file_path:path}")
    def fonts(file_path: str) -> FileResponse:
        return _serve(public_roots, f"fonts/{file_path}", PUBLIC_CACHE)

    @router.get("/brand/{file_path:path}")
    def brand(file_path: str) -> FileResponse:
        return _serve(public_roots, f"brand/{file_path}", PUBLIC_CACHE)

    @router.get("/participation/{file_path:path}")
    def participation(file_path: str) -> FileResponse:
        return _serve(public_roots, f"participation/{file_path}", PUBLIC_CACHE)

    @router.get("/static/staff/{file_path:path}")
    def staff_static(file_path: str) -> FileResponse:
        return _serve((STAFF_STATIC_DIR,), file_path, PUBLIC_CACHE)

    @router.get("/_nuxt/{file_path:path}")
    def legacy_nuxt(file_path: str) -> FileResponse:
        if legacy_root is None:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        return _serve((legacy_root / "_nuxt",), file_path, IMMUTABLE)

    @router.get("/_fonts/{file_path:path}")
    def legacy_fonts(file_path: str) -> FileResponse:
        if legacy_root is None:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        return _serve((legacy_root / "_fonts",), file_path, IMMUTABLE)

    return router
