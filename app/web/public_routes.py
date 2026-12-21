"""Публичные служебные маршруты и медиа сайта.

robots.txt, sitemap.xml, llms.txt и /media/site/<id>/<ширина>.webp не
требуют входа. Тексты сайта и сезон берутся из базы.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import msk_format
from app.db.session import get_db
from app.domain.site.content import has_content
from app.domain.site.images import IMAGE_WIDTHS, site_images_dir
from app.domain.site.store import load_site_content
from app.domain.stages import current_season
from app.models import SiteImages

router = APIRouter()

PHOTO_ID_RE = re.compile(r"^[a-z0-9]{20,40}$")
PHOTO_FILE_RE = re.compile(r"^(\d+)\.webp$")


def _site_url() -> str:
    return get_settings().app_url.removesuffix("/")


def _day(value: datetime) -> str:
    return f"{msk_format(value, 'd MMMM yyyy')} г."


@router.get("/robots.txt")
def robots_txt() -> Response:
    """Поисковикам — только публичная часть."""
    url = _site_url()
    text = "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            "Disallow: /cabinet",
            "Disallow: /staff",
            "Disallow: /login",
            "Disallow: /invite/",
            "Disallow: /tg",
            "Disallow: /api/",
            "",
            f"Sitemap: {url}/sitemap.xml",
            "",
        ]
    )
    return Response(content=text, headers={"Content-Type": "text/plain; charset=utf-8"})


@router.get("/sitemap.xml")
def sitemap_xml() -> Response:
    """Публичная страница одна — главная."""
    url = _site_url()
    text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{url}/</loc><changefreq>weekly</changefreq></url>\n"
        "</urlset>\n"
    )
    return Response(content=text, headers={"Content-Type": "application/xml; charset=utf-8"})


@router.get("/llms.txt")
def llms_txt(session: Annotated[Session, Depends(get_db)]) -> Response:
    """Краткая выжимка сайта для нейросетевых поисковиков."""
    url = _site_url()
    season = current_season(session)
    if season is None:
        text = f"# Школа Актива\n\nСайт: {url}/\n"
        return Response(content=text, headers={"Content-Type": "text/markdown; charset=utf-8"})

    content = load_site_content(session, str(season["id"]))
    lines = [
        f"# Школа Актива {season['year']}",
        "",
        f"> {content.hero.tagline}",
        "",
        f"Сайт и регистрация: {url}/",
        "",
    ]

    if has_content(content, "about"):
        lines.append(f"## {content.about.title}")
        lines.append("")
        lines.append(content.about.text)
        lines.extend(f"- {point}" for point in content.about.points)
        lines.append("")

    lines.append(f"## {content.selection.title}")
    lines.append("")
    if content.selection.intro:
        lines.append(content.selection.intro)
        lines.append("")
    stages = cast(list[dict[str, Any]], season.get("stages") or [])
    for stage in stages:
        opens_at = stage.get("opensAt")
        closes_at = stage.get("closesAt")
        if opens_at is not None and closes_at is not None:
            when = f"с {_day(opens_at)} по {_day(closes_at)}"
        elif opens_at is not None:
            when = f"с {_day(opens_at)}"
        else:
            when = "даты объявят позже"
        kind = stage["kind"]
        kind_key = kind.value if hasattr(kind, "value") else str(kind)
        steps = content.selection.steps
        step_text = getattr(steps, kind_key, "")
        lines.append(f"- {stage['title']} ({when}): {step_text}")
    lines.append("")

    if has_content(content, "program"):
        program = content.program
        lines.append(f"## {program.title}")
        lines.append("")
        for card in program.items:
            suffix = f": {card.text}" if card.text else ""
            lines.append(f"- {card.title}{suffix}")
        lines.append("")
    if has_content(content, "people"):
        people = content.people
        lines.append(f"## {people.title}")
        lines.append("")
        for person in people.items:
            suffix = f" — {person.role}" if person.role else ""
            lines.append(f"- {person.name}{suffix}")
        lines.append("")
    if has_content(content, "venue"):
        venue = content.venue
        lines.append(f"## {venue.title}")
        lines.append("")
        lines.append(", ".join(part for part in (venue.place, venue.dates) if part))
        lines.append(venue.text)
        lines.append("")
    if has_content(content, "faq"):
        lines.append(f"## {content.faq.title}")
        lines.append("")
        for faq_item in content.faq.items:
            lines.append(f"### {faq_item.question}")
            lines.append("")
            lines.append(faq_item.answer)
            lines.append("")
    return Response(content="\n".join(lines), headers={"Content-Type": "text/markdown; charset=utf-8"})


@router.get("/media/site/{id}/{file}")
def media_site(
    id: str,
    file: str,
    session: Annotated[Session, Depends(get_db)],
) -> Response:
    """Фото сайта: /media/site/<id>/<ширина>.webp. Кеш вечный."""
    match = PHOTO_FILE_RE.fullmatch(file)
    width = int(match.group(1)) if match else None
    if width not in IMAGE_WIDTHS or not PHOTO_ID_RE.fullmatch(id):
        raise HTTPException(status_code=404, detail="Фото не найдено.")

    storage_key = session.execute(select(SiteImages.storageKey).where(SiteImages.id == id)).scalar_one_or_none()
    if storage_key is None or "\x00" in storage_key:
        raise HTTPException(status_code=404, detail="Фото не найдено.")

    try:
        base = site_images_dir().resolve()
        target = (base / f"{storage_key}-{width}.webp").resolve()
        if not target.is_relative_to(base) or not target.is_file():
            raise HTTPException(status_code=404, detail="Фото не найдено.")
        data = target.read_bytes()
    except (OSError, ValueError):
        raise HTTPException(status_code=404, detail="Фото не найдено.") from None

    return Response(
        content=data,
        headers={
            "Content-Type": "image/webp",
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
