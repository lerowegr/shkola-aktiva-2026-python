"""Синтетические данные и метрики нагрузочного стенда.

Никаких реальных персональных данных: все имена/почты/телефоны — тестовые,
домен ``@loadtest.local``, номера из диапазона ``+7 999 000-00-00``.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from typing import Any

SCENARIOS = ("login", "application", "booking", "files", "notifications")
SYNTHETIC_DOMAIN = "loadtest.local"
SYNTHETIC_PASSWORD = "Loadtest-Pass-9"
SYNTHETIC_PHONE = "+7 999 000-00-00"
FACULTIES = ("МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ")
_FORMAT_VALUES = {
    "DIGITS": "1901234",
    "GROUP": "ТЦБМ23-2",
    "PHONE": SYNTHETIC_PHONE,
    "VK": "https://vk.com/loadtest_synthetic",
    "TELEGRAM": "@loadtest_synthetic",
}


def synthetic_email(run: str, index: int, kind: str = "c") -> str:
    return f"lt-{run}-{kind}{index}@{SYNTHETIC_DOMAIN}"


def synthetic_person(index: int) -> dict[str, str]:
    return {
        "lastName": "Нагрузкин",
        "firstName": f"Тест{index:05d}",
        "middleName": "",
        "course": str((index % 4) + 1),
        "faculty": FACULTIES[index % len(FACULTIES)],
        "studentId": f"19{index:05d}",
        "phone": SYNTHETIC_PHONE,
    }


def synthetic_answer(question: Mapping[str, Any], rng: random.Random) -> Any:
    """Детерминированный синтетический ответ на вопрос анкеты."""
    format_name = question.get("format")
    if format_name in _FORMAT_VALUES:
        return _FORMAT_VALUES[format_name]
    question_type = question.get("type")
    if question_type == "LONG_TEXT":
        text = (
            "Синтетический ответ нагрузочного теста: команда, сроки и ответственный подход. "
            "Данные вымышленные и не относятся к реальным людям."
        )
        max_length = question.get("maxLength")
        if isinstance(max_length, int) and max_length > 0:
            return text[:max_length]
        return text
    if question_type == "SINGLE_CHOICE":
        options = [str(item) for item in question.get("options") or []]
        return options[rng.randrange(len(options))] if options else "Тестовый вариант"
    if question_type == "MULTI_CHOICE":
        options = [str(item) for item in question.get("options") or []]
        if not options:
            return ["Тестовый вариант"]
        count = min(len(options), 1 + rng.randrange(2))
        return sorted(rng.sample(options, count))
    if question_type == "URL":
        return "https://example.invalid/loadtest/homework"
    return "Тестовый ответ"


def percentile(values: Sequence[float], quantile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.floor(quantile * len(ordered))))
    return float(ordered[index])


def metric_summary(latencies: Sequence[float], errors: int, business_errors: int = 0) -> dict[str, Any]:
    count = len(latencies)
    if count == 0:
        return {
            "requests": 0,
            "errors": 0,
            "business_errors": 0,
            "error_rate": 0.0,
            "p50_ms": 0.0,
            "p95_ms": 0.0,
            "p99_ms": 0.0,
            "max_ms": 0.0,
        }
    return {
        "requests": count,
        "errors": errors,
        "business_errors": business_errors,
        "error_rate": round(errors / count, 6),
        "p50_ms": round(percentile(latencies, 0.50), 2),
        "p95_ms": round(percentile(latencies, 0.95), 2),
        "p99_ms": round(percentile(latencies, 0.99), 2),
        "max_ms": round(max(latencies), 2),
    }


def evaluate_thresholds(
    summary: Mapping[str, Any],
    *,
    max_error_rate: float,
    max_p95_ms: float,
    min_rps: float = 0.0,
) -> dict[str, Any]:
    violations: list[dict[str, Any]] = []
    error_rate = float(summary.get("error_rate", 0.0))
    p95_ms = float(summary.get("p95_ms", 0.0))
    rps = float(summary.get("rps", 0.0))
    if error_rate > max_error_rate:
        violations.append(
            {"metric": "error_rate", "actual": error_rate, "threshold": max_error_rate}
        )
    if p95_ms > max_p95_ms:
        violations.append({"metric": "p95_ms", "actual": p95_ms, "threshold": max_p95_ms})
    if min_rps > 0 and rps < min_rps:
        violations.append({"metric": "rps", "actual": rps, "threshold": min_rps})
    return {"ok": not violations, "violations": violations}
