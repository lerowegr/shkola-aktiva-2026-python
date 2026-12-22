# Клиентский конвейер: Jinja2 + Vite, без Nuxt

Документация тикета 27. Исходник — Nuxt 4 SSR; целевая реализация —
серверный HTML на Jinja2 и клиентские Vue 3-острова, собираемые Vite.

## Структура

```
frontend/
  package.json, vite.config.ts, tsconfig.json, vitest.config.ts
  pwa/manifest.webmanifest        эталон манифеста PWA
  public/                         статика из старого public/ + self-host шрифты
  scripts/build.mjs               vite build + esbuild SW + workbox injectManifest
  src/
    styles/main.css               Tailwind 4, @theme static, @source app/templates
    entries/landing.ts            /  → LandingApp
    entries/test.ts               /test → ShaTest
    entries/shared.ts             кабинеты/админка: UI, App*, хуки, авто-монтирование
    entries/pwa.ts                /sw.js (prompt), UpdateBar, DemoBar, usePush
    entries/telegram.ts           Telegram Mini App boot
    islands/mount.ts              монтирование по data-island-root + JSON props
    sw/sw.ts, sw/safe-url.ts      service worker
    landing/*                     cta, pixel-maps, glass-objects, voxel-scene,
                                  motion, ribbon, stickers, mascot-eyes, support
    games/*                       чистые модули игр + тесты
    shared/*                      чистые TS-модули (перенос lib/*)
    utils/*                       moscow, calendar, avatar, rich-help, telegram
    composables/*                 useAction, useAutosave, useFacultyFilter,
                                  usePush, useSession, useStopwatch, useTelegramLogin
    components/
      landing/*                   17 компонентов лендинга (Vue 3 SFC, явные импорты)
      ui/*                        9 UI-примитивов
      app/*                       Mark, Header, UpdateBar, DemoBar,
                                  NotificationBell, StageTimeline, StaffNav
      game/ShaTest.vue            тест; GameShaTest.vue — псевдоним имени
app/
  templates/base.html.j2, partials/head.html.j2
  templates/layouts/{default,staff}.html.j2
  templates/pages/{index,test,error}.html.j2
  web/templating.py               Jinja-окружение, FrontendManifest, asset_url, vite_entry
  web/pages.py                    маршруты / и /test, зависимости page_config,
                                  get_site_data, get_landing_user, get_test_user
  web/site_data.py                DEFAULT_CONTENT, merge_content, landing_cta, SEO
  web/static.py                   /assets, /sw.js, /manifest.webmanifest, статика,
                                  legacy /_nuxt и /_fonts
  web/headers.py                  PrivateNoindexMiddleware (X-Robots-Tag: noindex)
  web/__init__.py                 include_web(app)
```

## Сборка

```bash
cd frontend
npm install
npm run build        # vite build → ../.frontend-dist, затем sw.js
npm test             # vitest: 28 файлов, 195 тестов
npm run typecheck    # vue-tsc --noEmit
```

`npm run build` (см. `frontend/scripts/build.mjs`):

1. Vite собирает входы `landing`, `test`, `shared`, `pwa`, `telegram` с
   `manifest: true` в `.frontend-dist/.vite/manifest.json`. CSS Tailwind 4
   собирается в `assets/main-*.css`.
2. `frontend/pwa/manifest.webmanifest` копируется в `.frontend-dist/`.
3. `src/sw/sw.ts` бандлится esbuild'ом, затем `workbox-build` в режиме
   `injectManifest` вписывает опись публичных файлов в `sw.js`.
4. Сборка падает, если нет нужных входов manifest, в precache попал HTML
   (кроме `offline.html`), `three`/`gsap`-чанк или `/api/`-путь, либо
   остался неразвёрнутый `__WB_MANIFEST`.

Three.js (`manualChunks: three`) и GSAP (`manualChunks: gsap`) остаются
динамическими чанками: их импортируют только `Hero.vue` и `motion.ts`.
Оба чанка исключены из precache (`maximumFileSizeToCacheInBytes = 300 КБ`
и `globIgnores`).

## Шаблоны и острова

Базовый шаблон `app/templates/base.html.j2` повторяет head `nuxt.config.ts`
(viewport, theme-color, apple-mobile-web-app-*, favicon, apple-touch-icon,
manifest, preload шрифтов), кладёт публичную конфигурацию
`<script type="application/json" id="app-config">` и подключает `pwa` и
`telegram` на всех страницах. Страницы дополняют `head_extra` (OG, canonical,
JSON-LD) и `page_scripts` (`{{ vite_entry("landing") }}` и т.п.).

`frontend/src/islands/mount.ts`:

- сервер кладёт данные в
  `<script type="application/json" data-island-props="ИМЯ">`;
- корень острова — `<div data-island-root="ИМЯ">`; его серверное содержимое
  является fallback без JS и заменяется Vue-приложением при монтировании;
- `mountIsland(name, component)` и `autoMount(registry)` идемпотентны
  (`data-island-mounted`).

Главная `/` рендерится сервером полностью (все непустые разделы, CTA,
FAQ, JSON-LD Organization/FAQPage, OG/canonical), а `entries/landing.ts`
монтирует `landing/LandingApp.vue` с теми же данными. Если JS или
динамический чанк не загрузился, серверный HTML остаётся читаемым.

