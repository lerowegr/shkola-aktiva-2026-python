#!/usr/bin/env python3
"""Нагрузочный стенд: синтетические сценарии через httpx/asyncio.

Сценарии: вход по паролю (scrypt), работа с анкетой, запись на собеседование,
выдача загруженного файла, чтение/отметка уведомлений. Данные только
синтетические (``@loadtest.local``), реальные персональные данные не
создаются и не выводятся.

Подкоманды:
  run    — запустить нагрузку и записать JSON-отчёт;
  seed   — завести синтетических кандидатов/сессии/файлы в локальную базу;
  clean  — убрать всё, что завёл seed;
  queue  — замерить разбор синтетической очереди уведомлений.

Коды возврата run: 0 — пороги пройдены, 1 — пороги нарушены, 2 — ошибка.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import secrets
import stat
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402

from tools.loadtest.queue_bench import drain_synthetic_queue, is_local_database_url, normalize_database_url  # noqa: E402
from tools.loadtest.scenarios import (  # noqa: E402
    SCENARIOS,
    SYNTHETIC_DOMAIN,
    SYNTHETIC_PASSWORD,
    evaluate_thresholds,
    metric_summary,
    synthetic_answer,
    synthetic_email,
    synthetic_person,
)

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_PDF = b"%PDF-1.4\n% synthetic loadtest document\n%%EOF\n"


def sanitize_url(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunsplit((parsed.scheme, host, parsed.path.rstrip("/"), "", ""))


def cookie_header(token: str) -> str:
    return f"sha_session={token}; __Secure-sha_session={token}"


def read_seed_file(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Файл сессий должен содержать JSON-объект")
    candidates = data.get("candidates")
    if isinstance(candidates, list):
        normalized: list[dict[str, Any]] = []
        for item in candidates:
            if isinstance(item, str):
                normalized.append({"session": item})
            elif isinstance(item, dict) and item.get("session"):
                normalized.append(dict(item))
        data["candidates"] = normalized
    return data


class ScenarioStats:
    def __init__(self) -> None:
        self.latencies: list[float] = []
        self.errors = 0
        self.business_errors = 0
        self.statuses: dict[str, int] = {}
        self.bytes_total = 0
        self.flows = 0

    def record(
        self,
        *,
        latency_ms: float,
        status: int,
        error: bool,
        business_error: bool = False,
        bytes_count: int = 0,
    ) -> None:
        self.latencies.append(latency_ms)
        key = str(status)
        self.statuses[key] = self.statuses.get(key, 0) + 1
        if error:
            self.errors += 1
        if business_error:
            self.business_errors += 1
        self.bytes_total += bytes_count

    def summary(self) -> dict[str, Any]:
        result = metric_summary(self.latencies, self.errors, self.business_errors)
        result["statuses"] = dict(sorted(self.statuses.items()))
        result["flows"] = self.flows
        result["bytes_total"] = self.bytes_total
        return result


async def _call(
    client: httpx.AsyncClient,
    stats: ScenarioStats,
    scenario: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    json_body: Mapping[str, Any] | None = None,
    timeout: float = 20.0,
) -> tuple[bool, int, Any]:
    headers: dict[str, str] = {}
    if token:
        headers["Cookie"] = cookie_header(token)
    started = time.perf_counter()
    status = 0
    body: Any = None
    bytes_count = 0
    error = False
    try:
        response = await client.request(method, path, headers=headers, json=json_body, timeout=timeout)
        status = response.status_code
        bytes_count = len(response.content)
        if status >= 400:
            error = True
        content_type = response.headers.get("content-type", "")
        if "json" in content_type:
            try:
                body = response.json()
            except ValueError:
                body = None
    except httpx.TimeoutException:
        status = 599
        error = True
    except Exception:  # noqa: BLE001 - сетевую ошибку считаем ошибкой запроса
        status = 598
        error = True
    latency_ms = (time.perf_counter() - started) * 1000.0
    stats.record(latency_ms=latency_ms, status=status, error=error, bytes_count=bytes_count)
    if error:
        return False, status, body
    return True, status, body


class LoadRunner:
    def __init__(
        self,
        *,
        base_url: str,
        scenarios: list[str],
        rate: float,
        duration: float,
        concurrency: int,
        seed: int,
        tokens: dict[str, Any],
        timeout: float,
        require_login_ok: bool,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.scenarios = scenarios
        self.rate = rate
        self.duration = duration
        self.concurrency = concurrency
        self.seed = seed
        self.tokens = tokens
        self.timeout = timeout
        self.require_login_ok = require_login_ok
        self.candidates: list[dict[str, Any]] = list(tokens.get("candidates") or [])
        self.password = str(tokens.get("password") or SYNTHETIC_PASSWORD)
        self.run_id = str(tokens.get("run") or f"s{seed:x}")
        self.stats: dict[str, ScenarioStats] = {name: ScenarioStats() for name in scenarios}
        self.sequence = 0
        self._rng = random.Random(seed)

    def _next_sequence(self) -> int:
        self.sequence += 1
        return self.sequence

    def _candidate(self) -> dict[str, Any] | None:
        if not self.candidates:
            return None
        return self.candidates[self._rng.randrange(len(self.candidates))]

    async def flow(self, client: httpx.AsyncClient, scenario: str) -> None:
        stats = self.stats[scenario]
        stats.flows += 1
        if scenario == "login":
            await self._flow_login(client, stats)
        elif scenario == "application":
            await self._flow_application(client, stats)
        elif scenario == "booking":
            await self._flow_booking(client, stats)
        elif scenario == "files":
            await self._flow_files(client, stats)
        elif scenario == "notifications":
            await self._flow_notifications(client, stats)

    async def _flow_login(self, client: httpx.AsyncClient, stats: ScenarioStats) -> None:
        accounts = [candidate for candidate in self.candidates if candidate.get("email")]
        if accounts:
            candidate = accounts[self._rng.randrange(len(accounts))]
            email = str(candidate["email"])
            expect_ok = True
        else:
            email = synthetic_email(self.run_id, self._next_sequence(), "c")
            expect_ok = False
        ok, _status, body = await _call(
            client,
            stats,
            "login",
            "POST",
            "/api/auth/password-login",
            json_body={"email": email, "password": self.password},
            timeout=self.timeout,
        )
        if ok and expect_ok and isinstance(body, dict) and body.get("ok") is not True:
            stats.business_errors += 1
            if self.require_login_ok:
                stats.errors += 1

    async def _flow_application(self, client: httpx.AsyncClient, stats: ScenarioStats) -> None:
        candidate = self._candidate()
        if not candidate:
            return
        token = str(candidate.get("session") or "")
        ok, _status, body = await _call(
            client, stats, "application", "GET", "/api/cabinet/application", token=token, timeout=self.timeout
        )
        if not ok or not isinstance(body, dict):
            return
        data = body.get("data")
        if not isinstance(data, dict) or not data.get("editable"):
            return
        questions = [item for item in data.get("questions") or [] if isinstance(item, dict) and item.get("id")]
        if not questions:
            return
        question = questions[self._rng.randrange(len(questions))]
        answer = synthetic_answer(question, self._rng)
        saved, _status2, response_body = await _call(
            client,
            stats,
            "application",
            "POST",
            "/api/cabinet/application/answer",
            token=token,
            json_body={"questionId": question["id"], "value": answer},
            timeout=self.timeout,
        )
        if saved and isinstance(response_body, dict) and response_body.get("ok") is False:
            stats.business_errors += 1

    async def _flow_booking(self, client: httpx.AsyncClient, stats: ScenarioStats) -> None:
        candidate = self._candidate()
        if not candidate:
            return
        token = str(candidate.get("session") or "")
        ok, _status, body = await _call(
            client, stats, "booking", "GET", "/api/cabinet/interview", token=token, timeout=self.timeout
        )
        if not ok or not isinstance(body, dict):
            return
        slots = [item for item in body.get("slots") or [] if isinstance(item, dict) and item.get("id")]
        if body.get("booking") is None and slots:
            slot = slots[self._rng.randrange(len(slots))]
            booked, _status2, response_body = await _call(
                client,
                stats,
                "booking",
                "POST",
                "/api/cabinet/interview/book",
                token=token,
                json_body={"slotId": slot["id"]},
                timeout=self.timeout,
            )
            if booked and isinstance(response_body, dict) and response_body.get("ok") is False:
                stats.business_errors += 1

    async def _flow_files(self, client: httpx.AsyncClient, stats: ScenarioStats) -> None:
        with_files = [
            candidate
            for candidate in self.candidates
            if candidate.get("file_id") and candidate.get("session")
        ]
        if not with_files:
            return
        candidate = with_files[self._rng.randrange(len(with_files))]
        await _call(
            client,
            stats,
            "files",
            "GET",
            f"/api/files/{candidate['file_id']}",
            token=str(candidate["session"]),
            timeout=self.timeout,
        )

    async def _flow_notifications(self, client: httpx.AsyncClient, stats: ScenarioStats) -> None:
        candidate = self._candidate()
        if not candidate:
            return
        token = str(candidate.get("session") or "")
        await _call(
            client, stats, "notifications", "GET", "/api/notifications", token=token, timeout=self.timeout
        )
        ok, _status, body = await _call(
            client,
            stats,
            "notifications",
            "POST",
            "/api/notifications/read",
            token=token,
            json_body={"ids": []},
            timeout=self.timeout,
        )
        if ok and isinstance(body, dict) and body.get("ok") is False:
            stats.business_errors += 1
        await _call(
            client,
            stats,
            "notifications",
            "GET",
            "/api/notifications/preferences",
            token=token,
            timeout=self.timeout,
        )

    def available_scenarios(self) -> tuple[list[str], dict[str, str]]:
        skipped: dict[str, str] = {}
        available: list[str] = []
        has_sessions = any(candidate.get("session") for candidate in self.candidates)
        has_files = any(candidate.get("session") and candidate.get("file_id") for candidate in self.candidates)
        for scenario in self.scenarios:
            if scenario == "login":
                available.append(scenario)
            elif scenario in ("application", "booking", "notifications"):
                if has_sessions:
                    available.append(scenario)
                else:
                    skipped[scenario] = "нужен --seed-file с сессиями кандидатов"
            elif scenario == "files":
                if has_files:
                    available.append(scenario)
                else:
                    skipped[scenario] = "нужен --seed-file с сессиями и file_id"
            else:
                skipped[scenario] = "неизвестный сценарий"
        return available, skipped

    async def run(self) -> dict[str, Any]:
        available, skipped = self.available_scenarios()
        if not available:
            details = "; ".join(f"{key}: {value}" for key, value in skipped.items())
            raise ValueError("Нет доступных сценариев: " + details)
        started_at = datetime.now(UTC)
        loop = asyncio.get_running_loop()
        semaphore = asyncio.Semaphore(self.concurrency)
        pending: set[asyncio.Task[None]] = set()
        all_tasks: list[asyncio.Task[None]] = []
        limits = httpx.Limits(
            max_connections=max(self.concurrency * 2, 10),
            max_keepalive_connections=max(self.concurrency, 5),
        )
        launched = 0
        cancelled = 0
        reason = "время вышло"
        start = loop.time()
        deadline = start + self.duration
        interval = 1.0 / self.rate
        next_tick = start
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            limits=limits,
            headers={"User-Agent": "sha-loadtest/1"},
            follow_redirects=False,
        ) as client:
            while True:
                now = loop.time()
                if now >= deadline:
                    break
                if now < next_tick:
                    await asyncio.sleep(min(next_tick - now, deadline - now))
                    now = loop.time()
                    if now >= deadline:
                        break
                await semaphore.acquire()
                scenario = available[launched % len(available)]

                async def worker(name: str = scenario) -> None:
                    try:
                        await self.flow(client, name)
                    finally:
                        semaphore.release()

                task = asyncio.create_task(worker())
                all_tasks.append(task)
                pending.add(task)
                task.add_done_callback(self._forget_task(pending))
                launched += 1
                next_tick = max(next_tick + interval, loop.time())
            if pending:
                await asyncio.wait(pending, timeout=min(10.0, max(1.0, self.timeout)))
                still = {task for task in pending if not task.done()}
                for task in still:
                    task.cancel()
                    cancelled += 1
                if still:
                    await asyncio.gather(*still, return_exceptions=True)
                    reason = "не все запросы завершились за время ожидания"
        completed = sum(1 for task in all_tasks if task.done() and not task.cancelled())
        cancelled = sum(1 for task in all_tasks if task.cancelled())
        elapsed = max(loop.time() - start, 1e-9)
        total_latencies = [value for stats in self.stats.values() for value in stats.latencies]
        total_errors = sum(stats.errors for stats in self.stats.values())
        total_business = sum(stats.business_errors for stats in self.stats.values())
        overall = metric_summary(total_latencies, total_errors, total_business)
        total_requests = overall["requests"]
        overall["rps"] = round(total_requests / elapsed, 2) if total_requests else 0.0
        thresholds = {
            "max_error_rate": self.max_error_rate,
            "max_p95_ms": self.max_p95_ms,
            "min_rps": self.min_rps,
        }
        verdict = evaluate_thresholds(overall, **thresholds)
        report = {
            "ok": bool(verdict["ok"]),
            "base_url": sanitize_url(self.base_url),
            "started_at": started_at.isoformat(),
            "elapsed_seconds": round(elapsed, 3),
            "stopped_reason": reason,
            "config": {
                "scenarios": self.scenarios,
                "available": available,
                "rate": self.rate,
                "duration": self.duration,
                "concurrency": self.concurrency,
                "seed": self.seed,
                "login_mode": "accounts" if any(c.get("email") for c in self.candidates) else "absent",
            },
            "thresholds": thresholds,
            "launched": launched,
            "completed": completed,
            "cancelled": cancelled,
            "overall": overall,
            "scenarios": {name: stats.summary() for name, stats in self.stats.items() if name in available},
            "skipped": skipped,
            "violations": verdict["violations"],
        }
        return report

    @staticmethod
    def _forget_task(pending: set[asyncio.Task[None]]) -> Any:
        def callback(task: asyncio.Task[None]) -> None:
            pending.discard(task)
            if not task.cancelled():
                task.exception()

        return callback

    max_error_rate: float = 0.05
    max_p95_ms: float = 3000.0
    min_rps: float = 0.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="loadtest",
        description="Нагрузочный стенд «Школы Актива»: синтетические сценарии и JSON-отчёт.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Запустить нагрузочный сценарий")
    run.add_argument("--base-url", default="http://127.0.0.1:8000", help="URL проверяемого стенда")
    run.add_argument(
        "--scenario",
        default="all",
        help="Сценарий или список через запятую: login, application, booking, files, notifications, all",
    )
    run.add_argument("--rate", type=float, default=5.0, help="Скорость запуска сценариев в секунду")
    run.add_argument("--duration", type=float, default=30.0, help="Длительность нагрузки, сек")
    run.add_argument("--concurrency", type=int, default=50, help="Максимум одновременных сценариев")
    run.add_argument("--seed", type=int, default=42, help="Сид генератора синтетических данных")
    run.add_argument("--seed-file", type=Path, help="JSON с сессиями/аккаунтами от подкоманды seed")
    run.add_argument("--seed-file-password", dest="seed_password", default=None, help=argparse.SUPPRESS)
    run.add_argument("--timeout", type=float, default=20.0, help="Таймаут запроса, сек")
    run.add_argument("--max-error-rate", type=float, default=0.05, help="Порог доли ошибок (0..1)")
    run.add_argument("--max-p95-ms", type=float, default=3000.0, help="Порог p95, мс")
    run.add_argument("--min-rps", type=float, default=0.0, help="Минимальная пропускная способность, запросов/с")
    run.add_argument(
        "--require-login-ok",
        action="store_true",
        help="Считать неуспешный вход по существующему аккаунту ошибкой",
    )
    run.add_argument("--out", type=Path, help="Файл JSON-отчёта (по умолчанию stdout)")

    seed = sub.add_parser("seed", help="Завести синтетические данные в локальную БД")
    seed.add_argument("--database-url", required=True)
    seed.add_argument("--candidates", type=int, default=100)
    seed.add_argument("--staff", type=int, default=5)
    seed.add_argument("--run-id", default=None)
    seed.add_argument("--uploads-dir", type=Path, default=Path(os.environ.get("UPLOADS_DIR", "uploads")))
    seed.add_argument("--open-application", action="store_true", help="Открыть приём анкет (только локальная БД)")
    seed.add_argument("--with-slots", action="store_true", help="Создать слоты и приглашения для сценария booking")
    seed.add_argument("--with-notifications", action="store_true", help="Создать уведомления и очередь")
    seed.add_argument("--allow-remote", action="store_true", help="Разрешить нелокальную БД (осторожно)")
    seed.add_argument("--out", type=Path, required=True, help="Файл с токенами сессий (chmod 600, не в git)")

    clean = sub.add_parser("clean", help="Удалить синтетические данные @loadtest.local")
    clean.add_argument("--database-url", required=True)
    clean.add_argument("--uploads-dir", type=Path, default=Path(os.environ.get("UPLOADS_DIR", "uploads")))
    clean.add_argument("--allow-remote", action="store_true")

    queue = sub.add_parser("queue", help="Замерить разбор синтетической очереди уведомлений")
    queue.add_argument("--database-url", required=True)
    queue.add_argument("--limit", type=int, default=1000)
    queue.add_argument("--batch-size", type=int, default=100)
    queue.add_argument("--allow-remote", action="store_true")
    queue.add_argument("--out", type=Path)
    return parser


def _require_local(database_url: str, allow_remote: bool, *, action: str) -> None:
    if not is_local_database_url(database_url) and not allow_remote:
        raise ValueError(f"{action}: нелокальная БД запрещена без --allow-remote")


def cmd_seed(args: argparse.Namespace) -> int:
    if args.candidates <= 0 or args.staff < 0:
        raise ValueError("--candidates должен быть > 0, --staff >= 0")
    _require_local(args.database_url, args.allow_remote, action="seed")
    if args.open_application and not is_local_database_url(args.database_url):
        raise ValueError("--open-application разрешён только для локальной БД")
    if args.with_slots and args.staff < 1:
        raise ValueError("--with-slots требует --staff >= 1")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app.core.ids import new_cuid
    from app.core.security.passwords import hash_password
    from app.core.time import utcnow
    from app.models import (
        Applications,
        AssessmentInvites,
        AssessmentSessions,
        AuditLogs,
        InterviewSlots,
        NotificationDeliveries,
        Notifications,
        Roles,
        Seasons,
        Sessions,
        SlotInterviewers,
        Stages,
        Uploads,
        UserRoles,
        Users,
    )

    run_id = args.run_id or secrets.token_hex(4)
    now = utcnow()
    password_hash = hash_password(SYNTHETIC_PASSWORD)
    engine = create_engine(normalize_database_url(args.database_url), pool_pre_ping=True)
    uploads_dir = args.uploads_dir
    uploads_dir.mkdir(parents=True, exist_ok=True)
    created_files: list[str] = []
    try:
        with Session(engine) as session:
            season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
            if season is None:
                raise ValueError("Нет текущего сезона — сначала выполните сид")
            role = session.execute(select(Roles).where(Roles.slug == "loadtest")).scalar_one_or_none()
            if role is None:
                role = Roles(
                    id=new_cuid(),
                    slug="loadtest",
                    name="Нагрузочный тест",
                    description="Синтетические организаторы @loadtest.local",
                    permissions=["applications.view_all"],
                    isSystem=False,
                    priority=1,
                    createdAt=now,
                    updatedAt=now,
                )
                session.add(role)
                session.flush()
            if args.open_application:
                stage = session.execute(
                    select(Stages).where(Stages.seasonId == season.id, Stages.kind == "APPLICATION")
                ).scalar_one_or_none()
                if stage is None:
                    raise ValueError("Нет этапа APPLICATION")
                stage.mode = "AUTO"
                stage.opensAt = now - timedelta(days=1)
                stage.closesAt = now + timedelta(days=7)
            if args.with_slots:
                stage = session.execute(
                    select(Stages).where(Stages.seasonId == season.id, Stages.kind == "INTERVIEW")
                ).scalar_one_or_none()
                if stage is None:
                    raise ValueError("Нет этапа INTERVIEW")
                stage.mode = "OPEN"
                stage.opensAt = now - timedelta(days=1)
                stage.closesAt = now + timedelta(days=14)

            staff_records: list[dict[str, Any]] = []
            for index in range(args.staff):
                email = synthetic_email(run_id, index, "s")
                person = synthetic_person(index)
                user = Users(
                    id=new_cuid(),
                    email=email,
                    firstName="Орг" + person["firstName"],
                    lastName="Нагрузкин",
                    status="ACTIVE",
                    isOwner=False,
                    mustChangePassword=False,
                    onboardedAt=now,
                    passwordHash=password_hash,
                    passwordSetAt=now,
                    course=person["course"],
                    faculty=person["faculty"],
                    phone=person["phone"],
                    updatedAt=now,
                    createdAt=now,
                )
                session.add(user)
                session.flush()
                session.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=now))
                token = secrets.token_urlsafe(32)
                session.add(
                    Sessions(
                        id=new_cuid(),
                        sessionToken=token,
                        userId=user.id,
                        expires=now + timedelta(hours=3),
                        createdAt=now,
                    )
                )
                staff_records.append({"email": email, "session": token, "user_id": user.id})

            candidates: list[dict[str, Any]] = []
            assessment_session: AssessmentSessions | None = None
            master_id = str(staff_records[0]["user_id"]) if staff_records else ""
            if args.with_slots:
                assessment_session = AssessmentSessions(
                    id=new_cuid(),
                    seasonId=season.id,
                    title=f"loadtest:{run_id}",
                    startsAt=now + timedelta(days=2),
                    capacity=max(args.candidates, 1),
                    reserve=False,
                    createdAt=now,
                    updatedAt=now,
                )
                session.add(assessment_session)
                session.flush()

            for index in range(args.candidates):
                email = synthetic_email(run_id, index, "c")
                person = synthetic_person(index)
                telegram_id = None
                if args.with_notifications:
                    run_hash = int(hashlib.sha256(run_id.encode()).hexdigest()[:12], 16)
                    telegram_id = str(900_000_000_000 + (run_hash % 100_000_000) * 1000 + index)
                user = Users(
                    id=new_cuid(),
                    email=email,
                    firstName=person["firstName"],
                    lastName=person["lastName"],
                    status="ACTIVE",
                    isOwner=False,
                    mustChangePassword=False,
                    onboardedAt=now,
                    passwordHash=password_hash,
                    passwordSetAt=now,
                    course=person["course"],
                    faculty=person["faculty"],
                    studentId=person["studentId"],
                    phone=person["phone"],
                    telegramId=telegram_id,
                    updatedAt=now,
                    createdAt=now,
                )
                session.add(user)
                session.flush()
                token = secrets.token_urlsafe(32)
                session.add(
                    Sessions(
                        id=new_cuid(),
                        sessionToken=token,
                        userId=user.id,
                        expires=now + timedelta(hours=3),
                        createdAt=now,
                    )
                )
                storage_key = f"{secrets.token_hex(16)}.pdf"
                path = uploads_dir / storage_key
                path.write_bytes(SYNTHETIC_PDF)
                created_files.append(str(path))
                upload = Uploads(
                    id=new_cuid(),
                    userId=user.id,
                    filename="loadtest.pdf",
                    mime="application/pdf",
                    size=len(SYNTHETIC_PDF),
                    storageKey=storage_key,
                    createdAt=now,
                )
                session.add(upload)
                session.flush()

                application_id: str | None = None
                slot_id: str | None = None
                if args.with_slots and assessment_session is not None:
                    application = Applications(
                        id=new_cuid(),
                        seasonId=season.id,
                        userId=user.id,
                        status="SUBMITTED",
                        lastName=person["lastName"],
                        firstName=person["firstName"],
                        submittedAt=now,
                        createdAt=now,
                        updatedAt=now,
                    )
                    session.add(application)
                    session.flush()
                    application_id = application.id
                    session.add(
                        AssessmentInvites(
                            id=new_cuid(),
                            sessionId=assessment_session.id,
                            applicationId=application.id,
                            invitedAt=now,
                            attended=True,
                            reserveQueued=False,
                            reserveOffered=False,
                            answer="GOING",
                            answeredAt=now,
                        )
                    )
                    start_at = (now + timedelta(days=3)).replace(hour=7, minute=0, second=0, microsecond=0)
                    start_at = start_at + timedelta(minutes=50 * index)
                    slot = InterviewSlots(
                        id=new_cuid(),
                        seasonId=season.id,
                        startsAt=start_at,
                        endsAt=start_at + timedelta(minutes=45),
                        location="Нагрузка",
                        capacity=1,
                        createdById=master_id,
                        createdAt=now,
                    )
                    session.add(slot)
                    session.flush()
                    slot_id = slot.id
                    session.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=master_id))

                if args.with_notifications:
                    notification = Notifications(
                        id=new_cuid(),
                        userId=user.id,
                        category="SYSTEM",
                        title="Нагрузка: синтетическое уведомление",
                        body="Только для нагрузочного теста.",
                        key=f"loadtest:{run_id}:{index}",
                        arrivalOptions=[],
                        createdAt=now,
                    )
                    session.add(notification)
                    session.flush()
                    session.add(
                        NotificationDeliveries(
                            id=new_cuid(),
                            notificationId=notification.id,
                            userId=user.id,
                            channel="TELEGRAM",
                            status="PENDING",
                            attempts=0,
                            scheduledAt=now,
                            createdAt=now,
                        )
                    )

                candidates.append(
                    {
                        "email": email,
                        "session": token,
                        "user_id": user.id,
                        "file_id": upload.id,
                        "application_id": application_id,
                        "slot_id": slot_id,
                    }
                )

            session.add(
                AuditLogs(
                    id=new_cuid(),
                    action="loadtest.seed",
                    createdAt=now,
                    meta={"run": run_id, "candidates": args.candidates, "staff": args.staff},
                )
            )
            session.commit()
    finally:
        engine.dispose()

    payload = {
        "run": run_id,
        "password": SYNTHETIC_PASSWORD,
        "candidates": candidates,
        "staff": staff_records,
        "files": len(created_files),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(args.out, stat.S_IRUSR | stat.S_IWUSR)
    print(
        f"Заведено: run={run_id}, кандидатов {args.candidates}, организаторов {args.staff}, "
        f"файлов {len(created_files)}. Токены: {args.out} (chmod 600, не коммитить)."
    )
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    _require_local(args.database_url, args.allow_remote, action="clean")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from sqlalchemy import create_engine, delete, select
    from sqlalchemy.orm import Session

    from app.models import (
        AssessmentSessions,
        AuditLogs,
        InterviewSlots,
        LoginAttempts,
        Roles,
        Sessions,
        Uploads,
        UserRoles,
        Users,
    )

    engine = create_engine(normalize_database_url(args.database_url), pool_pre_ping=True)
    removed_users = 0
    removed_slots = 0
    removed_files = 0
    file_keys: list[str] = []
    try:
        with Session(engine) as session:
            users = session.execute(select(Users).where(Users.email.like(f"%@{SYNTHETIC_DOMAIN}"))).scalars().all()
            ids = [user.id for user in users]
            if ids:
                file_keys = [
                    str(key)
                    for key in session.execute(
                        select(Uploads.storageKey).where(Uploads.userId.in_(ids))
                    ).scalars()
                ]
                session.execute(delete(AuditLogs).where(AuditLogs.actorId.in_(ids)))
                session.execute(delete(Sessions).where(Sessions.userId.in_(ids)))
                session.execute(delete(UserRoles).where(UserRoles.userId.in_(ids)))
                session.execute(delete(Users).where(Users.id.in_(ids)))
                removed_users = len(ids)
                slots = session.execute(
                    select(InterviewSlots.id).where(InterviewSlots.createdById.in_(ids))
                ).scalars().all()
                if slots:
                    session.execute(delete(InterviewSlots).where(InterviewSlots.id.in_(slots)))
                    removed_slots = len(slots)
            session.execute(delete(Roles).where(Roles.slug == "loadtest"))
            session.execute(delete(AssessmentSessions).where(AssessmentSessions.title.like("loadtest:%")))
            session.execute(delete(LoginAttempts).where(LoginAttempts.email.like(f"%@{SYNTHETIC_DOMAIN}")))
            session.execute(delete(AuditLogs).where(AuditLogs.action.in_(["loadtest.seed", "loadtest.clean"])))
            session.commit()
    finally:
        engine.dispose()
    for key in file_keys:
        if not key or "/" in key or "\\" in key or ".." in key:
            continue
        path = args.uploads_dir / key
        if path.is_file():
            path.unlink()
            removed_files += 1
    print(
        f"Убрано: пользователей {removed_users}, слотов {removed_slots}, файлов {removed_files}."
    )
    return 0


def cmd_queue(args: argparse.Namespace) -> int:
    _require_local(args.database_url, args.allow_remote, action="queue")
    result = drain_synthetic_queue(
        args.database_url,
        limit=args.limit,
        batch_size=args.batch_size,
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if args.rate <= 0 or args.duration <= 0 or args.concurrency <= 0:
        raise ValueError("--rate, --duration и --concurrency должны быть положительными")
    if not 0 <= args.max_error_rate <= 1:
        raise ValueError("--max-error-rate должен быть в диапазоне 0..1")
    if args.max_p95_ms <= 0:
        raise ValueError("--max-p95-ms должен быть положительным")
    tokens = read_seed_file(args.seed_file)
    if args.seed_password:
        tokens["password"] = args.seed_password
    if args.scenario.strip() == "all":
        requested = list(SCENARIOS)
    else:
        requested = [part.strip() for part in args.scenario.split(",") if part.strip()]
    unknown = [name for name in requested if name not in SCENARIOS]
    if unknown:
        raise ValueError("Неизвестные сценарии: " + ", ".join(unknown))
    runner = LoadRunner(
        base_url=args.base_url,
        scenarios=requested,
        rate=args.rate,
        duration=args.duration,
        concurrency=args.concurrency,
        seed=args.seed,
        tokens=tokens,
        timeout=args.timeout,
        require_login_ok=args.require_login_ok,
    )
    runner.max_error_rate = args.max_error_rate
    runner.max_p95_ms = args.max_p95_ms
    runner.min_rps = args.min_rps
    report = asyncio.run(runner.run())
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
        print(
            f"Проверок: запросов {report['overall']['requests']}, ошибок {report['overall']['errors']}, "
            f"p95 {report['overall']['p95_ms']} мс. Отчёт: {args.out}"
        )
    else:
        print(rendered)
    return 0 if report["ok"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return cmd_run(args)
        if args.command == "seed":
            return cmd_seed(args)
        if args.command == "clean":
            return cmd_clean(args)
        if args.command == "queue":
            return cmd_queue(args)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Ошибка: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
