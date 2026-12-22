"""Служебные команды платформы.

Порт scripts/* из старой Nuxt-версии. Разрушительные команды требуют
подтверждения (фразой или --yes) и отказываются работать при
APP_ENV=production без явного --force. Все команды принимают --database-url
(локально или до подкоманды) и работают в транзакции.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import delete, select
from sqlalchemy.engine import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.security.passwords import hash_password
from app.core.time import msk_format, utcnow
from app.db.session import get_session_factory
from app.domain.demo.scenario import DEMO_DOMAIN, reset_demo
from app.domain.legacy.bot_test import import_bot_test as run_import_bot_test
from app.domain.legacy.bot_test import load_export
from app.domain.legacy.co_reopen import reopen_cant
from app.domain.legacy.demo_applications import run_demo_applications
from app.domain.legacy.errors import LegacyError
from app.domain.legacy.loadtest import loadtest_clean as run_loadtest_clean
from app.domain.legacy.loadtest import loadtest_seed as run_loadtest_seed
from app.domain.legacy.portrait import apply_portrait as run_apply_portrait
from app.domain.seed import run_seed
from app.domain.seed.service import SeedError
from app.models import Sessions, Users, Userstatus

app = typer.Typer(help="Служебные команды Школы Актива.", no_args_is_help=True)

# Без похожих знаков (0/o, 1/l/i): пароль вводят руками, часто с телефона.
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
PASSWORD_LENGTH = 12
_GLOBAL_DATABASE_URL: str | None = None


@app.callback()
def _root(
    database_url: Annotated[
        str | None,
        typer.Option("--database-url", help="PostgreSQL URL (иначе DATABASE_URL из окружения)."),
    ] = None,
) -> None:
    global _GLOBAL_DATABASE_URL
    _GLOBAL_DATABASE_URL = database_url


def _resolve_url(database_url: str | None) -> str | None:
    if database_url:
        return database_url
    if _GLOBAL_DATABASE_URL:
        return _GLOBAL_DATABASE_URL
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    try:
        return get_settings().database_url
    except Exception:
        return None


@contextmanager
def _open_session(database_url: str | None) -> Iterator[Session]:
    if database_url:
        engine = create_engine(database_url, pool_pre_ping=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
        session = factory()
        try:
            yield session
        finally:
            session.close()
            engine.dispose()
    else:
        session = get_session_factory()()
        try:
            yield session
        finally:
            session.close()


def _session() -> Session:
    """Совместимый вход для старых вызовов из кода/тестов."""
    return get_session_factory()()


def _app_env() -> str:
    env = os.environ.get("APP_ENV") or os.environ.get("NODE_ENV")
    if env:
        return env.strip().lower()
    try:
        return get_settings().app_env.strip().lower()
    except Exception:
        return "development"


def _demo_enabled() -> bool:
    for name in ("DEMO_MODE", "NUXT_PUBLIC_DEMO"):
        if name in os.environ:
            return os.environ[name].strip().lower() in {"1", "true", "yes", "on"}
    try:
        return bool(get_settings().demo_mode)
    except Exception:
        return False


def _require_not_production(force: bool, action: str) -> None:
    if _app_env() == "production" and not force:
        typer.echo(
            f"Отказ: {action} на боевом окружении (APP_ENV=production) запрещён без --force.",
            err=True,
        )
        raise typer.Exit(1)


def _require_demo(action: str) -> None:
    if not _demo_enabled():
        typer.echo(
            f"Отказ: {action} работает только в демо-режиме (DEMO_MODE=true).",
            err=True,
        )
        raise typer.Exit(1)


def _confirm(action: str, yes: bool, force: bool) -> None:
    _require_not_production(force, action)
    if yes:
        return
    try:
        answer = typer.prompt(
            f"Подтвердите {action}: введите «{action}» (или флаг --yes)",
            default="",
            show_default=False,
        )
    except (typer.Abort, EOFError, KeyboardInterrupt):
        typer.echo(f"Отменено: {action} не подтверждено.", err=True)
        raise typer.Exit(1) from None
    if answer.strip().lower() not in {action, "да", "yes", "y", "д", "подтверждаю"}:
        typer.echo(f"Отменено: подтверждение для {action} не совпало.", err=True)
        raise typer.Exit(1)


def _created_line(created: dict[str, int]) -> str:
    return "Создано: " + ", ".join(f"{key}={value}" for key, value in created.items())


@app.command()
def seed(
    owner_email: Annotated[str | None, typer.Option("--owner-email", envvar="OWNER_EMAIL")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Показать, что было бы создано, и откатить.")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Создать начальные данные (можно запускать повторно)."""
    email = (owner_email or os.environ.get("OWNER_EMAIL") or "").strip()
    if not email:
        try:
            email = (get_settings().owner_email or "").strip()
        except Exception:
            email = ""
    if not email:
        typer.echo(
            "Не задан OWNER_EMAIL — укажите почту владельца через --owner-email или OWNER_EMAIL.",
            err=True,
        )
        raise typer.Exit(1)
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                created = run_seed(session, email)
                created_line = _created_line(created)
                if dry_run:
                    transaction.rollback()
                    typer.echo(created_line)
                    typer.echo("Пробный запуск: изменения откатаны.")
                else:
                    transaction.commit()
                    typer.echo(created_line)
                    typer.echo(f"Владелец: {email.lower()}.")
                    typer.echo("Готово: роли, сезон «Школа Актива 2026», этапы, анкета, критерии и маркеры.")
            except Exception:
                transaction.rollback()
                raise
    except SeedError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except Exception as error:  # ошибки подключения/БД — без стектрейса
        typer.echo(f"Не удалось выполнить seed: {error}", err=True)
        raise typer.Exit(1) from None


