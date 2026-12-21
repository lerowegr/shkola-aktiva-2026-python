"""Отправка уведомлений ботом.

Кнопка «Открыть» — это и есть канал Mini App: она открывает сайт внутри
Telegram сразу на нужном экране. Кнопка Web App работает только по https,
поэтому локально вместо неё адрес строкой.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import quote

import httpx

from app.domain.notifications.worker import OutgoingMessage

logger = logging.getLogger("sha.telegram")


def escape_html(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def app_url() -> str:
    from app.core.config import get_settings

    return get_settings().app_url.rstrip("/")


def telegram_text(message: OutgoingMessage, base: str) -> str:
    lines = [f"<b>{escape_html(message.title)}</b>"]
    if message.body:
        lines.append(escape_html(message.body))
    if message.url and not base.startswith("https://"):
        absolute = message.url if not message.url.startswith("/") else f"{base}{message.url}"
        lines.append(escape_html(absolute))
    return "\n\n".join(lines)


def mini_app_link(url: str, base: str) -> str:
    path = url[len(base) :] or "/" if url.startswith(base) else url
    return f"{base}/tg?to={quote(path, safe='/')}" if path.startswith("/") else path


def telegram_button(message: OutgoingMessage, base: str) -> dict[str, object] | None:
    if message.arrival_notification_id and base.startswith("https://"):
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "Открыть миниапп",
                        "web_app": {"url": mini_app_link(f"/cabinet/arrival/{message.arrival_notification_id}", base)},
                    }
                ]
            ]
        }
    slot = None
    if message.url:
        import re

        slot = re.match(r"^/staff/interviews\?botSlot=([a-zA-Z0-9-]{1,40})$", message.url)
    if slot:
        callback = f"iv:slot:{slot.group(1)}"
        return {"inline_keyboard": [[{"text": "Открыть собеседование / ответить", "callback_data": callback}]]}
    if message.url == "/cabinet/interview":
        return {"inline_keyboard": [[{"text": "Собеседование в боте", "callback_data": "ivc:menu"}]]}
    if not message.url or not base.startswith("https://"):
        return None
    label = "Открыть анкету" if message.attachment == "parentConsent" else "Открыть"
    return {"inline_keyboard": [[{"text": label, "web_app": {"url": mini_app_link(message.url, base)}}]]}


def create_telegram_sender(
    token: str | None = None,
    base: str | None = None,
    document_sender: Callable[[str, OutgoingMessage], None] | None = None,
) -> Callable[[str, OutgoingMessage], None] | None:
    from app.core.config import get_settings

    token = (token or get_settings().telegram_bot_token or "").strip()
    if not token:
        return None
    base = (base or app_url()).rstrip("/")

    def send(chat_id: str, message: OutgoingMessage) -> None:
        if message.attachment == "parentConsent":
            if document_sender is None:
                raise RuntimeError("Отправка документа согласия подключается в тикете 15")
            document_sender(chat_id, message)
            return
        payload: dict[str, object] = {
            "chat_id": chat_id,
            "text": telegram_text(message, base),
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        markup = telegram_button(message, base)
        if markup:
            payload["reply_markup"] = markup
        response = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=15)
        if response.status_code >= 400:
            raise RuntimeError(f"Telegram: {response.status_code} {response.text[:200]}")

    return send
