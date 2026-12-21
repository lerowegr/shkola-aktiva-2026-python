"""Страницы входа и кабинета кандидата: Jinja2 + Vite-острова.

Маршруты отдают HTML с серверными начальными данными (JSON в
`<script type="application/json" data-island-props="…">`), интерактивность
подключают Vue-острова из `frontend/islands`. Модуль самодостаточен, чтобы
встроиться в `app/main.py` после каркаса тикета 27:

    from app.web.candidate_pages import router as candidate_pages_router
    app.include_router(candidate_pages_router)

Если каркас 27 уже подключён, обработчики можно перенести на его
`base.html.j2` и общий manifest-хелпер: контракт шаблонов и начальных
данных описан в `docs/frontend-candidate.md`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.api.auth import INVITE_REASONS
from app.api.deps import current_user
from app.core.config import get_settings
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain import interviews
from app.domain import messages as messages_service
from app.domain.applications.candidate import load_candidate_application
from app.domain.assessment.candidate import load_candidate_assessment
from app.domain.auth.invites import check_invite
from app.domain.notifications.inbox import push_device_count, read_preferences
from app.domain.participation import load_participation, read_arrival_poll
from app.domain.profile.display import display_name
from app.domain.profile.onboarding_store import load_onboarding
from app.domain.stages import current_season
from app.domain.users.actor import CurrentUser
from app.models import Users
from app.web.auth_guard import auth_redirect, login_redirect

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
try:
    from app.web.staff import register_staff_filters as _register_staff_filters

    _register_staff_filters(templates.env)
except Exception:  # pragma: no cover - фильтры нужны только staff-шаблонам
    pass


class ViteAssets:
    """Читает manifest Vite и отдаёт URL входа и всех его CSS (с импортами)."""

    def __init__(self, dist_dir: Path | None = None) -> None:
        configured = os.environ.get("FRONTEND_DIST_DIR")
        self.dist_dir = dist_dir or (Path(configured) if configured else Path.cwd() / ".frontend-dist")

    def _manifest(self) -> dict[str, dict[str, Any]]:
        path = self.dist_dir / ".vite" / "manifest.json"
        if not path.exists():
            path = self.dist_dir / "manifest.json"
        if not path.exists():
            raise RuntimeError(
                f"Манифест Vite не найден в {self.dist_dir}. Соберите frontend: `cd frontend && npm run build`."
            )
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise RuntimeError("Манифест Vite повреждён.")
        return cast(dict[str, dict[str, Any]], data)

    def _entry(self, entry: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
        manifest = self._manifest()
        candidates = [entry, f"entries/{entry}.ts", f"src/entries/{entry}.ts", f"{entry}.ts"]
        key = next((name for name in candidates if name in manifest), None)
        if key is None:
            key = next(
                (name for name in manifest if name.endswith(f"/entries/{entry}.ts") or name.endswith(f"/{entry}.ts")),
                None,
            )
        if key is None:
            raise RuntimeError(f"В манифесте Vite нет входа entries/{entry}.ts.")
        return manifest, manifest[key]

    def script(self, entry: str) -> str:
        _manifest, item = self._entry(entry)
        return "/" + str(item["file"]).lstrip("/")

    def styles(self, entry: str) -> list[str]:
        manifest, root = self._entry(entry)
        collected: list[str] = []
        seen: set[str] = set()

        def visit(item: dict[str, Any]) -> None:
            for css in item.get("css", []) or []:
                url = "/" + str(css).lstrip("/")
                if url not in collected:
                    collected.append(url)
            for imported in item.get("imports", []) or []:
                if imported in seen:
                    continue
                seen.add(imported)
                child = manifest.get(imported)
                if child is not None:
                    visit(child)

        visit(root)
        return collected


assets = ViteAssets()
router = APIRouter()
GAME_SLUGS: dict[str, tuple[str, str, str]] = {
    "memory": ("MEMORY", "Пары", "Найдите пары маскотов за меньшее число ходов."),
    "puzzle": ("SLIDE", "Пятнашки", "Соберите стикер-логотип Школы из перемешанных кусочков."),
    "catch": ("CATCH", "Лови", "Ловите стеклянные объекты и уворачивайтесь от тёмных молний."),
    "tetris": ("TETRIS", "Тетрис", "Собирайте ряды из пиксельных объектов за две минуты."),
    "pixels": ("PIXEL", "Пиксели", "Угадайте героя Школы по крупным пикселям — чем раньше, тем больше очков."),
    "snake": ("SNAKE", "Змейка", "Собирайте звёзды и растите. Стены и собственный хвост — конец партии."),
    "quiz": (
        "QUIZ",
        "Тест про ША",
        "Насколько хорошо ты знаешь Школу Актива? Десять вопросов, попытка одна, в конце — только баллы.",
    ),
    "merge": ("MERGE", "2048", "Сливайте одинаковых маскотов и соберите логотип Школы."),
}


def _config() -> dict[str, Any]:
    settings = get_settings()
    bot = (settings.telegram_bot_username or "").strip().removeprefix("@")
    return {
        "appUrl": settings.app_url,
        "telegramBotUsername": bot,
        "vapidPublicKey": settings.vapid_public_key or "",
        "demo": settings.demo_mode,
    }


def _user_dict(user: CurrentUser | None) -> dict[str, Any] | None:
    return cast(dict[str, Any], json_ready(user.to_dict())) if user is not None else None


def _full_path(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


def _render(
    request: Request,
    template: str,
    *,
    user: CurrentUser | None,
    initial: dict[str, Any] | None = None,
    title: str | None = None,
    status_code: int = 200,
    extra: dict[str, Any] | None = None,
) -> Response:
    user_payload = _user_dict(user)
    context: dict[str, Any] = {
        "request": request,
        "user": user_payload,
        "config": _config(),
        "initial": json_ready(initial or {}),
        "vite_script": assets.script,
        "vite_styles": assets.styles,
    }
    if title is not None:
        context["page_title"] = title
    if extra:
        context.update(extra)
    response = templates.TemplateResponse(request=request, name=template, context=context, status_code=status_code)
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _redirect(url: str) -> RedirectResponse:
    response = RedirectResponse(url, status_code=303)
    response.headers["Cache-Control"] = "private, no-store"
    return response


def _guarded(
    request: Request,
    user: CurrentUser | None,
    template: str,
    *,
    initial: dict[str, Any] | None = None,
    title: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    return _render(request, template, user=user, initial=initial, title=title, extra=extra)


# --- Загрузчики начальных данных -------------------------------------------


def _season_payload(session: Session) -> dict[str, Any] | None:
    season = current_season(session)
    return cast(dict[str, Any], json_ready(season)) if season is not None else None


def _season_id(session: Session) -> str | None:
    season = current_season(session)
    if season is None:
        return None
    return str(season["id"])


def _load_application(session: Session, user: CurrentUser) -> dict[str, Any] | None:
    data = load_candidate_application(session, user.id)
    return cast(dict[str, Any], json_ready(data)) if data is not None else None


def _load_assessment(session: Session, user: CurrentUser) -> dict[str, Any] | None:
    data = load_candidate_assessment(session, user.id, utcnow())
    return cast(dict[str, Any], json_ready(data)) if data is not None else None


def _load_interview(session: Session, user: CurrentUser) -> dict[str, Any] | None:
    data = interviews.load_interview(session, user.id, utcnow())
    return cast(dict[str, Any], json_ready(data)) if data is not None else None


def _load_participation_form(session: Session, user: CurrentUser) -> dict[str, Any] | None:
    if user.must_change_password:
        return None
    season_id = _season_id(session)
    if season_id is None:
        return None
    data = load_participation(session, season_id, user.id)
    return cast(dict[str, Any], json_ready(data)) if data is not None else None


def _load_profile(session: Session, user: CurrentUser) -> dict[str, Any] | None:
    row = session.get(Users, user.id)
    if row is None:
        return None
    return cast(
        dict[str, Any],
        json_ready(
            {
                "nickname": row.nickname,
                "avatar": f"/api/avatars/{row.avatarKey}" if row.avatarKey else None,
                "displayName": display_name(row),
                "nicknameChangedAt": row.nicknameChangedAt,
            }
        ),
    )


def _load_messages(session: Session, user: CurrentUser) -> dict[str, Any]:
    season_id = _season_id(session)
    if season_id is None:
        return {"messages": [], "telegram": user.has_telegram}
    data = messages_service.cabinet_messages(session, season_id, user.id)
    return cast(dict[str, Any], json_ready({**data, "telegram": user.has_telegram}))


def _load_preferences(session: Session, user: CurrentUser) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json_ready(
            {
                "rows": read_preferences(session, user.id, user.is_staff),
                "telegram": {"linked": user.has_telegram, "username": user.telegram_username},
                "pushDevices": push_device_count(session, user.id),
            }
        ),
    )


def _load_onboarding(session: Session, user: CurrentUser) -> dict[str, Any]:
    return cast(dict[str, Any], json_ready(load_onboarding(session, user.id).to_dict()))


def _load_arrival_poll(session: Session, user: CurrentUser, notification_id: str) -> dict[str, Any] | None:
    poll = read_arrival_poll(session, notification_id, user.id)
    return cast(dict[str, Any], json_ready(poll)) if poll is not None else None


# Тикет 25: начальные данные страниц игр, рейтинга, задания дня и теста.
# Если сессия недоступна (изолированный рендер/тесты без БД), остров сам
# догружает данные через API — поэтому ошибки чтения дают None, не 500.


def _load_daily(session: Session, user: CurrentUser) -> Any:
    try:
        from app.domain.games.daily import daily_status

        return cast(dict[str, Any], json_ready(daily_status(session, user.id)))
    except Exception:
        return None


def _load_rating(session: Session, user: CurrentUser) -> Any:
    try:
        from app.domain.games.board import overall_board

        return cast(dict[str, Any], json_ready(overall_board(session, user.id, staff=user.is_staff)))
    except Exception:
        return None


def _load_games(session: Session, user: CurrentUser) -> Any:
    try:
        from app.domain.games.results import standings

        return cast(list[dict[str, Any]], json_ready(standings(session, user.id)))
    except Exception:
        return None


def _load_test(session: Session, user: CurrentUser) -> Any:
    try:
        from app.domain.quiz.store import load_candidate_test

        return cast(dict[str, Any], json_ready(load_candidate_test(session, user.id)))
    except Exception:
        return None


def _load_game_board(session: Session, user: CurrentUser, game: str) -> Any:
    try:
        from app.domain.games.board import game_board

        return cast(dict[str, Any], json_ready(game_board(session, game, user.id, staff=user.is_staff)))
    except Exception:
        return None


# --- Вход, пароль, приглашение ---------------------------------------------


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    target = login_redirect(user)
    if target is not None:
        return _redirect(target)
    from_param = request.query_params.get("from")
    return _render(request, "auth/login.html.j2", user=None, initial={"from": from_param}, title="Вход")


@router.get("/password", response_class=HTMLResponse)
def password_page(
    request: Request,
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    if user is None:
        return _redirect("/login")
    return _render(
        request,
        "auth/password.html.j2",
        user=user,
        initial={"user": _user_dict(user)},
        title="Новый пароль",
    )


@router.get("/invite/{token}", response_class=HTMLResponse)
def invite_page(
    request: Request,
    token: str,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    check = check_invite(session, token)
    if check.ok:
        invite: dict[str, Any] = {"ok": True, "email": check.email, "name": check.name}
    else:
        invite = {"ok": False, "message": INVITE_REASONS[check.reason or "not_found"]}
    return _render(
        request,
        "auth/invite.html.j2",
        user=user,
        initial={"token": token, "invite": invite},
        title="Приглашение",
    )


@router.get("/cabinet/welcome", response_class=HTMLResponse)
def welcome_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    if user is None:
        return _redirect(f"/login?from={_quote(_full_path(request))}")
    return _guarded(
        request,
        user,
        "cabinet/welcome.html.j2",
        initial={"onboarding": _load_onboarding(session, user), "next": request.query_params.get("next")},
        title="Давай познакомимся",
    )


def _quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="-_.!~*'()")


# --- Кабинет ---------------------------------------------------------------


@router.get("/cabinet", response_class=HTMLResponse)
def cabinet_index_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    config = _config()
    initial: dict[str, Any] = {
        "user": _user_dict(user),
        "season": {"season": _season_payload(session)},
        "application": {"data": _load_application(session, user)},
        "assessment": {"assessment": _load_assessment(session, user)},
        "interview": {"interview": _load_interview(session, user)},
        "daily": _load_daily(session, user),
        "participation": {"form": _load_participation_form(session, user)},
        "demo": bool(config["demo"]),
    }
    return _render(request, "cabinet/index.html.j2", user=user, initial=initial, title="Кабинет")


@router.get("/cabinet/application", response_class=HTMLResponse)
def cabinet_application_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "application": {"data": _load_application(session, user)}}
    return _render(request, "cabinet/application.html.j2", user=user, initial=initial, title="Анкета")


@router.get("/cabinet/homework")
def cabinet_homework_page(
    request: Request,
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    return _redirect("/cabinet/application")


@router.get("/cabinet/assessment", response_class=HTMLResponse)
def cabinet_assessment_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "assessment": {"assessment": _load_assessment(session, user)}}
    return _render(request, "cabinet/assessment.html.j2", user=user, initial=initial, title="Центр оценки")


@router.get("/cabinet/interview", response_class=HTMLResponse)
def cabinet_interview_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "interview": {"interview": _load_interview(session, user)}}
    return _render(request, "cabinet/interview.html.j2", user=user, initial=initial, title="Собеседование")


@router.get("/cabinet/messages", response_class=HTMLResponse)
def cabinet_messages_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    data = _load_messages(session, user)
    initial: dict[str, Any] = {"user": _user_dict(user), "messages": data["messages"], "telegram": data["telegram"]}
    return _render(request, "cabinet/messages.html.j2", user=user, initial=initial, title="Сообщения")


@router.get("/cabinet/participation", response_class=HTMLResponse)
def cabinet_participation_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "form": _load_participation_form(session, user)}
    return _render(request, "cabinet/participation.html.j2", user=user, initial=initial, title="Анкета участника")


@router.get("/cabinet/profile", response_class=HTMLResponse)
def cabinet_profile_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "profile": _load_profile(session, user)}
    return _render(request, "cabinet/profile.html.j2", user=user, initial=initial, title="Профиль")


@router.get("/cabinet/settings", response_class=HTMLResponse)
def cabinet_settings_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    data = _load_preferences(session, user)
    initial: dict[str, Any] = {
        "user": _user_dict(user),
        "rows": data["rows"],
        "telegram": data["telegram"],
        "pushDevices": data["pushDevices"],
    }
    return _render(request, "cabinet/settings.html.j2", user=user, initial=initial, title="Уведомления")


@router.get("/cabinet/rating", response_class=HTMLResponse)
def cabinet_rating_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "overall": _load_rating(session, user)}
    return _render(request, "cabinet/rating.html.j2", user=user, initial=initial, title="Рейтинг")


@router.get("/cabinet/daily", response_class=HTMLResponse)
def cabinet_daily_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {"user": _user_dict(user), "daily": _load_daily(session, user)}
    return _render(request, "cabinet/daily.html.j2", user=user, initial=initial, title="Задание дня")


@router.get("/cabinet/games", response_class=HTMLResponse)
def cabinet_games_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    initial: dict[str, Any] = {
        "user": _user_dict(user),
        "games": _load_games(session, user),
        "test": _load_test(session, user),
    }
    return _render(request, "cabinet/games/index.html.j2", user=user, initial=initial, title="Мини-игры")


@router.get("/cabinet/games/{game}", response_class=HTMLResponse)
def cabinet_game_page(
    request: Request,
    game: str,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    found = GAME_SLUGS.get(game)
    if found is None:
        return _render(
            request,
            "cabinet/error.html.j2",
            user=user,
            initial={},
            title="Игра не найдена",
            status_code=404,
            extra={"error_title": "Такой игры нет", "error_message": "Проверьте адрес или вернитесь ко всем играм."},
        )
    kind, title, about = found
    initial: dict[str, Any] = {"user": _user_dict(user), "game": kind, "board": _load_game_board(session, user, kind)}
    return _render(
        request,
        "cabinet/games/game.html.j2",
        user=user,
        initial=initial,
        title=title,
        extra={"game_title": title, "game_about": about},
    )


@router.get("/cabinet/arrival/{notification_id}", response_class=HTMLResponse)
def cabinet_arrival_page(
    request: Request,
    notification_id: str,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    redirect = auth_redirect(request.url.path, _full_path(request), user)
    if redirect is not None:
        return _redirect(redirect)
    assert user is not None
    poll = _load_arrival_poll(session, user, notification_id)
    initial: dict[str, Any] = {
        "user": _user_dict(user),
        "notificationId": notification_id,
        "poll": poll,
        "error": None if poll is not None else "Опрос недоступен. Обратись к организаторам.",
    }
    return _render(request, "cabinet/arrival.html.j2", user=user, initial=initial, title="Подтверждение приезда")
