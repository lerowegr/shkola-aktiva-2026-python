"""Настройки из окружения.

Имена переменных совпадают со старой платформой, где это возможно. Для
переходного периода принимаются и старые NUXT_PUBLIC_*-имена: боевой .env можно
перевести постепенно, не переписывая все конфиги сразу.
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", case_sensitive=True)

    app_env: str = Field("development", validation_alias=AliasChoices("APP_ENV", "NODE_ENV"))
    app_url: str = Field(
        "http://localhost:8000",
        validation_alias=AliasChoices("APP_URL", "NUXT_PUBLIC_APP_URL"),
    )
    database_url: str = Field(..., validation_alias="DATABASE_URL")
    test_database_url: str | None = Field(None, validation_alias="TEST_DATABASE_URL")
    uploads_dir: str = Field("uploads", validation_alias="UPLOADS_DIR")
    owner_email: str | None = Field(None, validation_alias="OWNER_EMAIL")

    telegram_bot_token: str | None = Field(None, validation_alias="TELEGRAM_BOT_TOKEN")
    telegram_bot_username: str = Field(
        "",
        validation_alias=AliasChoices("TELEGRAM_BOT_USERNAME", "NUXT_PUBLIC_TELEGRAM_BOT_USERNAME"),
    )
    smtp_url: str | None = Field(None, validation_alias="SMTP_URL")
    mail_from: str | None = Field(None, validation_alias="MAIL_FROM")

    vapid_public_key: str | None = Field(
        None, validation_alias=AliasChoices("VAPID_PUBLIC_KEY", "NUXT_PUBLIC_VAPID_PUBLIC_KEY")
    )
    vapid_private_key: str | None = Field(None, validation_alias="VAPID_PRIVATE_KEY")
    vapid_subject: str = Field("mailto:no-reply@example.com", validation_alias="VAPID_SUBJECT")

    notification_worker: str = Field("on", validation_alias="NOTIFICATION_WORKER")
    demo_mode: bool = Field(False, validation_alias=AliasChoices("DEMO_MODE", "NUXT_PUBLIC_DEMO"))
    demo_reset_confirm: str | None = Field(None, validation_alias="DEMO_RESET_CONFIRM")

    # AUTH_SECRET объявлен в старом .env.example, но в коде не используется.
    # Оставляем необязательным, чтобы старый .env читался без ошибок.
    auth_secret: str | None = Field(None, validation_alias="AUTH_SECRET")
    trusted_proxies: str = Field("", validation_alias="TRUSTED_PROXIES")

    log_level: str = Field("INFO", validation_alias="LOG_LEVEL")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def secure_cookies(self) -> bool:
        return self.app_url.startswith("https://")

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [item.strip() for item in self.trusted_proxies.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    """Читает окружение один раз. В production .env не подхватывается."""
    env_file = None if os.environ.get("APP_ENV") == "production" else ".env"
    return Settings(_env_file=env_file)
