"""Хранение текстов и фото сайта на сезон."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.site.content import (
    SECTION_KEYS,
    SiteContent,
    merge_content,
    photo_ids,
)
from app.domain.site.images import delete_image_files
from app.models import SiteContents, SiteImages

# Фото без ссылок живут час: загрузил, но ещё не сохранил — не потеряется.
ORPHAN_GRACE = timedelta(hours=1)


@dataclass(frozen=True)
class SaveSiteResult:
    ok: bool
    changed: list[str] = field(default_factory=list)
    removed_images: int = 0
    message: str | None = None


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def load_site_content(session: Session, season_id: str) -> SiteContent:
    """Тексты сайта на сезон: из базы поверх значений по умолчанию."""
    row = session.execute(select(SiteContents.data).where(SiteContents.seasonId == season_id)).scalar_one_or_none()
    return merge_content(row)


def save_site_content(
    session: Session,
    season_id: str,
    content: SiteContent,
    actor_id: str,
    now: datetime | None = None,
) -> SaveSiteResult:
    """Сохранить тексты целиком и убрать неиспользуемые фото сезона.

    Ссылки на фото проверяются: на сайте не должно быть дырок вместо фото.
    После сохранения убираются фото сезона, на которые больше никто не
    ссылается и которым больше часа. Проверка, запись и уборка идут в одной
    транзакции под замком сезона, чтобы не удалить фото, на которое только
    что сослались.
    """
    now = _naive_utc(now or utcnow())
    if not isinstance(content, SiteContent):
        content = SiteContent.model_validate(content)

    # Замок на тексты сезона: два сохранения не должны разойтись в проверке
    # ссылок и уборке фото.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"site-content:{season_id}"},
    )

    ids = photo_ids(content)
    if ids:
        found = session.execute(
            select(func.count()).select_from(SiteImages).where(SiteImages.seasonId == season_id, SiteImages.id.in_(ids))
        ).scalar_one()
        if found != len(ids):
            return SaveSiteResult(ok=False, message="Фото не найдено — загрузите его заново.")

    before = load_site_content(session, season_id)
    before_data = before.model_dump()
    content_data = content.model_dump()
    changed = [key for key in SECTION_KEYS if before_data[key] != content_data[key]]

    if changed:
        row = session.execute(
            select(SiteContents).where(SiteContents.seasonId == season_id).with_for_update()
        ).scalar_one_or_none()
        if row is None:
            session.add(
                SiteContents(
                    id=new_cuid(),
                    seasonId=season_id,
                    data=content_data,
                    updatedById=actor_id,
                    updatedAt=now,
                )
            )
        else:
            row.data = content_data
            row.updatedById = actor_id
            row.updatedAt = now

    orphan_query = select(SiteImages.id, SiteImages.storageKey).where(
        SiteImages.seasonId == season_id,
        SiteImages.createdAt < now - ORPHAN_GRACE,
    )
    if ids:
        orphan_query = orphan_query.where(SiteImages.id.notin_(ids))
    orphans = session.execute(orphan_query.with_for_update()).all()

    if orphans:
        session.execute(delete(SiteImages).where(SiteImages.id.in_([orphan.id for orphan in orphans])))
    session.commit()

    # Файлы удаляем после успешного коммита: если транзакция откатится,
    # строки останутся со своими файлами.
    for orphan in orphans:
        delete_image_files(orphan.storageKey)

    return SaveSiteResult(ok=True, changed=changed, removed_images=len(orphans))


def images_meta(
    session: Session,
    season_id: str,
    ids: list[str] | None = None,
) -> dict[str, dict[str, int]]:
    """Размеры фото — для srcset и пропорций без прыжков макета."""
    query = select(SiteImages.id, SiteImages.width, SiteImages.height).where(SiteImages.seasonId == season_id)
    if ids is not None:
        query = query.where(SiteImages.id.in_(ids))
    rows = session.execute(query).all()
    return {row.id: {"width": row.width, "height": row.height} for row in rows}
