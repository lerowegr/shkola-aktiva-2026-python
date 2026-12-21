"""Итог и статус оценки: статус считается по баллам, а не хранится."""

from __future__ import annotations

from typing import Any


def review_summary(criteria: list[dict[str, Any]], scores: list[dict[str, Any]]) -> dict[str, Any]:
    total_max = sum(int(item["maxScore"]) for item in criteria)
    known = {item["id"] for item in criteria}
    counted = [score for score in scores if score["criterionId"] in known]
    if not counted:
        return {"total": None, "max": total_max, "status": "new"}
    total = sum(int(score["score"]) for score in counted)
    done = all(any(score["criterionId"] == item["id"] for score in counted) for item in criteria)
    return {"total": total, "max": total_max, "status": "done" if done else "progress"}


def allowed_scores(criterion: dict[str, Any]) -> list[int]:
    described = sorted(
        {
            int(level["score"])
            for level in (criterion.get("levels") or [])
            if isinstance(level, dict)
            and str(level.get("text") or "").strip() != ""
            and isinstance(level.get("score"), int)
            and 0 <= level["score"] <= int(criterion["maxScore"])
        }
    )
    if described:
        return described
    return list(range(int(criterion["maxScore"]) + 1))


def valid_score(criterion: dict[str, Any], score: int) -> bool:
    return score in allowed_scores(criterion)
