"""Отправка писем через SMTP; без SMTP_URL письмо печатается в лог."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger("sha.mail")


def send_mail(to: str, subject: str, text: str) -> None:
    settings = get_settings()
    smtp_url = (settings.smtp_url or "").strip()
    if not smtp_url:
        logger.info("\n[письмо] кому: %s\n[письмо] тема: %s\n%s", to, subject, text)
        return
    message = EmailMessage()
    message["From"] = (settings.mail_from or "").strip() or "Школа Актива <no-reply@example.com>"
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    from urllib.parse import urlsplit

    parsed = urlsplit(smtp_url)
    host = parsed.hostname or "localhost"
    port = parsed.port or (465 if parsed.scheme == "smtps" else 587)
    username = parsed.username
    password = parsed.password
    if parsed.scheme == "smtps":
        with smtplib.SMTP_SSL(host, port, timeout=20) as client:
            if username:
                client.login(username, password or "")
            client.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=20) as client:
            client.starttls()
            if username:
                client.login(username, password or "")
            client.send_message(message)
