#!/usr/bin/env python
"""Интеграционная проверка совместимости со старой PWA, VAPID и legacy-ассетами.

Запускает реальное приложение (uvicorn) с локально сгенерированными
VAPID-ключами и временным каталогом `LEGACY_PUBLIC_DIR` (в репозиторий ничего
не коммитится), затем проверяет по HTTP и в БД:

* страницы отдают тот же публичный VAPID-ключ, что и старая установка;
* `/sw.js`, `/manifest.webmanifest`, `/offline.html` отвечают с правильными
  заголовками, а `LEGACY_PUBLIC_DIR/_nuxt/*` и `/_fonts/*` доступны и защищены
  от обхода каталога;
* старая запись `push_subscriptions` не удаляется и не пересоздаётся при
  подписке нового устройства; отправщик использует тот же приватный VAPID-ключ
  и прежний payload `{title, body, url}` с TTL 24 часа;
* cookie сессии `sha_session` совместима со старым именем `__Secure-sha_session`.

Требует поднятую БД с сидом и фикстурами:

    DATABASE_URL=postgresql+psycopg://egor@localhost:5432/sha_run1_g \
    OWNER_EMAIL=owner@e2e.test .venv/bin/python frontend/e2e/fixtures.py
    DATABASE_URL=postgresql+psycopg://egor@localhost:5432/sha_run1_g \
    .venv/bin/python frontend/e2e/check_pwa_legacy.py
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://egor@localhost:5432/sha_run1_g")
os.environ.setdefault("DATABASE_URL", DATABASE_URL)
os.environ.setdefault("TEST_DATABASE_URL", DATABASE_URL)
EMAIL = os.environ.get("E2E_LOGIN", "anya@demo.local")
PASSWORD = os.environ.get("E2E_PASSWORD", "Candidate-password-123")


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate_vapid() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private_number = key.private_numbers().private_value
    private_raw = private_number.to_bytes(32, "big")
    public_raw = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return _b64url(public_raw), _b64url(private_raw)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_ready(url: str, process: subprocess.Popen[bytes], timeout: float = 25.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("uvicorn завершился до готовности")
        try:
            response = requests.get(url, timeout=1.5)
            if response.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.3)
    raise RuntimeError("Сервер не поднялся за отведённое время")


def main() -> int:
    public_key, private_key = generate_vapid()
    temp = Path(tempfile.mkdtemp(prefix="sha-legacy-e2e-"))
    legacy = temp / "legacy-public"
    (legacy / "_nuxt").mkdir(parents=True)
    (legacy / "_fonts").mkdir(parents=True)
    (legacy / "_nuxt" / "app.old.js").write_text("console.log('legacy');", encoding="utf-8")
    (legacy / "_fonts" / "old.woff2").write_bytes(b"wOF2legacy")
    (temp / "outside-secret.txt").write_text("secret", encoding="utf-8")

    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": DATABASE_URL,
            "TEST_DATABASE_URL": DATABASE_URL,
            "APP_URL": base_url,
            "TELEGRAM_BOT_USERNAME": "school_bot",
            "DEMO_MODE": "true",
            "NOTIFICATION_WORKER": "off",
            "VAPID_PUBLIC_KEY": public_key,
            "VAPID_PRIVATE_KEY": private_key,
            "VAPID_SUBJECT": "mailto:no-reply@example.com",
            "LEGACY_PUBLIC_DIR": str(legacy),
        }
    )
    log_path = temp / "server.log"
    log = log_path.open("wb")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=log,
    )
    old_endpoint = "https://push.example.invalid/sha-old-subscription"
    new_endpoint = "https://push.example.invalid/sha-new-subscription"
    old_id = "old-push-subscription-e2e"
    engine = None
    try:
        wait_ready(f"{base_url}/", process)

        # 1. Публичная конфигурация и страницы содержат тот же VAPID public key.
        landing = requests.get(f"{base_url}/", timeout=5)
        assert landing.status_code == 200, landing.status_code
        assert public_key in landing.text, "VAPID public key не попал в app-config главной"
        login_page = requests.get(f"{base_url}/login", timeout=5)
        assert login_page.status_code == 200
        assert public_key in login_page.text, "VAPID public key не попал в конфиг страницы входа"
        assert requests.get(f"{base_url}/api/push/public-key", timeout=5).json()["key"] == public_key

        # 2. PWA-файлы и legacy-ассеты.
        sw = requests.get(f"{base_url}/sw.js", timeout=5)
        assert sw.status_code == 200 and sw.headers.get("cache-control") == "no-cache"
        manifest = requests.get(f"{base_url}/manifest.webmanifest", timeout=5)
        assert manifest.status_code == 200 and manifest.json()["start_url"] == "/cabinet"
        assert manifest.headers.get("cache-control") == "no-cache"
        offline = requests.get(f"{base_url}/offline.html", timeout=5)
        assert offline.status_code == 200 and "Нет связи" in offline.text
        old_js = requests.get(f"{base_url}/_nuxt/app.old.js", timeout=5)
        assert old_js.status_code == 200, old_js.status_code
        assert old_js.headers.get("cache-control") == "public, max-age=31536000, immutable"
        assert old_js.headers.get("content-type", "").startswith("application/javascript")
        old_font = requests.get(f"{base_url}/_fonts/old.woff2", timeout=5)
        assert old_font.status_code == 200 and old_font.headers.get("content-type") == "font/woff2"
        assert requests.get(f"{base_url}/_nuxt/missing.js", timeout=5).status_code == 404
        traversal = requests.get(f"{base_url}/_nuxt/%2e%2e/outside-secret.txt", timeout=5)
        assert traversal.status_code == 404, traversal.status_code

        # 3. Старая cookie/сессия и вход по паролю работают.
        session_response = requests.post(
            f"{base_url}/api/auth/password-login",
            json={"email": EMAIL, "password": PASSWORD},
            headers={"Origin": base_url},
            timeout=5,
        )
        assert session_response.status_code == 200 and session_response.json().get("ok") is True
        token = session_response.cookies.get("sha_session")
        assert token, "нет cookie sha_session"
        cookie_check = requests.get(
            f"{base_url}/api/session", headers={"Cookie": f"__Secure-sha_session={token}"}, timeout=5
        )
        assert cookie_check.status_code == 200 and cookie_check.json()["user"]["email"] == EMAIL
        cabinet = requests.get(f"{base_url}/cabinet", cookies={"sha_session": token}, timeout=5)
        assert cabinet.status_code == 200 and "Здравствуйте" in cabinet.text

        # 4. Старая push-подписка: вставляем запись как из старой установки.
        from sqlalchemy import create_engine, delete, select
        from sqlalchemy.orm import sessionmaker

        from app.models import PushSubscriptions, Users

        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
        Session = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
        with Session() as db:
            user = db.execute(select(Users).where(Users.email == EMAIL)).scalar_one()
            db.execute(delete(PushSubscriptions).where(PushSubscriptions.endpoint.in_([old_endpoint, new_endpoint])))
            db.add(
                PushSubscriptions(
                    id=old_id,
                    userId=user.id,
                    endpoint=old_endpoint,
                    p256dh="old-p256dh-key",
                    auth="old-auth-key",
                )
            )
            db.commit()
            user_id = user.id

        subscribe = requests.post(
            f"{base_url}/api/push/subscribe",
            json={"endpoint": new_endpoint, "keys": {"p256dh": "new-p256dh", "auth": "new-auth"}},
            cookies={"sha_session": token},
            headers={"Origin": base_url},
            timeout=5,
        )
        assert subscribe.status_code == 200 and subscribe.json().get("ok") is True
        with Session() as db:
            rows = {
                row.endpoint: row
                for row in db.execute(select(PushSubscriptions).where(PushSubscriptions.userId == user_id)).scalars()
            }
            assert old_endpoint in rows, "старая push-подписка пропала после новой подписки"
            assert rows[old_endpoint].id == old_id
            assert new_endpoint in rows
            old_target = (rows[old_endpoint].endpoint, rows[old_endpoint].p256dh, rows[old_endpoint].auth)
            db.execute(delete(PushSubscriptions).where(PushSubscriptions.endpoint == new_endpoint))
            db.commit()

        # 5. Отправщик пуша использует приватный VAPID и прежний payload.
        os.environ["VAPID_PUBLIC_KEY"] = public_key
        os.environ["VAPID_PRIVATE_KEY"] = private_key
        os.environ["VAPID_SUBJECT"] = "mailto:no-reply@example.com"
        from app.core.config import get_settings

        get_settings.cache_clear()
        from app.domain.notifications import push_sender
        from app.domain.notifications.push_sender import create_push_sender
        from app.domain.notifications.worker import OutgoingMessage, PushTarget

        calls: list[dict[str, Any]] = []
        original = push_sender.webpush

        def fake_webpush(**kwargs: Any) -> None:
            calls.append(kwargs)

        push_sender.webpush = fake_webpush  # type: ignore[assignment]
        try:
            sender = create_push_sender()
            assert sender is not None
            sender(
                PushTarget(*old_target),
                OutgoingMessage("Новость", "Текст", "/cabinet/messages"),
            )
        finally:
            push_sender.webpush = original  # type: ignore[assignment]
        assert len(calls) == 1
        call = calls[0]
        assert call["subscription_info"]["endpoint"] == old_endpoint
        assert call["vapid_private_key"] == private_key
        assert call["ttl"] == 24 * 60 * 60
        assert json.loads(call["data"]) == {"title": "Новость", "body": "Текст", "url": "/cabinet/messages"}
        assert call["vapid_claims"]["sub"] == "mailto:no-reply@example.com"

        print("PWA legacy/совместимость: OK")
        print("  VAPID public key совпадает на /, /login и /api/push/public-key")
        print("  /_nuxt/* и /_fonts/* из LEGACY_PUBLIC_DIR доступны и защищены от traversal")
        print("  старые cookie sha_session и __Secure-sha_session принимаются")
        print("  старая push_subscriptions не удаляется при новой подписке; payload/TTL/VAPID прежние")
        return 0
    finally:
        if engine is not None:
            try:
                from sqlalchemy import create_engine, delete
                from sqlalchemy.orm import sessionmaker

                from app.models import PushSubscriptions

                cleanup_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
                Session = sessionmaker(bind=cleanup_engine)
                with Session() as db:
                    db.execute(
                        delete(PushSubscriptions).where(PushSubscriptions.endpoint.in_([old_endpoint, new_endpoint]))
                    )
                    db.commit()
                cleanup_engine.dispose()
            except Exception:
                pass
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        log.close()
        shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
