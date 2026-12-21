from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.tests.web.helpers import make_fixture
from app.web.static import _safe_file, create_static_router
from app.web.templating import PROJECT_ROOT

EXPECTED_MANIFEST: dict[str, object] = {
    "name": "Школа Актива 2026",
    "short_name": "Школа Актива",
    "description": "Отбор в Школу Актива: анкета, задания, собеседование и новости.",
    "start_url": "/cabinet",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#252525",
    "theme_color": "#252525",
    "lang": "ru",
    "dir": "ltr",
    "icons": [
        {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    "shortcuts": [
        {"name": "Анкета", "url": "/cabinet/application"},
        {"name": "Сообщения", "url": "/cabinet/messages"},
    ],
}


def _static_client(fixture: object) -> TestClient:
    app = FastAPI()
    from app.tests.web.helpers import WebFixture

    assert isinstance(fixture, WebFixture)
    app.include_router(
        create_static_router(public_dir=fixture.public, dist_dir=fixture.dist, legacy_dir=fixture.legacy)
    )
    return TestClient(app)


def test_manifest_matches_old_pwa_exactly() -> None:
    source = json.loads((PROJECT_ROOT / "frontend" / "pwa" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert source == EXPECTED_MANIFEST
    assert "id" not in source
    assert source["start_url"] == "/cabinet"
    assert source["scope"] == "/"
    assert [icon["src"] for icon in source["icons"]] == [
        "/icons/icon-192.png",
        "/icons/icon-512.png",
        "/icons/maskable-512.png",
    ]


def test_static_assets_headers_and_mime(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    client = _static_client(fixture)

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers["content-type"].startswith("application/javascript")
    assert sw.headers["cache-control"] == "no-cache"

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.headers["cache-control"] == "no-cache"

    offline = client.get("/offline.html")
    assert offline.status_code == 200
    assert offline.headers["content-type"] == "text/html; charset=utf-8"
    assert "#252525" in offline.text
    assert "Нет связи" in offline.text
    assert "Попробовать ещё раз" in offline.text
    assert "location.reload()" in offline.text
    assert "http://" not in offline.text and "https://" not in offline.text

    icon = client.get("/icons/icon-192.png")
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/png"

    font = client.get("/fonts/konkovo.woff2")
    assert font.status_code == 200
    assert font.headers["content-type"] == "font/woff2"

    og = client.get("/brand/og.jpg")
    assert og.status_code == 200
    assert og.headers["content-type"] == "image/jpeg"

    consent = client.get("/participation/parent-consent.docx")
    assert consent.status_code == 200
    assert consent.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    favicon = client.get("/favicon-32.png")
    assert favicon.status_code == 200
    assert favicon.headers["content-type"] == "image/png"

    js = client.get("/assets/landing-abc.js")
    assert js.status_code == 200
    assert js.headers["content-type"].startswith("application/javascript")
    assert js.headers["cache-control"] == "public, max-age=31536000, immutable"

    css = client.get("/assets/main-abc.css")
    assert css.status_code == 200
    assert css.headers["content-type"] == "text/css; charset=utf-8"
    assert css.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_legacy_nuxt_and_fonts_are_served(tmp_path: Path) -> None:
    fixture = make_fixture(tmp_path)
    client = _static_client(fixture)

    old_js = client.get("/_nuxt/app.123.js")
    assert old_js.status_code == 200
    assert old_js.headers["content-type"].startswith("application/javascript")
    assert old_js.headers["cache-control"] == "public, max-age=31536000, immutable"

    old_font = client.get("/_fonts/old.woff2")
    assert old_font.status_code == 200
    assert old_font.headers["content-type"] == "font/woff2"

    assert client.get("/_nuxt/missing.js").status_code == 404
    assert client.get("/_fonts/missing.woff2").status_code == 404

    without_legacy = FastAPI()
    without_legacy.include_router(
        create_static_router(public_dir=fixture.public, dist_dir=fixture.dist, legacy_dir=None)
    )
    assert TestClient(without_legacy).get("/_nuxt/app.123.js").status_code == 404


def test_safe_file_blocks_traversal(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (root / "ok.txt").write_text("ok", encoding="utf-8")
    assert _safe_file(root, "ok.txt") == (root / "ok.txt").resolve()
    assert _safe_file(root, "../secret.txt") is None
    assert _safe_file(root, "/etc/passwd") is None
    assert _safe_file(root, "missing.txt") is None


def test_repo_assets_and_pwa_invariants() -> None:
    css = (PROJECT_ROOT / "frontend" / "src" / "styles" / "main.css").read_text(encoding="utf-8")
    assert '@import "tailwindcss";' in css
    assert "@theme static" in css
    for token in (
        "--color-brand-green: #2ce718;",
        "--color-brand-green-soft: #c6ffa8;",
        "--color-brand-purple: #be2aff;",
        "--color-brand-purple-soft: #e9b6ff;",
        "--color-brand-orange: #ff8511;",
        "--color-brand-orange-soft: #ffdbac;",
        "--color-brand-blue: #1c63ff;",
        "--color-brand-blue-soft: #a7bfff;",
        "--color-brand-yellow: #ffcc00;",
        "--color-brand-yellow-soft: #fff2bb;",
        "--color-brand-black: #252525;",
        "--color-brand-white: #fdfdfb;",
        "--color-brand-red: #f60301;",
        "--color-brand-red-soft: #ffa9a8;",
        "--color-ink: #252525;",
        "--color-ink-soft: #5c5c5c;",
        "--color-paper: #fdfdfb;",
        "--color-card: #ffffff;",
        "--color-line: #e6e6e1;",
        "--color-accent: #1c63ff;",
        "--color-accent-ink: #ffffff;",
        "--color-lime: #c6ffa8;",
        "--color-danger: #d40000;",
        "--color-ok: #0f7a08;",
        "--font-sans:",
        "--font-display:",
        "--font-serif:",
        "--font-script:",
        "--font-retro:",
    ):
        assert token in css, token
    assert "fonts.googleapis.com" not in css
    assert "font-display: swap" in css
    assert ".font-display" in css and "font-synthesis: none" in css
    assert ".landing-button" in css and ".staff-page-enter-active" in css

    public = PROJECT_ROOT / "frontend" / "public"
    for relative in (
        "fonts/konkovo.woff2",
        "fonts/retrogression.woff2",
        "fonts/bickham-script-one.woff2",
        "fonts/cormorant-cyrillic-normal.woff2",
        "fonts/cormorant-latin-normal.woff2",
        "fonts/cormorant-cyrillic-italic.woff2",
        "fonts/cormorant-latin-italic.woff2",
        "fonts/inter-cyrillic.woff2",
        "fonts/inter-latin.woff2",
        "icons/icon-192.png",
        "icons/icon-512.png",
        "icons/maskable-512.png",
        "icons/apple-touch-icon.png",
        "favicon-32.png",
        "offline.html",
        "participation/parent-consent.docx",
        "brand/og.jpg",
        "brand/logo-sticker.webp",
        "brand/logo-sticker-short.webp",
        "brand/textures/tiles.webp",
        "brand/stickers/logo.webp",
        "brand/mascots/green.webp",
        "brand/objects/heart-pixel.webp",
    ):
        assert (public / relative).is_file(), relative

    offline = (public / "offline.html").read_text(encoding="utf-8")
    assert 'lang="ru"' in offline
    assert "viewport" in offline
    assert "background: #252525" in offline
    assert "location.reload()" in offline

    sw = (PROJECT_ROOT / "frontend" / "src" / "sw" / "sw.ts").read_text(encoding="utf-8")
    for marker in (
        "precacheAndRoute(self.__WB_MANIFEST)",
        "cleanupOutdatedCaches()",
        "SKIP_WAITING",
        "self.skipWaiting()",
        "NetworkOnly",
        "createHandlerBoundToURL(OFFLINE_URL)",
        "self.registration.showNotification",
        "safeUrl",
        "clientsClaim()",
    ):
        assert marker in sw, marker
    assert "cacheFirst" not in sw.lower()
    assert "staleWhileRevalidate" not in sw.lower()


def test_built_frontend_if_present() -> None:
    dist = PROJECT_ROOT / ".frontend-dist"
    if not (dist / "sw.js").is_file():
        return
    manifest = json.loads((dist / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest == EXPECTED_MANIFEST
    sw = (dist / "sw.js").read_text(encoding="utf-8")
    assert "__WB_MANIFEST" not in sw
    assert "offline.html" in sw
    assert "SKIP_WAITING" in sw
    assert "three-" not in sw
    assert "gsap-" not in sw
    assert "/api/" not in sw
    css_files = list((dist / "assets").glob("main-*.css"))
    assert css_files
    compiled = css_files[0].read_text(encoding="utf-8")
    assert "--color-brand-green:#2ce718" in compiled
    assert "--color-brand-red:#f60301" in compiled
    assert "--font-display:" in compiled
    assert "fonts.googleapis.com" not in compiled
    for name in ("landing", "test", "shared", "pwa"):
        found = False
        vite_manifest = json.loads((dist / ".vite" / "manifest.json").read_text(encoding="utf-8"))
        found = any(key == f"src/entries/{name}.ts" or key == name for key in vite_manifest)
        assert found, name
