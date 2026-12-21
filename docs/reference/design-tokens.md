# Дизайн-токены и шрифты

Источник — `app/assets/css/main.css`, `docs/brand.md` и `nuxt.config.ts`.
Перенос: `frontend/src/styles/main.css` (Tailwind 4, без `tailwind.config`).

## Токены

`@theme static` обязателен: без `static` Tailwind 4 выводит только
встретившиеся в классах переменные, и `var(--color-brand-*)` из Three.js /
инлайн-стилей оказывается пустым. В собранном `assets/main-*.css` проверяются
все 14 брендовых и смысловые токены (тест `test_pwa_assets.py`).

### Шрифты (`--font-*`, 5)

| Токен | Значение |
|---|---|
| `--font-sans` | `-apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", system-ui, sans-serif` |
| `--font-display` | `"Konkovo", "Inter", system-ui, sans-serif` |
| `--font-serif` | `"Cormorant", Georgia, serif` |
| `--font-script` | `"Bickham Script One", "Cormorant", Georgia, serif` |
| `--font-retro` | `"Retrogression", "Konkovo", system-ui, sans-serif` |

### Брендовая палитра (`--color-brand-*`, 14)

| Основной | Светлый |
|---|---|
| `green #2ce718` | `green-soft #c6ffa8` |
| `purple #be2aff` | `purple-soft #e9b6ff` |
| `orange #ff8511` | `orange-soft #ffdbac` |
| `blue #1c63ff` | `blue-soft #a7bfff` |
| `yellow #ffcc00` | `yellow-soft #fff2bb` |
| `black #252525` | `white #fdfdfb` |
| `red #f60301` | `red-soft #ffa9a8` |

### Смысловые токены

| Токен | Значение | Назначение |
|---|---|---|
| `--color-ink` | `#252525` | основной текст, 15:1 на бумаге |
| `--color-ink-soft` | `#5c5c5c` | второстепенный текст, 6.6:1 |
| `--color-paper` | `#fdfdfb` | фон |
| `--color-card` | `#ffffff` | карточки/поля |
| `--color-line` | `#e6e6e1` | границы |
| `--color-accent` | `#1c63ff` | ссылки/главные кнопки, белый текст 4.9:1 |
| `--color-accent-ink` | `#ffffff` | текст на accent |
| `--color-lime` | `#c6ffa8` | знак ША, плашки |
| `--color-danger` | `#d40000` | ошибки, 5.4:1 |
| `--color-ok` | `#0f7a08` | успех |

Контраст мелкого текста ≥ 4.5:1 сохранён; значения не менять без сверки с
`docs/brand.md`.

## Базовые правила

- `html { -webkit-text-size-adjust: 100%; color-scheme: light; }`,
  `body` → `bg-paper font-sans text-ink antialiased`.
- `.font-display, .font-script, .font-retro { font-synthesis: none; }` —
  у Konkovo/рукописных одно начертание, браузер не должен дорисовывать жирный.
- Тонкие брендовые скроллбары: Firefox `scrollbar-width/color`, WebKit
  `::-webkit-scrollbar` 10px, thumb 3px transparent border, radius 999px,
  opacity 0.25 / 0.45 hover. `html.landing` скрывает системную полосу — на
  главной своя `LandingScrollbar`.
- Нативный маркер `summary` скрыт.
- `.staff-page-*` переходы только при `prefers-reduced-motion: no-preference`
  (0.22s ease / cubic-bezier(0.2, 0, 0, 1), сдвиг 8px/4px).
- `.landing-button`, `.landing-button--primary`, `.landing-button--ghost`
  (min-h 13, rounded-full, px-6, focus-visible outline accent, active
  translate/scale; primary `bg-ink text-paper`, ghost `border-ink/15
  bg-card/70 backdrop-blur`).
- `@source "../../../app/templates";` — чтобы Tailwind собирал и классы,
  используемые в серверном HTML Jinja-шаблонов до монтирования островов.
- Все анимации уважают `prefers-reduced-motion` (JS-модули проверяют
  `prefersReducedMotion()`, CSS оборачивает keyframes в
  `@media (prefers-reduced-motion: no-preference)`).

## Шрифты и лицензии

- **Konkovo** — `/fonts/konkovo.woff2`, `@font-face` 400 normal swap.
  В файле нет лицензии; флаг встраивания «только просмотр» — перед публичным
  релизом нужно решение владельца/юридическая проверка.
- **Retrogression** — `/fonts/retrogression.woff2`, 400 normal swap. В
  шрифте нет цифр: числа им не набирать (выпадут в fallback). Лицензия не
  зафиксирована.
- **Bickham Script One** — `/fonts/bickham-script-one.woff2`, 400 normal
  swap. Неофициальная кириллизация коммерческого шрифта Adobe — рискованно
  для публичной раздачи; вариант замены — только в логотипе кривыми/SVG или
  открытый аналог.
- **Cormorant** — self-hosted (OFL): `cormorant-{latin,cyrillic}-{normal,italic}.woff2`,
  weight `400 700`, unicode-range latin/cyrillic, `font-display: swap`.
  Файлы взяты из собранного `@nuxt/fonts` старого релиза.
- **Inter** — self-hosted (OFL): `inter-{latin,cyrillic}.woff2`,
  weight `400 700`, `font-display: swap`. Замена SF Pro (SF Pro нельзя
  выкладывать по лицензии Apple; на устройствах Apple он системный через
  `-apple-system`).
- В рантайме нет запросов к Google Fonts/CDN: все шрифты раздаются с
  нашего домена (`/fonts/*`), пути проверяются тестом. В `base.html.j2`
  добавлены `preload` для Konkovo и Inter.

## Ассеты

`frontend/public/` перенесён из старого `public/`: `brand/` (логотипы,
маскоты, объекты, стикеры, текстуры, `og.jpg`), `fonts/`, `icons/`,
`favicon-32.png`, `offline.html`, `participation/parent-consent.docx`.
`uploads/` в статику сборки не попадает. Генерация стикеров
(`scripts/make-stickers.ts` в исходнике) в рантайм не входит; готовые
`brand/stickers/*.webp` и раскладка `landing/stickers.ts` перенесены.
