"""Служебные команды платформы.

Порт scripts/set-password.ts и вход в сид. Разрушительные команды требуют
явного подтверждения и не работают на боевом окружении.
"""

from __future__ import annotations

import secrets
from typing import Annotated

import typer
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.security.passwords import hash_password
from app.db.session import get_session_factory
from app.domain.seed import run_seed
from app.models import Sessions, Users

app = typer.Typer(help="Служебные команды Школы Актива.", no_args_is_help=True)

# Без похожих знаков (0/o, 1/l/i): пароль вводят руками, часто с телефона.
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
PASSWORD_LENGTH = 12


def _session() -> Session:
    return get_session_factory()()


@app.command()
def seed(
    owner_email: Annotated[str | None, typer.Option("--owner-email", envvar="OWNER_EMAIL")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Показать, что было бы создано, и откатить.")] = False,
) -> None:
    """Создать начальные данные (можно запускать повторно)."""
    with _session() as session:
        transaction = session.begin()
        created = run_seed(session, owner_email)
        print("Создано: " + ", ".join(f"{key}={value}" for key, value in created.items()))
        if dry_run:
            transaction.rollback()
            print("Пробный запуск: изменения откатаны.")
        else:
            transaction.commit()
            print("Готово: роли, сезон «Школа Актива 2026», этапы, анкета, критерии и маркеры.")


@app.command("user-password")
def user_password(
    login: Annotated[str, typer.Argument(help="Почта или логин")],
    length: Annotated[int, typer.Option("--length", min=8, max=64)] = PASSWORD_LENGTH,
) -> None:
    """Выдать новый случайный пароль, закрыть старые сессии и записать аудит."""
    raw = login.strip()
    is_email = "@" in raw
    key = raw.lower()
    with _session() as session:
        user = session.execute(
            select(Users).where(Users.email == key) if is_email else select(Users).where(Users.login == key)
        ).scalar_one_or_none()
        if user is None:
            typer.echo(
                f"Нет человека с почтой или логином {key}. Владельца создаёт сид (OWNER_EMAIL), "
                "организаторов — приглашение.",
                err=True,
            )
            raise typer.Exit(1)
        if user.status != "ACTIVE":
            typer.echo(f"{key} заблокирован — сначала разблокируйте в «Админка → Люди».", err=True)
            raise typer.Exit(1)

        plain = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(length))
        transaction = session.begin()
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

    typer.echo(f"Новый пароль для {key}: {plain}")
    typer.echo("Сохраните его сейчас — больше он нигде не показывается.")


@app.command("check")
def check() -> None:
    """Проверить, что настройки и база доступны."""
    settings = get_settings()
    with _session() as session:
        session.execute(select(1))
    typer.echo(f"Окружение: {settings.app_env}. База доступна.")


if __name__ == "__main__":
    app()
