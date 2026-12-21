"""Jinja2-окружение и карта ассетов Vite.

Страницы рендерятся Jinja2; Vite кладёт hashed-файлы в `.frontend-dist` и
`.vite/manifest.json`. Шаблоны не знают про хеши: `vite_entry("landing")`
собирает `<link rel=stylesheet>`, modulepreload и `<script type=module>`.
Пропавший manifest — ошибка сборки/старта, а не тихая отдача страниц без
стилей.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from app.core.time import msk_date, msk_day, msk_format, msk_input_value, msk_time

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST_DIR = PROJECT_ROOT / ".frontend-dist"
DEFAULT_PUBLIC_DIR = PROJECT_ROOT / "frontend" / "public"
DEFAULT_TEMPLATES_DIR = PROJECT_ROOT / "app" / "templates"


class FrontendManifestError(RuntimeError):
    """Сборка Vite не найдена или manifest.json неполный."""


def frontend_dist_dir() -> Path:
    raw = os.environ.get("FRONTEND_DIST_DIR")
    if not raw:
        return DEFAULT_DIST_DIR
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True)
class ViteEntry:
    file: str
    css: tuple[str, ...]
    imports: tuple[str, ...]


class FrontendManifest:
    """Чтение Vite manifest.json и разрешение имён входов."""

    def __init__(self, dist_dir: Path | str | None = None) -> None:
        self.dist_dir = Path(dist_dir) if dist_dir is not None else frontend_dist_dir()

    @property
    def manifest_path(self) -> Path:
        return self.dist_dir / ".vite" / "manifest.json"

    def load(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise FrontendManifestError(
                f"Нет собранного клиента: не читается {self.manifest_path}. Запустите `npm run build` в frontend/."
            ) from error
        if not isinstance(raw, dict):
            raise FrontendManifestError(f"Битый manifest Vite: {self.manifest_path}")
        return raw

    @staticmethod
    def _find_key(manifest: dict[str, dict[str, Any]], name: str) -> str | None:
        candidates = (name, f"src/entries/{name}.ts", f"src/entries/{name}.js", f"{name}.ts", f"{name}.js")
        for candidate in candidates:
            if candidate in manifest:
                return candidate
        for key in manifest:
            if key.endswith(f"/{name}.ts") or key.endswith(f"/{name}.js"):
                return key
        return None

    def entry(self, name: str) -> ViteEntry:
        manifest = self.load()
        key = self._find_key(manifest, name)
        if key is None:
            raise FrontendManifestError(f"В manifest Vite нет входа {name!r}")
        record = manifest.get(key) or {}
        file = record.get("file")
        if not isinstance(file, str) or not file:
            raise FrontendManifestError(f"У входа {name!r} нет файла в manifest Vite")

        css: list[str] = [str(item) for item in record.get("css", [])]
        imports: list[str] = []
        seen: set[str] = {key}
        queue = [str(item) for item in record.get("imports", [])]
        while queue:
            import_key = queue.pop(0)
            if import_key in seen:
                continue
            seen.add(import_key)
            imported = manifest.get(import_key)
            if not imported:
                continue
            imported_file = imported.get("file")
            if isinstance(imported_file, str) and imported_file and imported_file not in imports:
                imports.append(imported_file)
            for css_file in imported.get("css", []):
                if str(css_file) not in css:
                    css.append(str(css_file))
            queue.extend(str(item) for item in imported.get("imports", []))
        return ViteEntry(file=file, css=tuple(css), imports=tuple(imports))

    def asset_url(self, name: str, kind: str = "script") -> str:
        entry = self.entry(name)
        if kind == "script":
            return f"/{entry.file}"
        if kind == "style":
            if not entry.css:
                raise FrontendManifestError(f"У входа {name!r} нет CSS")
            return f"/{entry.css[0]}"
        raise FrontendManifestError(f"Неизвестный вид ассета: {kind!r}")

    def tags(self, name: str) -> Markup:
        entry = self.entry(name)
        parts: list[str] = []
        for css_file in entry.css:
            parts.append(f'<link rel="stylesheet" href="/{css_file}">')
        for imported in entry.imports:
            parts.append(f'<link rel="modulepreload" href="/{imported}">')
        parts.append(f'<script type="module" src="/{entry.file}"></script>')
        return Markup("\n".join(parts))


def _inline_json(value: Any) -> Markup:
    """JSON для <script>: без возможности закрыть тег и выйти из разметки."""
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = "null"
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return Markup(text)


def build_environment(manifest: FrontendManifest, templates_dir: Path | str | None = None) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir or DEFAULT_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "xml", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals.update(
        {
            "vite_entry": manifest.tags,
            "asset_url": manifest.asset_url,
            "msk_format": msk_format,
            "msk_date": msk_date,
            "msk_day": msk_day,
            "msk_time": msk_time,
            "msk_input_value": msk_input_value,
        }
    )
    env.filters["json_script"] = _inline_json
    # Фильтры и глобалы кабинета организатора/админки (тикет 29) живут в
    # общем Jinja-окружении, чтобы staff-шаблоны рендерились тем же env.
    from app.web.staff import register_staff_filters

    register_staff_filters(env)
    return env


class WebRenderer:
    """Собирает Jinja2-окружение и отдаёт HTMLResponse."""

    def __init__(
        self,
        dist_dir: Path | str | None = None,
        templates_dir: Path | str | None = None,
    ) -> None:
        self.manifest = FrontendManifest(dist_dir)
        self.env = build_environment(self.manifest, templates_dir)

    def render_string(self, template_name: str, context: dict[str, Any]) -> str:
        return self.env.get_template(template_name).render(**context)

    def render(self, template_name: str, context: dict[str, Any], status_code: int = 200) -> HTMLResponse:
        html = self.render_string(template_name, context)
        return HTMLResponse(html, status_code=status_code)
