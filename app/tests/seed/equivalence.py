"""Harness сверки двух баз по естественным ключам.

Основной тест сверяет новую базу с эталоном из старого seed. Для реального
A/B на копии старого проекта: задайте SEED_AB_SOURCE_URL и SEED_AB_TARGET_URL
(или вызовите compare_database_urls из release-qa).
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.tests.seed.snapshot import compare_snapshots, seed_snapshot


def compare_database_urls(source_url: str, target_url: str) -> list[str]:
    source_engine = create_engine(source_url)
    target_engine = create_engine(target_url)
    try:
        with Session(source_engine) as source_session, Session(target_engine) as target_session:
            return compare_snapshots(seed_snapshot(source_session), seed_snapshot(target_session))
    finally:
        source_engine.dispose()
        target_engine.dispose()
