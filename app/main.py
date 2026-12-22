"""Сборка FastAPI-приложения."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.actions import GENERIC_ACTION_ERROR
from app.api.session import router as session_router
from app.core.config import get_settings
from app.core.errors import ActionValidationError, ForbiddenError, ThrottledError
from app.middleware.origin import origin_allowed

logger = logging.getLogger("sha")


def _h3_error(status: int, message: str) -> JSONResponse:
    """Форма ошибки h3/Nuxt: {statusCode, statusMessage}."""
    return JSONResponse({"statusCode": status, "statusMessage": message}, status_code=status)


def _is_action(request: Request) -> bool:
    return bool(getattr(request.state, "is_action", False))


async def _action_validation_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ActionValidationError)
    return JSONResponse({"ok": False, "message": exc.message}, status_code=200)


async def _forbidden_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ForbiddenError)
    if _is_action(request):
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=403)
    return _h3_error(403, str(exc))


async def _throttled_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ThrottledError)
    return JSONResponse({"ok": False, "message": exc.message}, status_code=429)


async def _http_handler(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    if _is_action(request):
        # Старый defineAction ловил любое не-Forbidden исключение и отдавал
        # общий 500: сохраняем этот контракт.
        logger.exception("Ошибка в действии", exc_info=exc)
        return JSONResponse({"ok": False, "message": GENERIC_ACTION_ERROR}, status_code=500)
    message = exc.detail if isinstance(exc.detail, str) else "Ошибка запроса."
    return _h3_error(exc.status_code, message)


async def _unexpected_handler(request: Request, exc: Exception) -> Response:
    logger.exception("Необработанная ошибка", exc_info=exc)
    if _is_action(request):
        return JSONResponse({"ok": False, "message": GENERIC_ACTION_ERROR}, status_code=500)
    return _h3_error(500, "Internal Server Error")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Школа Актива",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )

    app.add_exception_handler(ActionValidationError, _action_validation_handler)
    app.add_exception_handler(ForbiddenError, _forbidden_handler)
    app.add_exception_handler(ThrottledError, _throttled_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unexpected_handler)

    @app.middleware("http")
    async def origin_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        if not origin_allowed(request, settings):
            return _h3_error(403, "Запрос пришёл с чужого сайта и отклонён.")
        return await call_next(request)

    from app.api.admin.broadcast import router as admin_broadcast_router
    from app.api.admin.quiz import router as admin_quiz_router
    from app.api.admin.quiz_results import router as admin_quiz_results_router
    from app.api.admin.site import router as admin_site_router
    from app.api.admin_access import router as admin_access_router
    from app.api.applications import router as applications_router
    from app.api.assessment import router as assessment_router
    from app.api.assessment_groups import router as assessment_groups_router
    from app.api.auth import router as auth_router
    from app.api.avatars import router as avatars_router
    from app.api.cabinet.games import router as cabinet_games_router
    from app.api.cabinet.test import router as cabinet_test_router
    from app.api.decisions import router as decisions_router
    from app.api.demo import router as demo_router
    from app.api.files import router as files_router
    from app.api.forms import router as forms_router
    from app.api.interviews import router as interviews_router
    from app.api.interviews_admin import router as interviews_admin_router
    from app.api.messages import router as messages_router
    from app.api.notifications import router as notifications_router
    from app.api.participation import router as participation_router
    from app.api.profile import router as profile_router
    from app.api.public import router as public_router
    from app.api.reviews import router as reviews_router
    from app.api.staff.dashboards import router as dashboards_router
    from app.api.staff.decisions_exports import router as decisions_exports_router
    from app.api.telegram_auth import router as telegram_router
    from app.web import FrontendManifestError, include_web
    from app.web.candidate_pages import router as candidate_pages_router
    from app.web.public_routes import router as public_routes_router
    from app.web.staff_pages import router as staff_pages_router
    from app.web.templating import frontend_dist_dir

    app.include_router(session_router)
    app.include_router(auth_router)
    app.include_router(telegram_router)
    app.include_router(profile_router)
    app.include_router(forms_router)
    app.include_router(notifications_router)
    app.include_router(applications_router)
    app.include_router(assessment_router)
    app.include_router(assessment_groups_router)
    app.include_router(reviews_router)
    app.include_router(decisions_exports_router)
    app.include_router(decisions_router)
    app.include_router(participation_router)
    app.include_router(interviews_router)
    app.include_router(interviews_admin_router)
    app.include_router(messages_router)
    app.include_router(admin_access_router)
    app.include_router(demo_router)
    app.include_router(admin_site_router)
    app.include_router(admin_broadcast_router)
    app.include_router(admin_quiz_router)
    app.include_router(admin_quiz_results_router)
    app.include_router(cabinet_games_router)
    app.include_router(cabinet_test_router)
    app.include_router(dashboards_router)
    app.include_router(files_router)
    app.include_router(avatars_router)
    app.include_router(public_router)
    app.include_router(public_routes_router)

    dist = frontend_dist_dir()
    has_manifest = (dist / ".vite" / "manifest.json").is_file()
    try:
        include_web(app, require_manifest=has_manifest)
    except FrontendManifestError:
        # Неполная или отсутствующая сборка не должна ронять API и тесты:
        # веб-слой подключаем без проверки manifest, страницы соберутся после npm run build.
        logger.warning("Сборка фронтенда неполная — веб-страницы требуют `npm run build` в frontend/")
        include_web(app, require_manifest=False)
    app.include_router(candidate_pages_router)
    app.include_router(staff_pages_router)
    return app


app = create_app()
