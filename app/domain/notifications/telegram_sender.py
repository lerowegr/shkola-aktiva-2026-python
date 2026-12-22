"""Отправка уведомлений ботом.

Кнопка «Открыть» — это и есть канал Mini App: она открывает сайт внутри
Telegram сразу на нужном экране, а вход происходит сам по подписи
Telegram (/tg?to=…). Кнопка Web App работает только по https, поэтому
локально вместо неё — адрес строкой.

Заявление родителя отправляется документом. Если подпись к документу не
влезает в лимит Telegram (1024 символа), сначала уходит текст с кнопкой,
затем документ с короткой подписью.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from app.domain.notifications.worker import OutgoingMessage

logger = logging.getLogger("sha.telegram")

PARENT_CONSENT_FILENAME = "Заявление для несовершеннолетних.docx"
PARENT_CONSENT_CAPTION = "Заявление для несовершеннолетних. Его нужно подписать у родителя или законного представителя."
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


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
    if path.startswith("/"):
        encoded = quote(path, safe="-_.!~*'()")
        return f"{base}/tg?to={encoded}"
    return path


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


def parent_consent_path() -> Path | None:
    """Ищет файл заявления в собранном или исходном public-каталоге."""
    root = Path(__file__).resolve().parents[3]
    for candidate in (
        root / "frontend" / "public" / "participation" / "parent-consent.docx",
        root / ".frontend-dist" / "participation" / "parent-consent.docx",
        root / "public" / "participation" / "parent-consent.docx",
    ):
        if candidate.is_file():
            return candidate
    return None


def _raise_for_telegram(response: httpx.Response) -> None:
    if response.status_code >= 400:
        raise RuntimeError(f"Telegram: {response.status_code} {response.text[:200]}")


def _post_message(token: str, payload: dict[str, Any]) -> None:
    response = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=15)
    _raise_for_telegram(response)


def _send_message(token: str, chat_id: str, message: OutgoingMessage, base: str) -> None:
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": telegram_text(message, base),
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    markup = telegram_button(message, base)
    if markup:
        payload["reply_markup"] = markup
    _post_message(token, payload)


def create_document_sender(token: str | None = None, base: str | None = None) -> Callable[[str, OutgoingMessage], None]:
    """Отправляет заявление родителя документом с подписью и кнопкой."""
    from app.core.config import get_settings

    resolved_token = (token if token is not None else get_settings().telegram_bot_token or "").strip()
    resolved_base = (base or app_url()).rstrip("/")

    def send(chat_id: str, message: OutgoingMessage) -> None:
        if not resolved_token:
            raise RuntimeError("Бот не настроен")
        path = parent_consent_path()
        if path is None:
            raise RuntimeError("Файл заявления для несовершеннолетних не найден")
        content = path.read_bytes()
        text = telegram_text(message, resolved_base)
        markup = telegram_button(message, resolved_base)
        caption = f"{text}\n\n{PARENT_CONSENT_CAPTION}"
        url = f"https://api.telegram.org/bot{resolved_token}/sendDocument"
        files = {"document": (PARENT_CONSENT_FILENAME, content, DOCX_MIME)}
        if len(caption) <= 1024:
            data: dict[str, str] = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
            if markup:
                data["reply_markup"] = json.dumps(markup, ensure_ascii=False)
            response = httpx.post(url, data=data, files=files, timeout=15)
            _raise_for_telegram(response)
            return
        _send_message(resolved_token, chat_id, message, resolved_base)
        response = httpx.post(
            url,
            data={"chat_id": chat_id, "caption": PARENT_CONSENT_CAPTION},
            files=files,
            timeout=15,
        )
        _raise_for_telegram(response)

    return send


def create_telegram_sender(
    token: str | None = None,
    base: str | None = None,
    document_sender: Callable[[str, OutgoingMessage], None] | None = None,
) -> Callable[[str, OutgoingMessage], None] | None:
    from app.core.config import get_settings

    resolved_token = (token if token is not None else get_settings().telegram_bot_token or "").strip()
    if not resolved_token:
        return None
    resolved_base = (base or app_url()).rstrip("/")
    send_document = document_sender or create_document_sender(resolved_token, resolved_base)

    def send(chat_id: str, message: OutgoingMessage) -> None:
        if message.attachment == "parentConsent":
            send_document(chat_id, message)
            return
        _send_message(resolved_token, chat_id, message, resolved_base)

    return send
