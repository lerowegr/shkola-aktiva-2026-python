"""Серверные страницы `/` и `/test` (Jinja2 + острова Vite)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import get_settings
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.users.actor import CurrentUser
from app.web.site_data import (
    build_error_context,
    build_landing_context,
    build_test_context,
    load_site_data,
)
from app.web.templating import WebRenderer

logger = logging.getLogger("sha.web")


@dataclass(frozen=True)
class PageConfig:
    app_url: str
    telegram_bot_username: str
    vapid_public_key: str
    demo: bool
    pwa_dev: bool

    def as_public_dict(self) -> dict[str, object]:
        return {
            "appUrl": self.app_url,
            "telegramBotUsername": self.telegram_bot_username,
            "vapidPublicKey": self.vapid_public_key,
            "demo": self.demo,
            "pwaDev": self.pwa_dev,
        }


@dataclass(frozen=True)
class SiteDataResult:
    data: dict[str, Any] | None = None
    error: bool = False


def page_config() -> PageConfig:
    settings = get_settings()
    return PageConfig(
        app_url=settings.app_url.rstrip("/"),
        telegram_bot_username=settings.telegram_bot_username,
        vapid_public_key=settings.vapid_public_key or "",
        demo=settings.demo_mode,
        pwa_dev=os.environ.get("PWA_DEV") == "1",
    )


def get_site_data(session: Annotated[Session, Depends(get_db)]) -> SiteDataResult:
    try:
        return SiteDataResult(data=load_site_data(session))
    except Exception:  # страница не должна показывать трассировку
        logger.exception("Не удалось загрузить данные лендинга")
        return SiteDataResult(error=True)


def get_landing_user(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> CurrentUser | None:
    # Ошибка сессии на публичной главной не должна ломать рендер: гость.
    try:
        return current_user(request, session)
    except Exception:
        logger.exception("Не удалось проверить сессию на главной")
        return None


def get_test_user(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
) -> CurrentUser | None:
    return current_user(request, session)


def create_web_router(renderer: WebRenderer | None = None) -> APIRouter:
    web = renderer or WebRenderer()
    router = APIRouter(include_in_schema=False)

    @router.get("/", response_class=HTMLResponse)
    def landing_page(
        config: Annotated[PageConfig, Depends(page_config)],
        user: Annotated[CurrentUser | None, Depends(get_landing_user)],
        site: Annotated[SiteDataResult, Depends(get_site_data)],
    ) -> Response:
        app_config = config.as_public_dict()
        if site.error or site.data is None:
            return web.render("pages/error.html.j2", build_error_context(app_config=app_config), status_code=503)
        try:
            context = build_landing_context(
                site.data,
                user,
                app_url=config.app_url,
                app_config=app_config,
                now=datetime.now(UTC),
            )
        except Exception:
            logger.exception("Не удалось собрать контекст главной")
            return web.render("pages/error.html.j2", build_error_context(app_config=app_config), status_code=503)
        return web.render("pages/index.html.j2", context)

    @router.get("/test", response_class=HTMLResponse)
    def test_page(
        config: Annotated[PageConfig, Depends(page_config)],
        user: Annotated[CurrentUser | None, Depends(get_test_user)],
    ) -> Response:
        if user is None:
            return RedirectResponse(url="/login?from=%2Ftest", status_code=302)
        if user.must_change_password:
            return RedirectResponse(url="/password", status_code=302)
        context = build_test_context(
            app_url=config.app_url,
            app_config=config.as_public_dict(),
            user=json_ready(user.to_dict()),
        )
        return web.render("pages/test.html.j2", context)

    return router