`/test` — `pages/test.html.j2` + `entries/test.ts` + `ShaTest.vue`.
Серверный обработчик проверяет сессию (`get_test_user`):
без сессии → `302 /login?from=%2Ftest`, при `mustChangePassword` →
`302 /password`; `needsProfile` страницу не блокирует. Тест грузит
`GET /api/cabinet/test` и отправляет `POST /api/cabinet/test/submit` из
браузера; правильные ответы в HTML/пропсы не попадают.

Для страниц тикетов 28/29:

```jinja
{% extends "layouts/default.html.j2" %}   {# или "layouts/staff.html.j2" #}
{% block page %}
  <div data-island-root="AppHeader"></div>
  ...
{% endblock %}
{% block page_scripts %}{{ vite_entry("shared") }}{% endblock %}
```

`entries/shared.ts` импортирует стили, экспортирует все `Ui*`, общие `App*`,
хуки и утилиты и автоматически монтирует объявленные `data-island-root` из
своего реестра. Пропсы передаются тем же JSON-скриптом.

## Python: Jinja и раздача

Интегратору: в `app/main.py` (после подключения API-роутеров и до `return app`)
добавить:

```python
from app.web import include_web

...
include_web(app)
```

`include_web`:

- проверяет наличие `.frontend-dist/.vite/manifest.json` и падает
  `FrontendManifestError` при отсутствии сборки (обойти для отладки можно
  `require_manifest=False`, но не в production);
- добавляет `PrivateNoindexMiddleware` (`/cabinet/**`, `/staff/**`, `/login`,
  `/invite/**`, `/tg` → `X-Robots-Tag: noindex`; `/` и `/test` не трогает);
- подключает `create_static_router` и `create_web_router`.

`app/web/templating.py`:

- `FrontendManifest(dist_dir)` читает `.vite/manifest.json`;
- `asset_url(name, kind="script"|"style")` возвращает hashed URL или бросает
  `FrontendManifestError` (нет manifest/входа/CSS);
- `vite_entry(name)` возвращает `<link rel=stylesheet>`, `modulepreload` для
  статических импортов и `<script type=module>`;
- фильтр `json_script` экранирует `<`, `>`, `&` в `\u003c`, `\u003e`,
  `\u0026`, чтобы JSON в `<script>` нельзя было закрыть тегом;
- Jinja autoescape включён (`html`, `xml`, `j2`), `StrictUndefined`.

Зависимости страниц (`app/web/pages.py`) переопределяемы в тестах и при
интеграции:

- `page_config` → `PageConfig` из `app.core.config.get_settings()`
  (`APP_URL`, `TELEGRAM_BOT_USERNAME`, `VAPID_PUBLIC_KEY`, `DEMO_MODE`,
  `PWA_DEV=1`);
- `get_site_data(session)` → `SiteDataResult(data|error)`; сейчас читает
  `app.domain.stages.current_season` и `site_contents` и повторяет чистые
  правила `lib/site/content.ts`/`lib/site/landing.ts`/`app/landing/cta.ts`;
  ошибка БД логируется и даёт страницу 503 без трассировки;
- `get_landing_user` → сессия, ошибка считается гостем;
- `get_test_user` → `require`-сессия для `/test`.

`app/main.py` подключает `include_web(app)`, `candidate_pages_router` и
`staff_pages_router`; `jinja2` уже в `pyproject.toml` и `uv.lock`. Сборка
клиента обязательна перед запуском web (`npm run build` в `frontend/`);
манифест читается из `.frontend-dist` (`FRONTEND_DIST_DIR`).

## Static и переходный период

`app/web/static.py` отдаёт:

- `/assets/*` из `.frontend-dist/assets` — `Cache-Control: public, max-age=31536000, immutable`;
- `/sw.js`, `/manifest.webmanifest`, `/offline.html` — `Cache-Control: no-cache`;
- `/favicon-32.png`, `/icons/*`, `/fonts/*`, `/brand/*`, `/participation/*` —
  из `.frontend-dist` или `frontend/public` с явным MIME (webp, woff2, png,
  docx и т.д.);
- старые `/_nuxt/*` и `/_fonts/*` — из read-only каталога
  `LEGACY_PUBLIC_DIR` (или `<repo>/legacy-public`, если каталог есть).
  Пути защищены от `..`; при отсутствии каталога — 404. На сервере каталог
  старого релиза лежит в `/root/sha-site/legacy-public` и монтируется
  read-only в `/app/legacy-public` (минимум 30 дней после переключения, см.
  `docs/deploy.md`).

## Тесты

- TS/Vitest: 11 портированных файлов (`app/landing` 3, `app/games` 6,
  `app/utils` 2) + тесты `shared/*`, `moscow`, `telegram`, `safeUrl`,
  `useAction`, `useAutosave`, `stages`.
- Python: `app/tests/web/test_templates_and_pages.py`,
  `app/tests/web/test_pwa_assets.py` (pytest ищет тесты в `app/tests` по
  `pyproject.toml`, поэтому они лежат там, а не в `tests/web`).
- Запуск: `cd frontend && npm test && npm run typecheck && npm run build`;
  `ruff check .`, `mypy app`, `pytest app/tests/web`.

## Что осталось вне тикета

- Интеграция выполнена: `app/main.py` подключает `include_web`, страницы
  тикетов 28–29 и API 06–26; тикеты 25/27/28/29 сведены в основной ветке.
- Playwright/Lighthouse и проверка на реальных устройствах/стенде со старой
  PWA и VAPID-ключами — ручной/интеграционный этап тикетов 30 и приёмки.
- Лицензии Konkovo/Bickham/Retrogression требуют решения владельца (см.
  `docs/reference/design-tokens.md`).
