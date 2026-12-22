from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.domain.seed import run_seed
from app.tests.seed.equivalence import compare_database_urls
from app.tests.seed.snapshot import compare_snapshots, seed_snapshot

EXPECTED = Path(__file__).parent / "data" / "expected_seed.json"
OWNER = "owner@example.test"


def test_seed_equivalent_to_old_seed_reference(db: Session) -> None:
    """База B (alembic + seed) совпадает с эталоном старого prisma/seed.ts."""
    run_seed(db, owner_email=OWNER)
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    problems = compare_snapshots(expected, seed_snapshot(db))
    assert problems == []


@pytest.mark.skipif(
    not (os.environ.get("SEED_AB_SOURCE_URL") and os.environ.get("SEED_AB_TARGET_URL")),
    reason="реальный A/B запускается release-qa с SEED_AB_SOURCE_URL и SEED_AB_TARGET_URL",
)
def test_seed_equivalent_to_database_a_when_urls_given() -> None:
    problems = compare_database_urls(
        os.environ["SEED_AB_SOURCE_URL"],
        os.environ["SEED_AB_TARGET_URL"],
    )
    assert problems == []
