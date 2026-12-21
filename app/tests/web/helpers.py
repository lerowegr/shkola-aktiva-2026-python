"""Общие фикстуры для тестов веб-слоя (без PostgreSQL)."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.domain.users.actor import CurrentUser
from app.web.headers import PrivateNoindexMiddleware
from app.web.pages import (
    PageConfig,
    SiteDataResult,
    get_landing_user,
    get_site_data,
    get_test_user,
    page_config,
)
from app.web.static import create_static_router
from app.web.templating import PROJECT_ROOT, WebRenderer

PUBLIC_DIR = PROJECT_ROOT / "frontend" / "public"


@dataclass(frozen=True)
class WebFixture:
    root: Path
    dist: Path
    public: Path
    legacy: Path
    renderer: WebRenderer


def default_config() -> PageConfig:
    return PageConfig(
        app_url="https://sha.example",
        telegram_bot_username="sha_bot",
        vapid_public_key="BEl-test-key",
        demo=False,
        pwa_dev=False,
    )


def make_user(**overrides: Any) -> CurrentUser:
    values: dict[str, Any] = {
        "id": "user-1",
        "email": "candidate@demo.local",
        "first_name": "Анна",
        "last_name": "Иванова",
        "name": "Анна Иванова",
        "telegram_username": None,
        "has_telegram": False,
        "avatar": None,
        "status": "ACTIVE",
        "is_owner": False,
        "is_active": True,
        "permissions": [],
        "is_staff": False,
        "needs_profile": False,
        "must_change_password": False,
    }
    values.update(overrides)
    return CurrentUser(**values)


def make_fixture(tmp_path: Path) -> WebFixture:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / ".vite").mkdir()
    legacy = tmp_path / "legacy"
    (legacy / "_nuxt").mkdir(parents=True)
    (legacy / "_fonts").mkdir()

    manifest = {
        "_mount-abc.js": {"file": "assets/mount-abc.js"},
        "src/entries/landing.ts": {
            "file": "assets/landing-abc.js",
            "isEntry": True,
            "imports": ["_mount-abc.js"],
            "css": ["assets/landing-abc.css", "assets/main-abc.css"],
        },
        "src/entries/test.ts": {
            "file": "assets/test-abc.js",
            "isEntry": True,
            "css": ["assets/main-abc.css"],
        },
        "src/entries/shared.ts": {
            "file": "assets/shared-abc.js",
            "isEntry": True,
            "css": ["assets/shared-abc.css", "assets/main-abc.css"],
        },
        "src/entries/pwa.ts": {"file": "assets/pwa-abc.js", "isEntry": True},
        "src/entries/telegram.ts": {"file": "assets/telegram-abc.js", "isEntry": True},
    }
    (dist / ".vite" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for name, content in {
        "mount-abc.js": "export {};",
        "landing-abc.js": "console.log('landing');",
        "landing-abc.css": ".landing{}",
        "main-abc.css": ":root{}",
        "test-abc.js": "console.log('test');",
        "shared-abc.js": "console.log('shared');",
        "shared-abc.css": ".shared{}",
        "pwa-abc.js": "console.log('pwa');",
        "telegram-abc.js": "console.log('tg');",
    }.items():
        (dist / "assets" / name).write_text(content, encoding="utf-8")

    shutil.copy(PUBLIC_DIR / "offline.html", dist / "offline.html")
    shutil.copy(PROJECT_ROOT / "frontend" / "pwa" / "manifest.webmanifest", dist / "manifest.webmanifest")
    (dist / "sw.js").write_text(
        '/* fixture sw */ self.addEventListener("message", () => {});',
        encoding="utf-8",
    )
    (legacy / "_nuxt" / "app.123.js").write_text("console.log('legacy');", encoding="utf-8")
    (legacy / "_fonts" / "old.woff2").write_bytes(b"wOF2legacy")

    return WebFixture(root=tmp_path, dist=dist, public=PUBLIC_DIR, legacy=legacy, renderer=WebRenderer(dist))


def make_client(
    fixture: WebFixture,
    *,
    site: SiteDataResult | None = None,
    landing_user: CurrentUser | None = None,
    test_user: CurrentUser | None = None,
    config: PageConfig | None = None,
    legacy_dir: Path | str | None = None,
    include_static: bool = True,
) -> TestClient:
    app = FastAPI()
    app.add_middleware(PrivateNoindexMiddleware)
    if include_static:
        app.include_router(
            create_static_router(
                public_dir=fixture.public,
                dist_dir=fixture.dist,
                legacy_dir=fixture.legacy if legacy_dir is None else legacy_dir,
            )
        )
    from app.web.pages import create_web_router

    app.include_router(create_web_router(fixture.renderer))

    data = site if site is not None else SiteDataResult(data={"season": None, "content": {}})
    cfg = config if config is not None else default_config()
    app.dependency_overrides[page_config] = lambda: cfg
    app.dependency_overrides[get_site_data] = lambda: data
    app.dependency_overrides[get_landing_user] = lambda: landing_user
    app.dependency_overrides[get_test_user] = lambda: test_user
    return TestClient(app)