@app.command("user-password")
def user_password(
    login: Annotated[str, typer.Argument(help="Почта или логин")],
    length: Annotated[int, typer.Option("--length", min=8, max=64)] = PASSWORD_LENGTH,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Выдать новый случайный пароль, закрыть старые сессии и записать аудит."""
    raw = login.strip()
    is_email = "@" in raw
    key = raw.lower()
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                user = session.execute(
                    select(Users).where(Users.email == key) if is_email else select(Users).where(Users.login == key)
                ).scalar_one_or_none()
                if user is None:
                    transaction.rollback()
                    typer.echo(
                        f"Нет человека с почтой или логином {key}. Владельца создаёт сид (OWNER_EMAIL), "
                        "организаторов — приглашение.",
                        err=True,
                    )
                    raise typer.Exit(1)
                if user.status != Userstatus.ACTIVE:
                    transaction.rollback()
                    typer.echo(f"{key} заблокирован — сначала разблокируйте в «Админка → Люди».", err=True)
                    raise typer.Exit(1)

                plain = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))
                user.passwordHash = hash_password(plain)
                session.execute(delete(Sessions).where(Sessions.userId == user.id))
                write_audit(
                    session,
                    actor_id=None,
                    action="user.password_reset",
                    entity_type="user",
                    entity_id=user.id,
                    meta={"via": "script"},
                )
                transaction.commit()
            except typer.Exit:
                raise
            except Exception:
                transaction.rollback()
                raise
    except typer.Exit:
        raise
    except Exception as error:
        typer.echo(f"Не удалось сменить пароль: {error}", err=True)
        raise typer.Exit(1) from None

    typer.echo(f"Новый пароль для {key}: {plain}")
    typer.echo("Сохраните его сейчас — больше он нигде не показывается.")


@app.command("demo-reset")
def demo_reset(
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Подтвердить без ввода фразы.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить на боевом окружении.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Пересоздать демо-отбор. Только DEMO_MODE=true и только @demo.local."""
    _require_not_production(force, "demo-reset")
    _require_demo("demo-reset")
    if not dry_run:
        _confirm("demo-reset", yes, force)
    url = _resolve_url(database_url)
    if dry_run:
        try:
            with _open_session(url) as session:
                demo_count = len(
                    session.execute(select(Users.id).where(Users.email.like(f"%@{DEMO_DOMAIN}"))).scalars().all()
                )
            typer.echo(f"Пробный запуск: сейчас пользователей @{DEMO_DOMAIN}: {demo_count}; изменения не вносились.")
        except Exception as error:
            typer.echo(f"Не удалось проверить демо: {error}", err=True)
            raise typer.Exit(1) from None
        return
    try:
        with _open_session(url) as session:
            result = reset_demo(session, utcnow())
    except Exception as error:
        typer.echo(f"Не удалось пересоздать демо: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Демо готово: организаторов {result['staff']}, кандидатов {result['candidates']}.")


@app.command("demo-applications")
def demo_applications(
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Подтвердить без ввода фразы.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить на боевом окружении.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Добавить демо-кандидатов и тексты сайта. Только DEMO_MODE=true."""
    _require_not_production(force, "demo-applications")
    _require_demo("demo-applications")
    if not dry_run:
        _confirm("demo-applications", yes, force)
    url = _resolve_url(database_url)
    if dry_run:
        typer.echo("Пробный запуск: демо-кандидаты и тексты сайта не добавлялись.")
        return
    try:
        with _open_session(url) as session:
            result = run_demo_applications(session)
            session.commit()
    except LegacyError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except Exception as error:
        typer.echo(f"Не удалось добавить демо-данные: {error}", err=True)
        raise typer.Exit(1) from None
    if result["site_content"]:
        typer.echo("Демо-тексты сайта записаны.")
    typer.echo(
        f"Готово: демо-кандидатов добавлено {result['created']}, мастер Илья Воронов ({result['master_email']})."
    )


@app.command("import-bot-test")
def import_bot_test_cmd(
    path: Annotated[str, typer.Argument(help="JSON-выгрузка старого бота")],
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Перенести результаты «Теста про ША» из старого бота с source=BOT."""
    try:
        dump = load_export(path)
    except LegacyError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                result = run_import_bot_test(session, dump)
                if dry_run:
                    transaction.rollback()
                else:
                    transaction.commit()
            except Exception:
                transaction.rollback()
                raise
    except LegacyError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except Exception as error:
        typer.echo(f"Не удалось импортировать результаты: {error}", err=True)
        raise typer.Exit(1) from None

    if result["questions_replaced"]:
        typer.echo(f"Вопросы теста: {result['questions_replaced']} из бота.")
    elif result["questions_kept"]:
        typer.echo("Вопросы не тронуты: на сайте тест уже проходили.")
    else:
        typer.echo("Вопросы теста уже как в боте.")
    typer.echo(
        f"Результатов из бота: перенесено {result['imported']}, пропущено {result['skipped']} (уже были или без балла)."
    )
    if dry_run:
        typer.echo("Пробный запуск: изменения откатаны.")


@app.command("apply-portrait")
def apply_portrait_cmd(
    xlsx: Annotated[str, typer.Argument(help="Файл портрета участника .xlsx")],
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить запись на боевом окружении.")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Применить портрет (критерии, маркеры, вопросы) на пустые оценки/ответы."""
    _require_not_production(force, "apply-portrait")
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                result = run_apply_portrait(session, xlsx, dry_run=dry_run)
                if dry_run:
                    transaction.rollback()
                else:
                    transaction.commit()
            except Exception:
                transaction.rollback()
                raise
    except LegacyError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except Exception as error:
        typer.echo(f"Не удалось применить портрет: {error}", err=True)
        raise typer.Exit(1) from None
    summary = (
        f"критериев {result['criteria']}, маркеров {result['markers']}, "
        f"вопросов анкеты {result['questions']}, разделов {result['sections']}, "
        f"вопросов собеса {result['interview_questions']}."
    )
    if dry_run:
        typer.echo(f"Проверка: будет обновлено — {summary} Изменения не внесены.")
    else:
        typer.echo(f"Готово: портрет применён — {summary}")


@app.command("co-reopen-cant")
def co_reopen_cant(
    apply: Annotated[bool, typer.Option("--apply", help="Сбросить ответы и разослать уведомления.")] = False,
    silent: Annotated[bool, typer.Option("--silent", help="Заодно и тех, кто ещё не ответил.")] = False,
    queued: Annotated[bool, typer.Option("--queued", help="И тех, кто в очереди на резервный день.")] = False,
    urgent: Annotated[bool, typer.Option("--urgent", help="В Telegram сразу, даже ночью.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить запись на боевом окружении.")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Центр оценки: снова спросить ответивших «не смогу» (dry-run по умолчанию)."""
    if apply:
        _require_not_production(force, "co-reopen-cant --apply")
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                result = reopen_cant(
                    session,
                    apply=apply,
                    silent=silent,
                    queued=queued,
                    urgent=urgent,
                )
                if apply:
                    transaction.commit()
                else:
                    transaction.rollback()
            except Exception:
                transaction.rollback()
                raise
    except Exception as error:
        typer.echo(f"Не удалось обработать приглашения: {error}", err=True)
        raise typer.Exit(1) from None

    typer.echo(
        f"На ещё не начавшиеся сборы: «не смогу» — {result['cant']}, "
        f"в очереди на резерв — {result['in_queue']}, не ответили — {result['silent']}"
    )
    for item in result["selected"]:
        if item["answer"] == "CANT":
            status = "не смогу "
        elif item["reserveQueued"]:
            status = "очередь  "
        else:
            status = "молчит   "
        typer.echo(f"  {status} {item['name']} — {item['title']} ({msk_format(item['startsAt'], 'd MMMM, HH:mm')} МСК)")
    if not apply:
        typer.echo("\nЭто проверка. Чтобы сбросить ответы и разослать уведомления — добавьте --apply.")
        return
    urgent_suffix = " (срочно)" if urgent else " (ночью — в Telegram к 08:00)"
    typer.echo(
        f"\nОтветы «не смогу» сброшены: {result['reset']}. "
        f"Уведомлений создано: {result['notifications']}{urgent_suffix}."
    )


@app.command("loadtest-seed")
def loadtest_seed_cmd(
    candidates: Annotated[int, typer.Option("--candidates", help="Сколько кандидатов завести.")] = 1000,
    staff: Annotated[int, typer.Option("--staff", help="Сколько организаторов завести.")] = 20,
    open_application: Annotated[
        bool, typer.Option("--open-application", help="Открыть приём анкет на неделю (только локальная база).")
    ] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить на боевом окружении.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Завести синтетических людей @loadtest.local с сессиями для нагрузочного теста."""
    _require_not_production(force, "loadtest-seed")
    if dry_run:
        typer.echo(
            f"Пробный запуск: будет заведено кандидатов {candidates}, организаторов {staff}; изменения не вносились."
        )
        return
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                result = run_loadtest_seed(
                    session,
                    candidates=candidates,
                    staff=staff,
                    open_application=open_application,
                    database_url=url,
                )
                transaction.commit()
            except Exception:
                transaction.rollback()
                raise
    except LegacyError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except Exception as error:
        typer.echo(f"Не удалось завести нагрузочных людей: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo(json.dumps(result, ensure_ascii=False))
    typer.echo(
        f"Заведено: кандидатов {candidates}, организаторов {staff}. Сессии живут 3 ч.",
        err=True,
    )


@app.command("loadtest-clean")
def loadtest_clean_cmd(
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Подтвердить без ввода фразы.")] = False,
    force: Annotated[bool, typer.Option("--force", help="Разрешить на боевом окружении.")] = False,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Убрать синтетических людей @loadtest.local, роль нагрузки и просроченные коды."""
    _require_not_production(force, "loadtest-clean")
    if not dry_run:
        _confirm("loadtest-clean", yes, force)
    url = _resolve_url(database_url)
    try:
        with _open_session(url) as session:
            transaction = session.begin()
            try:
                result = run_loadtest_clean(session, dry_run=dry_run)
                if dry_run:
                    transaction.rollback()
                else:
                    transaction.commit()
            except Exception:
                transaction.rollback()
                raise
    except Exception as error:
        typer.echo(f"Не удалось убрать нагрузочных людей: {error}", err=True)
        raise typer.Exit(1) from None
    if dry_run:
        typer.echo(f"Пробный запуск: будет убрано людей {result['users']}, просроченных кодов входа {result['codes']}.")
    else:
        typer.echo(f"Убрано: людей {result['users']}, просроченных кодов входа {result['codes']}.")


@app.command("check-schema")
def check_schema(
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Проверить соответствие схемы базы моделям (alembic check)."""
    url = _resolve_url(database_url)
    if not url:
        typer.echo("Не задан DATABASE_URL и не передан --database-url.", err=True)
        raise typer.Exit(1)
    root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), "check"],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        typer.echo(f"Не удалось запустить alembic check: {error}", err=True)
        raise typer.Exit(1) from None
    output = ((completed.stdout or "") + (completed.stderr or "")).strip()
    if output:
        typer.echo(output)
    if completed.returncode != 0:
        typer.echo("Схема расходится с моделями Alembic.", err=True)
        raise typer.Exit(completed.returncode or 1)


@app.command("check")
def check() -> None:
    """Проверить, что настройки и база доступны."""
    settings = get_settings()
    with _session() as session:
        session.execute(select(1))
    typer.echo(f"Окружение: {settings.app_env}. База доступна.")


if __name__ == "__main__":
    app()
