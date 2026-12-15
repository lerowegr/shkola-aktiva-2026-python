# 27 — Клиентский фундамент, лендинг и PWA

## 1. Цель и результат

После выполнения тикета в новом репозитории есть единый клиентский конвейер Jinja2 + Vite/TypeScript + Tailwind 4: дизайн-токены, шрифты, общие макеты и UI-примитивы, публичный лендинг `/` с Three.js/GSAP-анимациями, публичная страница теста `/test`, офлайн-страница, манифест и service worker. Старая установленная PWA и существующие подписки на пуши продолжают работать без переподписки: те же `/sw.js`, `/manifest.webmanifest`, origin, scope `/`, иконки, VAPID-ключи и формат push-сообщений; в период перехода по старым путям доступны старые хешированные ассеты. Результат демонстрируется сборкой Vite, прохождением портированных тестов `app/landing`, `app/games`, `app/utils`, проверкой манифеста/SW в браузере, установкой PWA с нуля, обновлением старой PWA и приходом пуша на старую подписку.

## 2. Источник в старом проекте

- Маршруты API (потребляются, но реализуются серверными тикетами):
  - `GET /api/site` — `server/api/site.get.ts` → `{ season, content }` (тикет 24);
  - `GET /api/season` — `server/api/season.get.ts` → `{ season }` (тикет 09/24);
  - `GET /api/session` — `server/api/session.get.ts` (тикет 05/06);
  - `GET /api/cabinet/test`, `POST /api/cabinet/test/submit` — `server/api/cabinet/test.get.ts`, `test/submit.post.ts` (тикет 25);
  - `POST /api/notifications/read`, `GET /api/notifications` — `server/api/notifications*` (тикеты 21/22);
  - `POST /api/auth/logout` — `server/api/auth/logout.post.ts` (тикет 06);
  - `POST /api/push/subscribe`, `POST /api/push/unsubscribe` — `server/api/push/*` (тикет 22);
  - `GET /api/avatars/[key]` — используется в `StaffAvatar`/профиле (тикет 24/08).
- Публичные HTTP-маршруты: `/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/media/site/[id]/[file]` реализуются тикетом 24; тикет 27 обеспечивает для них общий шаблон/статические ресурсы и не дублирует их логику. `/offline.html` — статический файл из `public/offline.html`.
- Страницы (зона 27):
  - `/` — `app/pages/index.vue`;
  - `/test` — `app/pages/test.vue` (доступ по сессии: `app/middleware/auth.global.ts` относит `/test` к `needsUser`; редиректы на `/login` и `/password` — контракт 06/28).
  - Остальные 44 страницы распределены: 18 в тикете 28, 26 в тикете 29 (включая `tg.vue`).
- Общий каркас и макеты:
  - `nuxt.config.ts` (шрифты, PWA, routeRules, head, runtimeConfig);
  - `app/app.vue`, `app/layouts/default.vue`, `app/layouts/staff.vue`, `app/middleware/auth.global.ts`;
  - `app/assets/css/main.css`; `docs/brand.md`;
  - `app/plugins/telegram.client.ts`; `app/utils/telegram.ts`;
  - `app/service-worker/sw.ts`; `public/offline.html`; `public/icons/*`, `public/fonts/*`, `public/favicon-32.png`, `public/brand/*`, `public/participation/parent-consent.docx`;
  - сгенерированный манифест: `.output/public/manifest.webmanifest` и `.output/public/sw.js` (эталон полей манифеста и precache).
- Компоненты (33 из 88, зона 27):
  - `app/components/landing/*` (17): `About.vue`, `CtaPanel.vue`, `Faq.vue`, `Finale.vue`, `Footer.vue`, `Header.vue`, `Hero.vue`, `History.vue`, `Interlude.vue`, `Marquee.vue`, `Mascot.vue`, `People.vue`, `PhotoSlider.vue`, `Program.vue`, `Scrollbar.vue`, `Selection.vue`, `Venue.vue`;
  - `app/components/ui/*` (9): `Button.vue`, `Checkbox.vue`, `DatePicker.vue`, `DateTime.vue`, `Input.vue`, `Notice.vue`, `Select.vue`, `Textarea.vue`, `Time.vue`;
  - общие `app/components/app/*` (6): `Mark.vue`, `Header.vue`, `UpdateBar.vue`, `DemoBar.vue`, `NotificationBell.vue`, `StageTimeline.vue`;
  - `app/components/game/ShaTest.vue` (1) — используется на `/test`; остальные 11 игровых компонентов и 7 остальных `app/*` (6 карточных + `InviteForm`) относятся к 28/29; `app/components/dash/*` — к 29; `app/components/form/*` — к 28; `app/components/staff/*` (18), `admin/*` (6) — к 29.
  - `app/utils/chart.ts` относится к 29 (графики дашбордов); остальные утилиты — к 27.
- Клиентские модули и хуки:
  - `app/landing/cta.ts`, `glass-objects.ts`, `mascot-eyes.ts`, `motion.ts`, `pixel-maps.ts`, `ribbon.ts`, `stickers.ts`, `support.ts`, `voxel-scene.ts`;
  - `app/games/rng.ts`, `memory.ts`, `slide.ts`, `catch.ts`, `merge.ts`, `pixel.ts`, `quiz.ts`, `sha-test-questions.ts`, `snake.ts`, `tetris.ts` (чистая логика игр; общие типы/правила — `lib/games/rules.ts`);
  - `app/composables/useAction.ts`, `useAutosave.ts`, `useFacultyFilter.ts`, `usePush.ts`, `useSession.ts`, `useStopwatch.ts`, `useTelegramLogin.ts`; `useAdminSections.ts` и `useAssessmentNotes.ts` — зона 29;
  - `app/utils/moscow.ts`, `calendar.ts`, `avatar.ts`, `rich-help.ts`, `telegram.ts`;
  - общие чистые модули, нужные клиенту (дублируют серверные правила, но читаются браузером): `lib/permissions.ts`, `lib/profile/faculty.ts`, `lib/profile/onboarding.ts` (`COURSES`, `FACULTIES`, `checkOnboarding`, `checkCredentials`, `suggestAnswers`), `lib/profile/display.ts`, `lib/auth/password-rules.ts`, `lib/auth/login.ts`, `lib/applications/form.ts`, `lib/applications/review.ts`, `lib/assessment/rules.ts` (клиентские `ASSESSMENT_CHANGE_MS`, `placeLine`, `canChangeAnswer`), `lib/interviews/booking.ts` только типы, `lib/site/content.ts` (схема/подписи/`hasContent`), `lib/games/rules.ts`, `lib/participation/form.ts`, `lib/participation/arrival-poll.ts`, `lib/admin/segments.ts`, `lib/auth/miniapp-entry.ts`, `lib/stages.ts`; тикеты 28/29 используют их из общего `frontend/src/shared/`.
- Бот / worker / скрипты:
  - `bot/entry.ts` (`entryKeyboard`, `entryGreeting` — deep links `/tg?screen=test|site`) и `bot/main.ts` — тикеты 19/20; 27 учитывает контракт ссылок `/tg?...`;
  - `scripts/make-stickers.ts` (генерация `public/brand/stickers/*.webp` из объектов/маскотов/логотипов с белой обводкой; запускать только при смене исходных картинок) — диспозиция в тикете 03; ассеты и раскладка `app/landing/stickers.ts` входят в 27;
  - `scripts/share.sh` — dev-утилита старого проекта, в новый стек не переносится (тикет 03/30).
- Существующие тесты (11 файлов `app`):
  - `app/landing/cta.test.ts`, `ribbon.test.ts`, `stickers.test.ts`;
  - `app/games/games.test.ts`, `merge.test.ts`, `pixel.test.ts`, `quiz.test.ts`, `snake.test.ts`, `tetris.test.ts`;
  - `app/utils/calendar.test.ts`, `rich-help.test.ts`.
  - Плюс серверные тесты правил, чьи клиентские копии используются: `lib/auth/password-rules.test.ts`, `lib/auth/login.test.ts`, `lib/profile/onboarding.test.ts`, `lib/profile/faculty.test.ts`, `lib/applications/form.test.ts`, `lib/assessment/rules.test.ts`, `lib/site/content.test.ts`, `lib/site/landing.test.ts`, `lib/games/rules.test.ts` (некоторые проверяют сервер; клиентские функции должны совпадать по контракту).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

#### Сборка и шаблоны

- Исходник — Nuxt 4 SSR; целевая реализация — FastAPI + Jinja2 для HTML и Vite для CSS/JS/TS. Страницы рендерятся сервером, данные для первого кадра передаются в шаблон (JSON в `<script type="application/json" data-island-props>`), интерактивность монтируется клиентскими островами/модулями.
- Точки входа Vite (предлагаемые пути, согласуются с каркасом тикета 01):
  - `frontend/src/styles/main.css` — перенос `app/assets/css/main.css` (Tailwind 4 + `@theme static`);
  - `frontend/src/shared/*` — чистые TS-модули;
  - `frontend/src/landing/*` — перенос `app/landing/*`; `frontend/src/games/*` — перенос `app/games/*`;
  - `frontend/src/entries/landing.ts`, `test.ts`, `shared.ts`, `pwa.ts` (регистрация SW/UpdateBar, `usePush`, `NotificationBell`, `DemoBar`);
  - `frontend/src/sw/sw.ts` — перенос `app/service-worker/sw.ts`;
  - `frontend/public/*` — статика из `public/` (шрифты, иконки, бренд, `offline.html`, `participation/parent-consent.docx`, `favicon-32.png`);
  - `app/templates/base.html.j2`, `app/templates/partials/*.html.j2`, `app/templates/pages/index.html.j2`, `app/templates/pages/test.html.j2`;
  - результат сборки — `.frontend-dist/` (каталог уже в `.gitignore`: `vite build` + `workbox injectManifest`), FastAPI раздаёт hashed-ассеты и публичную статику; Jinja получает карту manifest (Vite `manifest.json`) и подставляет `<script type="module" src=…>`, `<link rel="stylesheet" href=…>`, preload для шрифтов.
- HTML-каркас (`base.html.j2`) обязан повторять head из `nuxt.config.ts`:
  - `<html lang="ru">`, `viewport: width=device-width, initial-scale=1, viewport-fit=cover`, `theme-color: #252525`;
  - `<title>%s — Школа Актива</title>` (для главной `titleTemplate: "%s"` — заголовок «Школа Актива 2026» без суффикса);
  - `meta description` (главная — из `content.hero.tagline` с запасной строкой), `apple-mobile-web-app-capable: yes`, `apple-mobile-web-app-title: Школа Актива`;
  - `link rel=icon` `/favicon-32.png` 32x32, `apple-touch-icon` `/icons/apple-touch-icon.png` 180x180, `link rel=manifest href="/manifest.webmanifest"`;
  - для `/cabinet/**`, `/staff/**`, `/login`, `/invite/**`, `/tg` — HTTP-заголовок `X-Robots-Tag: noindex` (в Nuxt задан `routeRules`); для `/test` в исходнике noindex не задан — не добавлять без решения.
- Vite-конвейер: TypeScript strict, Tailwind 4 через `@tailwindcss/vite` (без `tailwind.config`), динамические импорты для Three.js/GSAP, чтобы они не попадали в общий бандл (и не прекешировались в SW), минификация, content-hash. Сборка не должна обращаться к внешним URL в рантайме; шрифты Cormorant/Inter либо скачиваются на этапе сборки и кладутся в `.frontend-dist`/`app/static/fonts` (как `@nuxt/fonts` в исходнике), либо (предпочтительно для офлайна/публичного репозитория) кладутся готовыми woff2 в репозиторий; локальные Konkovo/Retrogression/Bickham уже лежат в `public/fonts`.

#### Дизайн-токены и шрифты (`app/assets/css/main.css`)

- `@import "tailwindcss";`
- `@font-face` (все `font-display: swap`, `font-weight: 400`, `font-style: normal`):
  - `Konkovo` ← `/fonts/konkovo.woff2`;
  - `Retrogression` ← `/fonts/retrogression.woff2` (в шрифте нет цифр — числа им не набирать);
  - `Bickham Script One` ← `/fonts/bickham-script-one.woff2`.
- `@theme static` (обязательно `static`-режим, чтобы все CSS-переменные попадали в сборку для Three.js/инлайн-стилей):
  - `--font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", system-ui, sans-serif`;
  - `--font-display: "Konkovo", "Inter", system-ui, sans-serif`;
  - `--font-serif: "Cormorant", Georgia, serif`;
  - `--font-script: "Bickham Script One", "Cormorant", Georgia, serif`;
  - `--font-retro: "Retrogression", "Konkovo", system-ui, sans-serif`;
  - бренд-палитра: `green #2ce718`, `green-soft #c6ffa8`, `purple #be2aff`, `purple-soft #e9b6ff`, `orange #ff8511`, `orange-soft #ffdbac`, `blue #1c63ff`, `blue-soft #a7bfff`, `yellow #ffcc00`, `yellow-soft #fff2bb`, `black #252525`, `white #fdfdfb`, `red #f60301`, `red-soft #ffa9a8`;
  - смысловые: `ink #252525`, `ink-soft #5c5c5c`, `paper #fdfdfb`, `card #ffffff`, `line #e6e6e1`, `accent #1c63ff`, `accent-ink #ffffff`, `lime #c6ffa8`, `danger #d40000`, `ok #0f7a08`.
- Базовые стили: `html { -webkit-text-size-adjust: 100%; color-scheme: light; }`, `body` = `bg-paper font-sans text-ink antialiased`; тонкие брендовые скроллбары (Firefox `scrollbar-width/color`, WebKit `::-webkit-scrollbar` 10px/thumb 3px transparent border/radius 999px/opacity 0.25 и 0.45 на hover); `html.landing` скрывает системную полосу прокрутки (на главной своя `LandingScrollbar`); `.font-display, .font-script, .font-retro { font-synthesis: none; }`; скрытие нативного маркера `summary`; переходы `.staff-page-*` только при `prefers-reduced-motion: no-preference` (0.22s ease / cubic-bezier(0.2,0,0,1), сдвиг 8px/4px); компонентные классы `.landing-button`, `.landing-button--primary`, `.landing-button--ghost` (min-h 13, rounded-full, px-6, focus-visible outline accent, active translate/scale; primary `bg-ink text-paper hover:bg-[#3a3a3a]`; ghost `border-ink/15 bg-card/70`).
- Доступность/контраст: палитра подобрана с контрастом ≥4.5:1 для мелкого текста (`ink`, `ink-soft`, `accent`, `danger`, `ok`); не менять значения без сверки с `docs/brand.md`.

#### Публичный лендинг `/`

- Данные: `GET /api/site` → `{ season, content }`; `content` валидируется `siteContentSchema` (тикет 24), `year = season?.year ?? 2026`, этапы `season.stages`, `closesAt` — `closesAt` этапа `APPLICATION`.
- Главная кнопка/плашка (`landingCta(stages, user, format)`):
  - состояние этапа анкеты `open/upcoming/closed` (из `lib/stages.ts`): `open` + есть `closesAt` → `Анкета открыта до {d MMMM}` (формат `mskFormat`), `open` без даты → `Анкета открыта`; `upcoming` + `opensAt` → `Анкета откроется {d MMMM}`, без даты → `Анкета скоро откроется`; `closed` → `Приём анкет завершён`;
  - `user.needsProfile` → `{label:"Зарегистрироваться", to:"/cabinet/welcome", live:state==="open"}`;
  - вошедший: `isStaff` → `Кабинет организатора` `/staff`, иначе `Мой кабинет` `/cabinet`;
  - гость: `open` → `Подать заявку` `/login` live=true; `upcoming` → `Зарегистрироваться` `/login`; `closed` → `Войти в кабинет` `/login`;
  - без сезона — как `upcoming` (`Анкета скоро откроется`).
- Видимые разделы: `LandingHeader` (якоря `#o-shkole`, `#otbor`, `#programma`, `#lyudi`, `#mesto`, `#voprosy` только для непустых разделов; логотип `/brand/logo-sticker-short.webp`; кнопка CTA; при прокрутке фон `bg-paper/85 border-line backdrop-blur-md` через IntersectionObserver на sentinel, шапка fixed z-30, h-16);
  - `LandingHero`: полноэкранный (`min-h-[100svh]`) первый экран; заголовок «ШКОЛА» буквами Konkovo (анимация падения `drop` steps(5) с задержкой 80ms + 120ms), «актива» Bickham (анимация `write` clip-path 1.1s, задержка 0.6s), «2026» (fade 0.6s, задержка 1.4s), всё только при `prefers-reduced-motion: no-preference`; подзаголовок `tagline`, `LandingCtaPanel`, ссылка «Как проходит отбор» → `#otbor`; `aria-label` заголовка; выделение текста отключено в hero кроме подзаголовка/плашки; fallback-картинки объектов (`heart-pixel`, `asterisk-glass`, `moon-glass`, `lightning-glass`) при отсутствии WebGL2/ошибке;
  - `LandingMarquee`: лента `анкета/green`, `домашнее задание/orange`, `собеседование/purple`, `школа актива 2026/yellow-a`, `aria-hidden`, 2 копии, rotate -2°, анимация 32s linear при отсутствии reduced motion;
  - `LandingAbout` (если `hasContent(content, "about")`): текст по словам (GSAP opacity 0.16→1 stagger 0.05, scrollTrigger scrub, start top 78% end bottom 45%), тезисы-наклейки 4 цветов с маскотами (back.out 1.6, stagger 0.12);
  - `LandingSelection` (если есть этапы): этапы кроме `HOMEWORK` карточками sticky (top `5rem + index*1.25rem`), цвета/объекты по видам (`APPLICATION` green/cursor-pixel, `HOMEWORK` yellow/star-pixel, `ASSESSMENT` orange/flame-pixel, `INTERVIEW` purple/smile-pixel, `RESULTS` blue/heart-pixel), бейдж состояния (`Идёт сейчас`/`Скоро`/`Завершён`), даты `d MMMM` через `mskFormat` (`с … по …`, `с …`, `до …`, иначе `Даты объявим позже`), описание шага из `content.selection.steps[kind]`, кнопка CTA у `APPLICATION`, если этап не `closed`; GSAP scale 1→0.94/brightness 1→0.94 при наложении следующей карточки;
  - `LandingInterlude`: коллаж `STICKERS` из `app/landing/stickers.ts` (10 наклеек, включая `logo` последней по центру; раскладка `narrow`/`wide`, `FRAME.narrow=1`, `wide=10/16`, `h`, `rotate`; картинки `/brand/stickers/{name}.webp`; `max-sm:hidden` при `narrow=null`); GSAP-таймлайн «шлепков» 0.08s/шаг, логотип сверху, соседи вздрагивают, ScrollTrigger start `top 70%`, restart onEnter, pause onLeaveBack, при открытии ниже секции прогресс 1; hover подъём при fine pointer и без reduced motion;
  - `LandingProgram` (если `hasContent(...,"program")`): бенто-сетка 6 колонок (`ROWS [[4,2],[2,4],[3,3],[2,4]]`, одиночка `span 6`), 8 вариантов оформления (фактуры `paper`, `tiles`, `glitch`, `halftone`; объекты; тёмная карточка) по индексу; карточка с текстом — `button` с `aria-pressed`, переворот `rotateY(180deg)` 0.7s (только без reduced motion); без текста — `div`; парение (`float` css keyframes, свои duration/delay/tilt/dx), пауза на hover/focus/flipped; GSAP появление `.cell` и drift по `data-speed` на `min-width:768px`;
  - `LandingPeople` (если `hasContent(...,"people")`): тёмная секция с текстурой `tiles`; если людей ≥5 — бесконечная лента `createRibbon` (копии по `copiesNeeded(period, viewport)`, авто-ход 40 px/s, `RESUME_AFTER=4000`, плавный разгон 1000ms, перетаскивание с порогом 6px и инерцией затухания 4%/сек до <5px/s, колесо/тачпад горизонтально или Shift+wheel, пауза при hover/focus, `hold()` при листании фото, IntersectionObserver запускает кадры только видимой ленты, `touch-action: pan-y`, ссылки/кнопки работают при коротком тапе); <5 человек — статичный горизонтальный ряд со snap; карточки 240/288px, фото `PhotoSlider` или маскот-заглушка;
  - `LandingHistory` (если `hasContent(...,"history")`): вертикальный таймлайн, свежие сверху (`latestEvents`), на главной 6 событий + кнопка «Вся история · ещё N»/«Свернуть историю»; годы-кнопки для перехода `jump` (раскрывает историю при необходимости); линия заполняется по скроллу (GSAP scaleY, scrub 0.3), строки выезжают слева/справа (на мобильном справа), `is-lit` класс по ScrollTrigger start 60%; фото `/media/site/{id}/480.webp` / `960.webp` с srcset и alt; без JS/анимации всё видно (линия залита, точки горят);
  - `LandingVenue` (если `hasContent(...,"venue")`): тёмная карточка, поля `place`, `dates`, `text`, фото слайдером или стеклянная плитка с объектами;
  - `LandingFaq` (если `hasContent(...,"faq")`): нативные `<details>` (первый открыт), одновременно открыт один; анимация высоты/прозрачности Web Animations 300/220ms (при reduced motion длительность 0); плюс/крестик поворачивается; GSAP появление `.faq-item` stagger 0.07; слева заголовок и маскот;
  - `LandingFinale`: копия зависит от состояния этапа (`open`: «Ждём твою анкету»/«Заполнить можно в несколько заходов: черновик сохраняется сам.»; `upcoming`: «Зарегистрируйся заранее»/«Пришлём уведомление, как только анкета откроется.»; `closed`: «Приём анкет завершён» + текст про Telegram-канал или «Новости о Школе появятся в кабинете.»); логотип-стикер вращается -30°→30° по скроллу; 4 маскота следят глазами за указателем/последним касанием (свежесть 4000ms), иначе смотрят на кнопку CTA; наведение/фокус на кнопку (`aim`) заставляет маскотов прыгать; при reduced motion слушателей/цикла нет; при `closed` и наличии telegram — кнопка Telegram-канала; `LandingCtaPanel` показывает `daysLeft(closesAt)` (из `lib/site/landing.ts`) и пульсирующую точку при `live`;
  - `LandingFooter`: контакты из `content.contacts` (Telegram, VK через `simple-icons`, email), ссылка «Войти в кабинет» `/login`, логотип, год;
  - `LandingScrollbar`: своя полоса прокрутки, видна при скролле/мыши у правого края (28px), скрывается через 1200ms; маскот `blue-a` едет по линии и смотрит в сторону прокрутки (порог 1248px), уже — тонкая полоска; перетаскивание мышью/нажатие на линию прокручивает; сенсорные касания проходят насквозь; `aria-hidden`, для скринридера не нужна.
- SEO на `/`: `title = "Школа Актива {year}"` без суффикса; `description = content.hero.tagline || "Отбор в Школу Актива: анкета, задание и собеседование."`; OG-теги `og:title`, `og:description`, `og:type=website`, `og:url={appUrl}/`, `og:image={appUrl}/brand/og.jpg` 1200×630, `og:locale=ru_RU`, `twitter:card=summary_large_image`; canonical `{appUrl}/`; JSON-LD `Organization` (name, url, logo `/brand/logo-sticker.webp`, `sameAs` из telegram/vk) и `FAQPage` (только если `hasContent(...,"faq")`) в `<script type="application/ld+json">`; `html class="landing"`.
- Three.js-сцена (`app/landing/voxel-scene.ts`, `glass-objects.ts`, `pixel-maps.ts`):
  - `WebGLRenderer({antialias:true, powerPreference:"high-performance"})`, `NeutralToneMapping`, `SRGBColorSpace`, фон `#fdfdfb`, `PMREMGenerator` + `RoomEnvironment` (0.04), DirectionalLight 1.4, PerspectiveCamera fov 32, z=34, RoundedBoxGeometry(1,1,1,2,0.09);
  - объекты — пиксельные карты (HEART, STAR, ASTERISK, SMILE, FLAME, BOLT, CURSOR, `crescent(12)`) из стеклянных материалов `MeshPhysicalMaterial` (`transmission:1`, `thickness` 1.4 rim/0.5 face, `ior:1.5`, `clearcoat:1`, `attenuationColor`, `attenuationDistance` 0.45/2.2, `envMapIntensity:1.6`), rim/face — два `InstancedMesh`;
  - набор объектов `WIDE` (8) / `NARROW` (6) при соотношении <0.9; масштаб 0.2/0.15 от min(view), `setPixelRatio(min(dpr, 1.5 mobile / 1.75 desktop))`, `resize()` пересобирает при смене раскладки;
  - движение: указатель только `pointerType==="mouse"`: `pointer(x,y)` в -1..1; `lerp` 0.06 (или 1 при reduced motion); корневой наклон `rotation.y = x*0.22`, `rotation.x = -y*0.12`; позиции с parallax по `z`; покачивание sin/cos по времени; `scroll(progress)` раздвигает (spread 1+progress*0.7), поднимает и поворачивает; `poke(clientX,clientY)` raycast, при попадании `spin += 9 * sign`, `squash=1`, возвращает bool; кадры только когда герой пересекается с экраном и `!document.hidden`; при reduced motion — один неподвижный кадр, без rAF; `dispose()` освобождает geometry/materials/environment/renderer; клик по ссылкам/кнопкам не вызывает `poke`.
- GSAP (`app/landing/motion.ts`): динамический `import("gsap")` + `import("gsap/ScrollTrigger")`, регистрация ScrollTrigger, singleton-загрузка; `motion(scope, setup)` не делает ничего и возвращает пустую уборку при `prefers-reduced-motion: reduce`; `gsap.context(setup, scope)` + `context.revert()` при уходе.
- Маскоты (`mascot-eyes.ts` + `Mascot.vue`): координаты белков/зрачков для `green`, `purple`, `blue-a`, `yellow-b` в пикселях картинок; зрачок 62% меньшего радиуса; ограничение хода до края белка, `reach=min(1, distance/120)`; моргание раз в 2500–6500ms (140ms), только без reduced motion; прыжок `.jump`.
- `PhotoSlider`: свайп горизонтально (>40px и больше |dx|, чем |dy|), стрелки, клавиатура ←/→, счётчик для скринридера, `role=region aria-roledescription=слайдер aria-label`, `sizes`, `srcset` 480/960/1600 `/media/site/{id}/{w}.webp`, lazy, `interact` событие; одно фото — без управления.
- При отсутствии JS или ошибке загрузки динамических чанков разделы остаются читаемыми: контент рендерится в HTML, CSS-анимации имеют fallback (статика/видимые элементы).

#### Публичная страница `/test`

- Шаблон `pages/test.html.j2`: заголовок «Тест про ША», ссылка «← К выбору» на `/tg`, `<ClientOnly>`-аналог (остров монтируется только в браузере; SSR-заглушка «Загружаем тест…» с `aria-live="polite"`).
- Доступ: `/test` требует сессии (как в `auth.global.ts`: `needsUser` включает `/test`); без сессии серверный обработчик страницы отдаёт редирект на `/login?from=/test`; при `mustChangePassword` — на `/password`. Гость без Telegram может открыть `/test` только после входа; бот ведёт на `/test` из Mini App (`/tg?screen=test`).
- Компонент `GameShaTest.vue` (зона 27):
  - `GET /api/cabinet/test` → `{ done: {score,total,completedAt,fromBot} | null, questions: [{id,text,options}] }` (без правильных ответов; если попытка есть — вопросы пустые);
  - фазы `intro` → `question` → `result`; порядок вариантов каждого вопроса перемешивается один раз в браузере случайным `shuffle` (при «Назад» порядок сохраняется); выбранный вариант — индекс исходного порядка сервера; время на вопрос копится по `performance.now()` при переходах «Назад/Дальше» и отправляется `ms` (целое, `Math.round`);
  - прогресс-бар и текст «Вопрос N из M», `role=radiogroup`, `aria-checked`, кнопки «Назад», «Дальше» (неактивна без выбора), на последнем — «Узнать результат» (`pending`, блокировка повторного нажатия);
  - `POST /api/cabinet/test/submit` с `{ answers: [{questionId, chosen, ms}] }`; при успехе `{ok:true, score, total}` → фаза `result`; при отказе показывается `message` и делается `refresh()` (если попытка уже была в другой вкладке — покажет `done`);
  - результат: «{score} из {total}», склонение «балл/балла/баллов», пояснение «Правильные ответы не показываем. Попытка одна…», пометка «Тест вы проходили в Telegram-боте» при `fromBot`; блок «А что дальше?» с кнопками Telegram `https://t.me/schoolofactivity` и VK `https://vk.ru/schoolofactivity`; кнопка следующего действия `testNextAction(user)` (`/staff` для staff, `/cabinet/welcome` при `needsProfile`, `/cabinet` для кандидата, `/` для гостя) и ссылка «Перейти на сайт ША» (если href ≠ `/`);
  - состояния: загрузка (skeleton), ошибка загрузки (сообщение + кнопка «Попробовать ещё раз»), нет вопросов (`Вопросов пока нет — организаторы их скоро добавят.`, кнопка disabled), уже пройден (`done`), `pending`.

#### Общие UI-компоненты (Vue 3-острова без Nuxt)

Портировать как Vue 3 SFC с явными импортами (без Nuxt auto-import); классы и поведение сохранить:

- `UiButton`: `variant` `primary` (accent) / `ghost` (border-line, card) / `telegram` (`#229ED9`), `type` button/submit, `pending` (спиннер, `aria-busy`, disabled), `disabled`, `href`+`target` → `<a rel="noopener">`; min-h-12, rounded-2xl, w-full, focus-visible outline accent.
- `UiCheckbox`: скрытый нативный `<input type=checkbox class=sr-only>` + брендовый квадрат 5×5, `v-model` boolean или массив (`value`), `disabled`, focus-visible ring accent.
- `UiSelect`: два режима — нативный `<select>` со слотами `<option>` либо кастомный `listbox` при `options: {value,label}[]`; размеры lg/md/sm/xs; клавиатура Enter/Space/ArrowDown/ArrowUp/Escape, скрытие по клику вне, `role=listbox/option`, `aria-selected`, `aria-expanded`, анимация pop 0.14s (без reduced motion); label/disabled/ariaLabel.
- `UiInput`: label, `type`, `autocomplete`, `inputmode` (`text|email|numeric`), placeholder, hint (ошибка красным), `invalid` → `aria-invalid`, `aria-describedby`, autofocus, min-h-12 rounded-2xl.
- `UiTextarea`: label, rows, max — счётчик `length/max`, красный при превышении, `aria-invalid`, hint.
- `UiNotice`: сообщение с `role=status aria-live=polite`, зелёный фон при `ok`, красный иначе.
- `UiDatePicker`: своя сетка месяца (6×7, недели с понедельника), `v-model` `YYYY-MM-DD`/`""`, placeholder, размеры md/sm, кнопки месяц назад/вперед, «Очистить», «Готово», клик вне, Escape, `aria-expanded`, `aria-pressed`, подпись `дд.мм.гггг`.
- `UiDateTime`: `mode`: `datetime`/`date`, `size`: `lg`/`md`, `maxDate`, `numericDate`, `disabled`, label; значение — `YYYY-MM-DDTHH:mm` (московское стенное) или `YYYY-MM-DD`; календарь + списки часов 00–23/минут 00–59 (`role=listbox/option`), выбор дня/времени, очистка, закрытие по Escape/клику вне, ограничение `maxDate`, прокрутка активного часа/минуты.
- `UiTime`: `HH:mm`, списки часов/минут, очистка, закрытие, `disabled`.
- `UiCalendar`-математика (`app/utils/calendar.ts`): `WEEKDAYS`, `monthGrid` (42 клетки, leading/trailing), `monthName`, `shiftMonth`, `parseDateTime/formatDateTime`, `parseDate/formatDate`, `parseTime/formatTime`, валидация реальных дат.
- `AppMark`: лаймовый квадрат с «ША» Konkovo, надпись сдвинута вниз на `0.2em`.
- `AppHeader`: тёмная шапка `bg-ink text-paper`, логотип/знак, ссылка на `/`, имя пользователя (`user.name`), подпись «Организатор · мой кабинет»/«Кандидат · профиль», ссылка на `/staff/me` или `/cabinet/profile`, аватар `user.avatar`, `AppNotificationBell`, кнопка выхода (`aria-label="Выйти из аккаунта"`, `signOut`: POST `/api/auth/logout`, `refreshSession`, `/`), слот для вкладок staff-макета.
- `AppNotificationBell`: `GET /api/notifications` (`{items, unread}`, `INBOX_LIMIT=20`), опрос каждые 30с + при `visibilitychange` visible; кнопка `aria-label` «Уведомления: N новых»/«Уведомления», `aria-expanded`; диалог `role=dialog aria-label=Уведомления`; список с точками непрочитанных, `formatDistanceToNowStrict` на русском; «Прочитать все» → POST `/api/notifications/read` `{}`; клик по элементу отмечает `ids:[id]` и переходит по `item.url`; закрытие по клику вне/Escape; ссылка «Настроить уведомления» `/cabinet/settings`; пусто — «Пока ничего нового.»; бейдж `9+`.
- `AppStageTimeline`: этапы кроме `HOMEWORK`; состояния `upcoming` («Скоро»), `open` («Идёт сейчас»), `closed` («Завершён»); `personal` переопределяет подпись/tone (`done/now/wait`) и ссылку; иконки Check/Clock/Lock/номер; даты `d MMMM` через `mskFormat` (`с … по …`, `с …`, иначе «Даты объявим»).
- `AppUpdateBar`: см. PWA ниже.
- `AppDemoBar`: показывается только при `DEMO_MODE`/`demo=true`; жёлтая полоса «Демо-версия: люди и данные выдуманы, уведомления никуда не уходят.», ссылка «Войти как…» `/login`, кнопка «Сбросить демо» (confirm, POST `/api/demo/reset`, POST `/api/auth/logout`, переход `/login`); `AppDemoLogin` относится к 28.
- `345`/адаптивность: все компоненты рассчитаны на 375px (кнопки min-h 44–48px, поля 40–48px, таблицы/селекты скроллятся, фокус-visible, уважение `prefers-reduced-motion`).

#### Клиентские хуки и утилиты (зона 27)

- `useAction(url)`: POST JSON, `pending`, `result`; сетевые ошибки превращаются в `{ok:false, message:"Нет связи с сайтом. Проверьте интернет."}`; `ignoreResponseError: true` (403/500 читаются как JSON); используется всеми формами.
- `useSession()`/`refreshSession()`/`homeFor(user)`/`signOut()`: кэш сессии в общем состоянии страницы; `GET /api/session`; `homeFor`: staff → `/staff`, иначе `/cabinet`; `signOut` чистит сервер/Cookie и ведёт на `/`.
- `useAutosave(delay=700)`: состояние `idle|saving|saved|error`, `savedAt`, `error`; очередь запросов по ключу поля строго последовательная (старый запрос не перезатирает новый), `schedule(key, fn)`, `flush()` (дождаться всех), предупреждение `beforeunload` пока есть несохранённое, при unmount — `flush`; общий для 28/29.
- `useFacultyFilter()`: фильтр факультета в query `?faculty=`, значения `""|none|ФАКУЛЬТЕТ` через `parseFacultyFilter` (тикет 28/29 используют).
- `useStopwatch()`: старт с первого действия, обновление 250ms, `stop()` возвращает точные `Math.round(performance.now()-started)`; очистка при unmount (игры 28).
- `usePush()`: см. PWA.
- `useTelegramLogin(onSignedIn)`: см. вход 28 (код готовится заранее, ссылка `https://t.me/{bot}?start=login_{code}`, `expiresIn` в секундах, обновление кода за 15с до истечения, опрос статуса каждые 2с, `started()`, очистка таймеров).
- `utils/moscow.ts`: все функции работы с Москвой (`mskTime`, `mskDay`, `mskDate`, `mskDayKey` через `Intl en-CA`/`Europe/Moscow`, `mskFormat` через `date-fns` + `@date-fns/tz` или эквивалент без внешних запросов, `mskIsToday`, `mskInputValue`, `mskFromInput` — `datetime-local` трактуется как московское время и возвращает ISO UTC).
- `utils/avatar.ts`: `avatarTone(seed)` — 6 светлых тонов по детерминированному хешу, `initialsOf(name)` — до двух букв (без `@`, по словам/точкам).
- `utils/rich-help.ts`: `parseHelp(raw)` — текст абзацами, `# Заголовок`, блоки `[чат]…[/чат]` с сообщениями «Имя: текст», продолжение строк; автор — до 3 слов без запятых; `linkParts(text)` — отделяет ссылки `http(s)`, не захватывая конечную пунктуацию.
- `utils/telegram.ts`: `inTelegram()` — есть `Telegram.WebApp.initData`, или `location.hash` содержит `tgWebAppData`, или `sessionStorage["sha:tg-init-data"]`; `telegramInitData()` — из SDK, из hash (`URLSearchParams`), из sessionStorage; `stashInitData` пишет в sessionStorage (ошибки приватного режима игнорируются); `loadTelegramSdk()` — вставляет `https://telegram.org/js/telegram-web-app.js` один раз, при ошибке возвращает `null`; `haptic(kind: tap|success|error)` — только если есть `HapticFeedback`.
- `plugins/telegram.client.ts` → `frontend/src/entries/telegram.ts` (подключается на всех страницах, кроме не-Telegram окружений ничего не делает): если `!inTelegram()` — выйти; сразу забрать `initData` из адреса и сохранить в sessionStorage; загрузить SDK; вызвать `webApp.ready()` и `webApp.expand()`; если в адресе не было, а SDK отдал `initData` — сохранить.
- Общие чистые TS-модули (`frontend/src/shared/`): перенести из `lib` с сохранением экспортов и поведения (см. раздел 2), покрыть тестами, синхронизировать с Python-реализациями серверных тикетов. Для `apps/landing/cta.ts` и `siteContent`/`hasContent` — перенести без изменений.

### 3.2 Выход и ошибки

- Все страницы рендерятся сервером с HTTP 200; ошибки сессии/доступа:
  - `/test` без сессии → 302/303 на `/login?from=%2Ftest` (в Nuxt — клиентский middleware; в новом стеке — серверный редирект, форма `from` сохраняется); при `mustChangePassword` → `/password`; `needsProfile` не блокирует `/test` (тест доступен до знакомства, как в исходнике);
  - `/cabinet/**` без сессии → `/login?from=...`; `mustChangePassword` → `/password`; `needsProfile` и путь не `/cabinet/welcome` → `/cabinet/welcome?next=...`; staff-путь без `isStaff` → `/cabinet`;
  - `/staff/**` без сессии → `/login?from=...`; без `isStaff` → `/cabinet`; (права конкретных API проверяет сервер, 403).
- Для `/` при ошибке `GET /api/site`: показать страницу с корректным HTTP 500/503 и общим русским сообщением (без трассировок); кнопки/ссылки не должны вести на битые маршруты. Ошибки `GET /api/session` на публичной главной не ломают рендер: считаем пользователя гостем.
- `/test`: ответы API 200/4xx/5xx обрабатываются как в `ShaTest.vue` (`ActionResult`); `defineAction` возвращает HTTP 200 с `{ok:false,message}` при ошибке валидации и логики, 403 при отказе/временном пароле, 500 с общим сообщением; сетевые ошибки — «Нет связи с сайтом. Проверьте интернет.».
- HTML-заголовки: `Content-Type: text/html; charset=utf-8`; для статики — корректные MIME (`image/webp`, `font/woff2`, `text/css`, `application/javascript`), `Cache-Control` для hashed-ассетов `public, max-age=31536000, immutable`, для `manifest.webmanifest` и `sw.js` — без агрессивного кеша (`no-cache`/`max-age=0, must-revalidate`, чтобы браузер видел обновление SW и манифеста); `offline.html` доступен по `/offline.html`.
- Ошибки сборки Vite/отсутствие manifest — падение сборки/старта, а не тихая отдача страниц без стилей; проверка в CI.

### 3.3 Права и условия доступа

- `/` — публичная, доступна всем; контент зависит от текущего сезона; пустые разделы скрываются (`hasContent`), `faq` по умолчанию содержит 5 вопросов из `DEFAULT_CONTENT`, если в БД нет контента.
- `/test` — требует входа (`requireUser` для API `GET /api/cabinet/test` и `requireSignedIn` для `POST /api/cabinet/test/submit`), но не требует знакомства; при `mustChangePassword` API `submit` возвращает отказ (тикет 25), страница показывает сообщение; правильные ответы не отдаются в HTML/JSON клиенту (только серверный `grade`).
- Админ/организатор не получает особых прав на лендинге; `landingCta` учитывает `isStaff`/`needsProfile`.
- `X-Robots-Tag: noindex` — для приватных разделов (см. 3.1), не для `/` и `/test`.
- Service worker и push: подписка привязана к браузеру/пользователю (тикет 22); SW не кеширует приватные ответы и HTML, поэтому права/выход/блокировка действуют немедленно в сети; офлайн доступна только статическая оболочка/страница «Нет связи».
- Файлы `public/brand`, `public/fonts`, `public/icons`, `offline.html` — публичные; `uploads/` (аватары, фото сайта, PDF) в статику сборки не попадают и раздаются только серверными маршрутами с проверкой прав/валидной ссылкой.

### 3.4 Побочные эффекты и аудит

- `/` и `/test` не пишут бизнес-данные. `/test` читает `/api/cabinet/test`; `GET /api/cabinet/daily` (не на этой странице) может создать уведомление, но это тикет 25; `/test` отправляет попытку через тикет 25 (запись `quiz_attempts`, аудит не пишется — действие кандидата).
- `NotificationBell` вызывает `POST /api/notifications/read` при клике/«Прочитать все» (отметка `readAt` — тикет 21/22); `AppHeader` выход — `POST /api/auth/logout` удаляет сессию и куки (тикет 06).
- `AppDemoBar` при сбросе вызывает `POST /api/demo/reset` (только демо-режим, тикет 03/04) и `logout`.
- Регистрация service worker не пишет в БД; `usePush.enable/disable` вызывает `/api/push/subscribe`/`unsubscribe` (upsert/delete `push_subscriptions`, тикет 22), при отказе браузера ничего не сохраняется; подписка не пересоздаётся у существующих пользователей при обновлении SW.
- Аудит действий организаторов в тикете 27 не создаётся.

## 4. Входит в объём

1. Каркас Jinja2-шаблонов и Vite-сборки: базовый шаблон, partials, manifest-хелпер, раздача статики и hashed-ассетов, подключение шрифтов и CSS, маршруты страниц `/` и `/test` (серверные обработчики страниц с редиректами/заголовками).
2. Перенос дизайн-системы: `main.css` с `@theme static`, шрифты (локальные + self-hosted Cormorant/Inter), токены, утилитарные классы, скроллбары, reduced-motion, компонентные классы лендинга; 9 `Ui*`-компонентов как Vue 3-острова/переиспользуемые компоненты.
3. Общие макеты и chrome: `base.html.j2`, `layouts/default`, `layouts/staff` (шапка + вкладки по `/api/staff/nav`, блокировки, бейджи, горизонтальная прокрутка активной вкладки), `AppHeader`, `AppMark`, `AppNotificationBell`, `AppStageTimeline`, `AppUpdateBar`, `AppDemoBar`, `AppDemoLogin` не входит (28), `InviteForm` не входит (29).
4. Публичный лендинг `/`: все 17 компонентов `landing/*`, модули `app/landing/*` (CTA, пиксельные карты, стеклянные объекты, 3D-сцена, GSAP-обёртка, лента, стикеры, глаза маскотов, поддержка WebGL), SEO/OG/JSON-LD, fallback без WebGL/JS, стикеры и ассеты `public/brand`.
5. Публичная страница `/test` и компонент `GameShaTest.vue` с островом; доступ по сессии и редиректы.
6. Перенос чистых игровых модулей `app/games/*` и их тестов (логика игр используется страницами 28).
7. Перенос общих хуков/утилит (`useAction`, `useAutosave`, `useFacultyFilter`, `usePush`, `useSession`, `useStopwatch`, `useTelegramLogin`, `moscow`, `calendar`, `avatar`, `rich-help`, `telegram`) и общих чистых TS-модулей из `lib` для клиента.
8. PWA: `manifest.webmanifest` (точные поля), иконки, `sw.js` (injectManifest Workbox, precache, network-only навигация с `/offline.html`, очистка старых кешей, `SKIP_WAITING`, `clientsClaim`, push/notificationclick), регистрация с `registerType: prompt`, проверка обновлений раз в час, `AppUpdateBar`, `usePush` (включая iOS `needs-install` и состояния), `offline.html`, сохранить старую установку/подписки/ассеты переходного периода.
9. Telegram-инициализация клиента (`plugins/telegram.client.ts` → `entries/telegram.ts`): `inTelegram`, `initData`, `ready()`, `expand()`, haptic; без загрузки чужого скрипта вне Telegram; ссылки `?screen=test|site` учитываются шаблонами/28.
10. Тесты и проверки раздела 11; документация и инструкция по PWA/обновлению/переходному периоду.

## 5. Не входит в объём

- Все 19 страниц входа/пароля/приглашения/`/tg` и кабинета кандидата (знакомство, анкета, ДЗ, ЦО, собеседование, итоги, сообщения, участие, игры, рейтинг, настройки) — тикет 28; 27 даёт им шаблоны, компоненты и хуки.
- Все 25 страниц кабинета организатора и админки, включая `/staff/dashboards`, `/staff/decisions`, `/staff/admin/*`, `FormWizard` (28), `Staff*`/`Admin*`/`Dash*` компоненты, графики `app/utils/chart.ts` — тикет 29 (и 26 для данных).
- 6 остальных `app/*`-компонентов и 11 оставшихся игровых компонентов — тикеты 28/29.
- Серверные API `/api/site`, `/api/season`, `/api/session`, `/api/auth/*`, `/api/cabinet/test*`, `/api/notifications*`, `/api/push/*`, файлы/аватары/медиа, `robots.txt`, `sitemap.xml`, `llms.txt` — тикеты 04/05/06/07/09/21/22/24/25.
- Бот и его меню/deep links — тикеты 19/20; 27 только переносит клиентскую обработку `/tg`-параметров и SDK.
- Бизнес-логика теста/игр на сервере и рейтинги — тикет 25.
- Изменения схемы БД/Alembic — не требуются (раздел 8).
- Публикация репозитория/деплой/проверка старых данных — тикет 30.
- Изменение брендбука, палитры, текстов лендинга по умолчанию (кроме переноса) — не входит; тексты приходят из `/api/site` (`DEFAULT_CONTENT` — тикет 24).

## 6. Зависимости

- Требует:
  - 01 (структура нового репозитория, Python/Vite/CI-каркас, `uv`, тесты, `.gitignore`, `.frontend-dist` — 27 встраивается в выбранные пути каркаса);
  - 04/05 (конфиг `APP_URL`, сессии/cookie, общий JSON-контракт ошибок, `requireUser` для `/test`; сериализация дат/JSON);
  - 06 (контракт cookie/`/api/session`/`logout`; редиректы `/login?from=` — целевая страница в 28);
  - 07 (проверка `initData` на сервере `/api/auth/telegram-miniapp`, контракт `/tg`; клиентские `utils/telegram` и `miniapp-entry` синхронизируются с ним);
  - 09/24 (`GET /api/site` и `/api/season`, `DEFAULT_CONTENT`/`siteContentSchema`, `public` asset-ы, `/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/media/site`; фото/контент для лендинга);
  - 22 (`/api/push/subscribe`/`unsubscribe`, `push_subscriptions`, VAPID-отправка, payload `{title,body,url}`, TTL 24ч; без 22 нельзя проверить пуш на старой подписке);
  - 25 (`/api/cabinet/test`, `/submit`, правила `grade`/`testNextAction`; ответы без правильных вариантов);
- Совместно проверяется с 28–30 (сквозные страницы `/login`, `/password`, `/cabinet/*`; перенос старых VAPID-ключей и подписок; репетиция переключения), но 27 собирается и тестируется без них.
- Даёт другим тикетам:
  - 28/29: базовые шаблоны Jinja, `base.html.j2`, layouts, `Ui*` (9), общие `App*` (6), `useAction`, `useAutosave`, `useSession`, `useFacultyFilter`, `useStopwatch`, `usePush`, `useTelegramLogin`, `moscow.ts`, `calendar.ts`, `avatar.ts`, `rich-help.ts`, `telegram.ts`, общие чистые TS-модули, игры-логика (`app/games/*`), `GameShaTest`, `AppUpdateBar`, `AppHeader`/`AppNotificationBell`;
  - 24: шаблон/точка монтирования публичных страниц и статики;
  - 29: `app/utils/chart.ts` не входит, но `Ui*` и общие компоненты используются; `Dash*` подключает 29;
  - 30: артефакты сборки (`.frontend-dist`, `sw.js`, `manifest.webmanifest`), требования к старым ассетам и VAPID/подпискам для чек-листа приёмки.
- Циклов нет: 28/29 зависят от 27; 27 не зависит от их кода. Зависимость 27 от серверных контрактов 06/07/09/22/24/25 не создаёт цикла, так как эти тикеты не зависят от клиентской части 27.

## 7. Пошаговый план реализации

1. **Каркас Vite/Jinja** — `frontend/package.json` (или общий Node-пакет по решению 01), `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/src/styles/main.css`, `frontend/src/entries/*`, `app/templates/base.html.j2`, `app/templates/partials/head.html.j2`, `asset_url`-хелпер в `app/web/templating.py` (читает `.frontend-dist/.vite/manifest.json`), маршрут раздачи hashed-статики/публичных файлов (или через ASGI StaticFiles + явные cache-заголовки), маршруты страниц `/` и `/test` в `app/web/pages.py` (Jinja-обработчики страниц, не API).
2. **Дизайн-система** — перенести `main.css` 1:1 с `@theme static`; вынести `public/fonts/*`, `public/brand/*`, `public/icons/*`, `public/favicon-32.png`, `public/offline.html`, `public/participation/parent-consent.docx`; настроить шрифты: локальные через `@font-face`, Cormorant/Inter — self-host (build-копирование или заранее скачанные woff2 с нужными весами/cyrillic+latin); проверить отсутствие запросов к Google Fonts в рантайме; проверить, что `font-synthesis: none`, скроллбары, `.landing-button*`, `.staff-page-*`.
3. **UI-примитивы и общие Vue-острова** — `frontend/src/components/ui/*` (9), `frontend/src/components/app/Mark.vue`, `Header.vue`, `UpdateBar.vue`, `DemoBar.vue`, `NotificationBell.vue`, `StageTimeline.vue`; общая обёртка монтирования Vue-острова (`frontend/src/islands/mount.ts`) с props из `application/json`, без Nuxt-зависимостей; заменить `NuxtLink` на `<a>`, `useFetch` — на загрузчик/начальные props, `$fetch` — на обёртку `apiFetch` с `ignoreResponseError` и русскими сетевыми ошибками.
4. **Хуки/утилиты/чистые модули** — перенести `app/utils/moscow.ts`, `calendar.ts`, `avatar.ts`, `rich-help.ts`, `telegram.ts`, `composables/useAction.ts`, `useAutosave.ts`, `useFacultyFilter.ts`, `usePush.ts`, `useSession.ts`, `useStopwatch.ts`, `useTelegramLogin.ts`; перенести общие чистые модули из `lib` в `frontend/src/shared/` (список в разделе 2), сохранить имена экспортов и типы; добавить unit-тесты (включая портированные из `app/utils/*.test.ts` и релевантных `lib`-тестов).
5. **Лендинг** — перенести `app/landing/*` (cta, stickers, pixel-maps, glass-objects, support, mascot-eyes, motion, ribbon, voxel-scene) в `frontend/src/landing/`; перенести 17 компонентов в `frontend/src/components/landing/`; собрать `pages/index.html.j2` с серверным рендером текстов/разделов/JSON-LD/OG и точками монтирования; обеспечить динамический импорт `three` и `gsap` только в `entries/landing.ts`, `aria`/alt/fallback/`prefers-reduced-motion`; проверить на 375px и desktop.
6. **Страница `/test`** — `pages/test.html.j2`, `frontend/src/entries/test.ts`, порт `ShaTest.vue` в `frontend/src/components/game/ShaTest.vue` (с `miniAppTarget/testNextAction` из shared), серверный редирект по сессии/паролю; `GameShaTest` вызывает `GET /api/cabinet/test`, `POST /api/cabinet/test/submit`.
7. **Игровые модули** — перенести `app/games/*` (rng, memory, slide, catch, merge, pixel, quiz, sha-test-questions, snake, tetris) и их тесты в `frontend/src/games/`; убедиться, что `lib/games/rules.ts` (shared TS) совпадает по константам `CATCH_SECONDS=45`, `TETRIS_SECONDS=120`, `SNAKE_SECONDS=90`, `MERGE_SECONDS=300`, правилам `implausible`, `isBetter`, `describeResult`.
8. **PWA/манифест** — `frontend/pwa/manifest.webmanifest` (или генерация из шаблона) с полями из `.output/public/manifest.webmanifest`; `frontend/src/sw/sw.ts` на Workbox (`precacheAndRoute`, `cleanupOutdatedCaches`, `registerRoute` navigate→NetworkOnly/fallback `createHandlerBoundToURL("/offline.html")`, message `SKIP_WAITING`, push/notificationclick, `clientsClaim`); сборка через `workbox-build`/`vite-plugin-pwa` в режиме `injectManifest` с `globPatterns: ["**/*.{js,css,svg,png,ico,woff2}", "offline.html"]` и `maximumFileSizeToCacheInBytes: 300*1024`; проверить, что Three.js-чанк >300KB не прекешируется и сборка не падает; регистрация SW в `entries/pwa.ts` с prompt-режимом, периодической проверкой раз в час (`periodicSyncForUpdates: 3600`) и сообщением `SKIP_WAITING` из `AppUpdateBar`; скрыть `AppUpdateBar` внутри Telegram; `usePush` — те же состояния/запросы.
9. **Сохранение старой PWA и push-подписок** — зафиксировать в `docs/reference/pwa.md`: неизменные URL `/sw.js`, `/manifest.webmanifest`, `/offline.html`, `/icons/*`, scope `/`, `start_url=/cabinet`; запрет менять поля манифеста (не добавлять `id`, не менять `start_url/scope/orientation/colors/icons/shortcuts` без отдельного решения, чтобы не создать вторую установку); сервер отдаёт `sw.js`/`manifest` с `Cache-Control: no-cache`; старые hashed-ассеты Nuxt (`/_nuxt/*`, `/_fonts/*` и т.д.) из релиза `654630f` сохраняются на сервере и раздаются по тем же путям на переходный период (монтирование read-only каталога старого релиза/`legacy-public`, см. 30); новые VAPID-ключи не генерировать — использовать значения `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT` из старого `.env.production` (см. 30); payload пуша `{title, body, url}` и `safeUrl` не менять; `push_subscriptions` не мигрировать в новый формат.
10. **Telegram-клиент** — `frontend/src/entries/telegram.ts` + `frontend/src/shared/telegram.ts`, подключается в `base.html.j2` на всех страницах; проверить, что вне Telegram скрипт `telegram-web-app.js` не загружается; `ready()/expand()` вызываются после загрузки SDK.
11. **Маршруты/редиректы и noindex** — серверные page-обработчики проверяют сессию для `/test` и приватных страниц (28/29 подключат свои), ставят `X-Robots-Tag: noindex` на приватные пути; для `/` и `/test` собирают SEO-данные из сервисов тикетов 24/25/09; ошибки сервисов обрабатываются как в разделе 3.2.
12. **Проверки и документация** — unit-тесты (vitest) для TS-модулей, `ruff`/`pytest` для Python-хелперов, smoke-тесты страниц, Playwright-проверки манифеста/SW/офлайна/обновления, ручная проверка PWA на iOS/Android/desktop и старой подписки на стенде; `docs/reference/frontend.md`, `docs/reference/pwa.md`, `docs/reference/design-tokens.md`.

## 8. Схема данных и Alembic

Изменения схемы не требуются: тикет 27 не создаёт таблиц и не меняет миграции. Данные читаются через API тикетов 06/09/22/24/25 (лендинг, сессия, уведомления, push-подписки, тест). Таблица `push_subscriptions` (endpoint уникальный, userId, p256dh, auth, userAgent, createdAt) сохраняется физически без изменений; Alembic-ревизии в 27 не добавляются. Старые статические ассеты и шрифты — файлы, не БД.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- В тикете 27 нет серверных транзакций, изменяющих БД (кроме вызовов API, принадлежащих другим тикетам). Страницы `/` и `/test` только читают данные; `/test/submit` — транзакция тикета 25 (уникальность `(seasonId,userId)`/`(seasonId,telegramId)`, первая попытка).
- Клиентская идемпотентность:
  - повторный рендер/гидратация острова не должен повторно отправлять `POST /submit` (кнопка блокируется `pending`, после успеха фаза `result`; повторное открытие страницы показывает `done`);
  - `usePush.enable` не создаёт дублирующую подписку: браузер возвращает существующую `PushSubscription`, сервер делает upsert по `endpoint` (тикет 22); `disable` идемпотентно удаляет по `endpoint` и `userId`;
  - `NotificationBell` опросы раз в 30с и при возврате вкладки; повторный клик «Прочитать все» идемпотентен (`readAt` уже установлен);
  - `useAutosave` сериализует запросы одного поля (важно для 28/29) и делает `flush` перед уходом.
- Service worker lifecycle: обновление не активируется само — ждёт `SKIP_WAITING` от пользователя (`AppUpdateBar`), поэтому открытая анкета/форма не перезагружается посреди заполнения; `cleanupOutdatedCaches` очищает старые precache после активации; `clientsClaim` берёт клиентов под контроль без перезагрузки; повторная регистрация `register('/sw.js')` идемпотентна, браузер сам обновляет SW при изменении байтов файла. Навигационные запросы всегда идут в сеть (NetworkOnly), при офлайне — `/offline.html`; API и страницы не кешируются, поэтому после выхода/блокировки приватные данные не остаются в кеше.
- `assert` при сборке: `sw.js` не содержит приватных URL/данных и не прекеширует HTML/API; `precache` содержит только публичные ресурсы.

## 10. Интерфейс, PWA, Telegram

- Маршруты страниц: `/` (главная), `/test` (тест про ША); `/offline.html` — статическая офлайн-страница; остальные страницы подключают общие шаблоны 27 (28/29).
- Адаптивность: 375px — лендинг (hero, sticky-карточки этапов, коллаж стикеров, лента людей, таймлайн истории, FAQ, финал), все `Ui*` (кнопки/поля ≥44px, селекты/даты не выходят за экран), шапка и вкладки staff (горизонтальная прокрутка, активная вкладка в зоне видимости через `scrollIntoView`); desktop — сетки, 3D, parallax, custom scrollbar; проверка на iOS Safari/Android Chrome/desktop Chromium (и Telegram WebView).
- Доступность: семантика HTML, `h1` один на страницу, `aria-label`/`aria-expanded`/`aria-current`/`aria-pressed`/`role=radiogroup`/`role=dialog`, focus-visible кольца, управление с клавиатуры (сенсор/стрелки/Space/Enter/Escape), `prefers-reduced-motion` отключает анимации/3D-движение/авто-ленту/моргание/прыжки, alt/aria-hidden для декоративных картинок, alt для фото из `PhotoRef.alt`, контраст токенов из `docs/brand.md`.
- PWA:
  - **Манифест** `/manifest.webmanifest` — побайтно/семантически те же поля, что `.output/public/manifest.webmanifest`: `name: "Школа Актива 2026"`, `short_name: "Школа Актива"`, `description: "Отбор в Школу Актива: анкета, задания, собеседование и новости."`, `start_url: "/cabinet"`, `scope: "/"`, `display: "standalone"`, `orientation: "portrait"`, `background_color: "#252525"`, `theme_color: "#252525"`, `lang: "ru"`, `dir: "ltr"`, иконки `/icons/icon-192.png` 192×192, `/icons/icon-512.png` 512×512, `/icons/maskable-512.png` 512×512 `purpose: "maskable"`, shortcuts: «Анкета» `/cabinet/application`, «Сообщения» `/cabinet/messages`. Не добавлять `id`/менять `start_url`, чтобы не создать новую установку вместо обновления старой.
  - **HTML-мета**: `theme-color #252525`, `apple-mobile-web-app-capable yes`, `apple-mobile-web-app-title Школа Актива`, `viewport-fit=cover`, favicon 32, apple-touch-icon 180.
  - **Service worker** `/sw.js`: scope `/`; precache только собранных JS/CSS/шрифтов/иконок/`offline.html` (лимит файла 300 КБ, Three.js-чанк не прекешируется); `cleanupOutdatedCaches()`; обработчик `message` с `type=SKIP_WAITING` → `self.skipWaiting()`; навигация (`request.mode === "navigate"`) — `NetworkOnly`, при сбое сети — `createHandlerBoundToURL("/offline.html")`; никаких runtime-кешей страниц/API/медиа; `push` — парсит JSON `{title, body, url}` (при ошибке JSON берёт `event.data.text()` как `body`), `title` по умолчанию «Школа Актива»; `url` пропускает только same-origin (`safeUrl`: невалидный/чужой → `/cabinet`); `showNotification` с `icon/badge: "/icons/icon-192.png"`, `lang:"ru"`, `data:{url}`; `notificationclick` закрывает уведомление, ищет открытое окно своего origin, фокусирует и навигирует (при ошибке навигации игнорирует), иначе `openWindow(url)`; `clientsClaim()` в конце.
  - **Регистрация/обновление**: `registerType: prompt` (не autoUpdate); при новом SW показывается `AppUpdateBar` («Вышло обновление сайта.», кнопка «Обновить» → `updateServiceWorker(true)`/сообщение `SKIP_WAITING` + перезагрузка, крестик «Закрыть»; внутри Telegram не показывается); периодическая проверка обновлений раз в час (`periodicSyncForUpdates: 3600`); в dev SW выключен (включается только флагом `NUXT_PWA_DEV=1` / `PWA_DEV=1`); при ошибке регистрации сайт работает без SW.
  - **`usePush`**: состояния `loading | unsupported | needs-install | denied | off | on`; `unsupported` если нет VAPID-ключа/API; `needs-install` для iOS вне standalone; `denied` если `Notification.permission === "denied"`; `on/off` по `registration.pushManager.getSubscription()`; `enable`: `Notification.requestPermission()` → `subscribe({userVisibleOnly:true, applicationServerKey})` → `POST /api/push/subscribe` `{endpoint, keys}`; `disable`: POST `/api/push/unsubscribe` `{endpoint}`, затем `unsubscribe()`, `state="off"`; сообщения об ошибках как в исходнике (`Приложение ещё загружается…`, `Не получилось включить уведомления…`); не запрашивать разрешение автоматически при загрузке.
  - **Офлайн**: `/offline.html` — автономная страница без внешних файлов: тёмный фон `#252525`, знак «ША», заголовок «Нет связи», текст «Проверьте интернет. Ответы анкеты, которые успели сохраниться, никуда не денутся.», кнопка «Попробовать ещё раз» (`location.reload()`), `lang=ru`, viewport.
  - **Сохранение старой PWA**: тот же origin/домен, те же `/sw.js`, `/manifest.webmanifest`, `/icons/*`, `/offline.html`, scope `/`; старый зарегистрированный SW обновляется новым файлом `/sw.js` (браузер увидит изменение байтов); старые открытые вкладки могут запрашивать старые hashed-ассеты `/_nuxt/*`, `/_fonts/*` — сервер обязан отдавать их по прежним URL в переходный период (тикет 30 обеспечивает сохранение каталога старого релиза; ориентир — не менее 30 дней после переключения или до отдельного решения владельца, см. раздел 14); старые `push_subscriptions` и VAPID-ключи не меняются, существующая подписка продолжает получать пуши с тем же payload/TTL 24ч без повторного `subscribe`.
- Telegram Mini App: `entries/telegram.ts` на всех страницах; внутри Telegram не показывать `AppUpdateBar`; `ready()/expand()`; на `/test` при `user.needsProfile` кнопка `testNextAction` ведёт на `/cabinet/welcome` (уже реализовано в компоненте); `/tg` и обработка `screen/to` — тикет 28; staff-ссылки `/tg?to=/staff/...` — 29; шаблоны 27 должны корректно работать во фрейме Telegram (viewport-fit=cover, safe-area при необходимости, без UMD-конфликтов с telegram-web-app.js).
- PWA и Telegram в тестах: см. раздел 11.

## 11. Тесты

- Модульные (vitest/TS; перенос и новые):
  - `frontend/src/landing/cta.test.ts` — 6 тестов CTA (open/upcoming/closed/вошедший staff/candidate/needsProfile/без сезона);
  - `frontend/src/landing/ribbon.test.ts` — `wrap`, `isDrag`, `decay`, `cruise`, `copiesNeeded` (включая `RESUME_AFTER=4000`, скорость 40, порог 6px, инерцию 4%);
  - `frontend/src/landing/stickers.test.ts` — логотип последний по центру, уникальность имён, выход за коллаж ≤4% на narrow/wide;
  - `frontend/src/games/*.test.ts` — перенос всех 6 файлов (`games`, `merge`, `pixel`, `quiz`, `snake`, `tetris`): правила, сиды, детерминизм, границы;
  - `frontend/src/utils/calendar.test.ts`, `rich-help.test.ts` — перенос;
  - новые: `shared/password-rules`, `shared/login`, `shared/onboarding`, `shared/faculty`, `shared/form`/`submitProblems`, `shared/review` (`allowedScores`), `shared/site/content` (`hasContent`, `siteContentSchema`, `DEFAULT_CONTENT`), `shared/games/rules` (`implausible`, `isBetter`, `describeResult`, константы времени), `miniapp-entry` (`miniAppTarget` запрещает `//`, `\\`, control chars, `/tg`; `screen=test/site`; `testNextAction`), `moscow` (`mskFromInput` 23:59 МСК → UTC, `mskDayKey` 23:30 UTC), `telegram` (`inTelegram` по hash/sessionStorage, `telegramInitData` приоритеты, `loadTelegramSdk` один раз и ошибка → null), `safeUrl` SW (если вынесена в тестируемый модуль: same-origin/чужой/невалидный URL → `/cabinet`), `useAutosave` (очередь по ключу, flush, ошибка, beforeunload), `useAction` (сеть/JSON/ignoreResponseError).
  - Python-тесты хелперов шаблонов: `asset_url` по manifest, экранирование Jinja (autoescape), `X-Robots-Tag`, редиректы `/test` без сессии/с временным паролем.
- Интеграционные на PostgreSQL 16:
  - `pytest` проверяет, что `/` рендерится сервером при пустом/заполненном `site_contents` и при пустом сезоне (соответствие `DEFAULT_CONTENT`), пререндер содержит заголовок, тексты, ссылки, JSON-LD Organization/FAQPage, canonical/OG;
  - `/test` без сессии → редирект на `/login?from=%2Ftest`; с сессией кандидата без знакомства → 200 и `GameShaTest` props без правильных ответов; после прохождения теста серверный рендер/пропсы содержат `done` и не содержат `correct`;
  - статика: `/manifest.webmanifest`, `/sw.js`, `/offline.html`, `/icons/*`, `/fonts/*`, `/brand/*`, `/participation/parent-consent.docx` отдаются с ожидаемыми MIME/кодами/кешем; hashed-ассеты — `immutable`, `sw.js`/manifest — `no-cache`; старые пути `/_nuxt/*` (тестовый legacy-каталог) доступны на время перехода.
- Контрактные со старой версией:
  - Сравнить `manifest.webmanifest` со старым (JSON-равенство полей); сравнить поведение `landingCta`/`sticker`-раскладки/игровых правил с эталонными тестами;
  - HTTP-сравнение `/` и `/test` на одной копии данных (тексты, ссылки, SEO-теги, JSON-LD; допустимы различия только в разметке/хэшах ассетов);
  - Проверка, что CSS-переменные/токены и шрифты совпадают (значения из `main.css`/`docs/brand.md`, отсутствие внешних запросов шрифтов);
  - Проверка, что старый SW-клиент (зафиксированный `sw.js` из `.output/public/sw.js` или эталонная копия) и новый клиент обмениваются `SKIP_WAITING`, и оба понимают `push`-payload `{title,body,url}`.
- Гонки и повторные запросы:
  - двойной клик «Пройти тест/Узнать результат» не отправляет второй `POST` (pending/фаза result); повторная отправка из двух вкладок обрабатывается сервером 25 (вторая получает отказ «Вы уже прошли тест»), UI показывает сообщение и обновляет `done`;
  - двойной `enable/disable` push не создаёт дубль подписки/не падает (upsert/deleteMany); повторное сообщение `SKIP_WAITING` идемпотентно;
  - параллельные запросы `NotificationBell`/refresh не дублируют пункты; `useAutosave` не допускает перестановки ответов одного поля.
- Браузерные / визуальные:
  - Playwright (Chromium): лендинг на 375×812 и 1440×900 — отсутствие горизонтального переполнения (кроме намеренных лент), hero/3D запускается при WebGL, fallback-картинки при отключённом WebGL, `prefers-reduced-motion` отключает анимации/авто-ленту, все секции видны, FAQ/история/фото-слайдер/перетаскивание ленты/«поддеть» наклейки/подсветка куклы mascot и переворот карточек работают; визуальные снимки baseline (синтетические данные) для основных состояний;
  - `/test`: все фазы, прогресс, «Назад» сохраняет вариант и копит время, результат, повторное открытие после прохождения;
  - PWA: Lighthouse-проверка `manifest`/`installable`/`service worker` (наличие, scope, start_url, icons), установка с нуля, офлайн-навигация показывает `/offline.html`, сетевые ответы/API/страницы не попадают в Cache Storage; обновление: поднимается новый SW, появляется `AppUpdateBar` (кроме Telegram), «Обновить» активирует и перезагружает, «Закрыть» оставляет старую версию до следующего раза; `NotificationBell`/`usePush` состояния (unsupported/denied/off/on/needs-install на iOS UA + standalone эмуляция);
  - Telegram WebView-эмуляция: hash `#tgWebAppData=...` → сохранение в sessionStorage, загрузка только в Telegram, `ready/expand`, скрытие `AppUpdateBar`; вне Telegram скрипт telegram.org не запрашивается;
  - Проверка PWA и пуша на стенде после копирования старой БД/ключей: установленная старая PWA обновляется на новый `/sw.js`, старая подписка получает тестовый пуш без переподписки.
- Ручная проверка:
  - открыть лендинг на реальном iPhone/Android/desktop, проверить 3D-объекты, GSAP-секции, sticky-этапы, ленту, скроллбар, маскотов; проверить, что без JS/WebGL контент читаем;
  - установить PWA на Android/desktop, открыть офлайн, обновить версию, проверить, что анкета/форма не перезагружается самопроизвольно;
  - проверить шрифты (Konkovo, Retrogression без цифр, Bickham, Cormorant, Inter) и лицензионные ограничения (см. 14);
  - проверить отсутствие внешних запросов на шрифты/картинки (кроме ссылок соцсетей по клику) в Network.

## 12. Измеримые критерии приёмки

- [ ] `vite build` + `workbox injectManifest` проходят; в `.frontend-dist/.vite/manifest.json` есть входы `landing`, `test`, `shared`/`pwa`; страницы `/` и `/test` отдают 200 с подключёнными hashed CSS/JS; в HTML нет Nuxt-специфичных атрибутов/ошибок гидратации.
- [ ] CSS содержит все токены `--color-brand-*` (14), `--font-*` (5), смысловые токены (`ink`, `ink-soft`, `paper`, `card`, `line`, `accent`, `accent-ink`, `lime`, `danger`, `ok`) и `@theme static`; значения совпадают с `app/assets/css/main.css`; шрифты Konkovo/Retrogression/Bickham/Cormorant/Inter раздаются с домена, без запросов к Google Fonts в рантайме; `font-display: swap`; `font-synthesis: none`.
- [ ] Страница `/` рендерит все непустые разделы из `/api/site`, скрывает пустые; при пустом сезоне CTA «Зарегистрироваться»/«Анкета скоро откроется»; все 6 вариантов `landingCta` проходят тест; OG/JSON-LD/canonical соответствуют разделу 3.1; `html.landing` скрывает системный скроллбар.
- [ ] Three.js: при WebGL2 создаётся сцена с 8/6 объектами, `pointer`/`scroll`/`poke` работают, кадры останавливаются вне экрана/в скрытой вкладке, `dispose` освобождает ресурсы; без WebGL/при ошибке показываются 4 fallback-картинки; при `prefers-reduced-motion` — неподвижный кадр.
- [ ] GSAP-анимации (`About`, `Selection`, `Interlude`, `Program`, `History`, `Faq`, `Finale`, `Hero` scroll) запускаются, корректно убираются при уходе (`context.revert`), не выполняются при reduced motion; `Interlude` показывает 10 стикеров, логотип последний; `People` лента/статичный режим по числу людей; `PhotoSlider` свайп/стрелки/клавиатура/счётчик.
- [ ] Портируемые тесты `app/landing` (3 файла), `app/games` (6), `app/utils` (2) и новые тесты shared/hooks проходят; все 11 исходных файлов тестов имеют соответствие в `frontend/`.
- [ ] `/test` требует сессии (без сессии 302/303 `/login?from=%2Ftest`), при `mustChangePassword` → `/password`; остров `GameShaTest` проходит сценарий intro→question→result, не показывает правильные ответы, кнопка «Назад» сохраняет выбранный вариант и копит время, повторная отправка блокируется; результат/ошибки/пустые вопросы соответствуют `ShaTest.vue`.
- [ ] `/manifest.webmanifest` JSON-равен эталону `.output/public/manifest.webmanifest` (все поля, иконки, shortcuts, цвета, `start_url=/cabinet`, `scope=/`); `/manifest.webmanifest` и `/sw.js` отдаются с `Cache-Control: no-cache` (или эквивалентом без долгого кеша), иконки доступны 200 с `image/png`.
- [ ] `/sw.js` содержит precache только публичных ассетов и `offline.html`; `three`-чанк отсутствует в precache; навигация NetworkOnly + fallback `/offline.html`; API/страницы не кешируются; `message SKIP_WAITING` вызывает `skipWaiting`; `clientsClaim`; `push` принимает `{title,body,url}` и текст, `safeUrl` не открывает чужой origin; `notificationclick` фокусирует существующую вкладку/открывает новую; тесты/проверка Cache Storage подтверждают отсутствие приватных данных.
- [ ] `AppUpdateBar` появляется при новом SW (вне Telegram), «Обновить» активирует SW и перезагружает страницу, «Закрыть» скрывает баннер; `periodicSyncForUpdates`/проверка обновлений раз в час настроена; в Telegram баннер не показывается; `usePush` проходит состояния `unsupported`, `needs-install` (iOS Safari не standalone), `denied`, `off`, `on`; enable/disable вызывают `/api/push/subscribe`/`unsubscribe` с `{endpoint, keys}`/`{endpoint}`; запрос разрешения не происходит автоматически.
- [ ] `/offline.html` открывается без сети, не содержит внешних запросов, кнопка перезагружает страницу; текст и стили совпадают с `public/offline.html`.
- [ ] Старая PWA: на стенде с сохранёнными старыми файлами и БД установленная PWA обновляется до нового `/sw.js` без создания второй установки/потери `start_url`; открытая старая вкладка получает 200 на старые `/_nuxt/*` ссылки (пока они хранятся); существующая запись `push_subscriptions` получает тестовый пуш без повторного `subscribe` и открывает корректный экран по `url`.
- [ ] Telegram: вне Telegram `telegram-web-app.js` не загружается; внутри Telegram (hash или SDK) `ready()`/`expand()` вызваны, `initData` сохранён в `sessionStorage` под `sha:tg-init-data`; `haptic` не вызывает `navigator.vibrate` вне Telegram.
- [ ] Вёрстка на 375px и desktop не имеет горизонтального переполнения страницы, кликабельные элементы ≥44px, focus-visible, контраст токенов; axe/Playwright не находит критичных нарушений на `/` и `/test`.
- [ ] `ruff`/типы/pytest/vitest зелёные; нет изменений схемы БД/Alembic; в сборке/репозитории нет секретов и внешних шрифтовых запросов; документация `docs/reference/frontend.md`, `pwa.md`, `design-tokens.md` создана.

## 13. Артефакты и документация

- Код: `frontend/` (Vite-конфиг, `src/styles/main.css`, `src/entries/*`, `src/shared/*`, `src/landing/*`, `src/games/*`, `src/components/landing/*`, `src/components/ui/*`, `src/components/app/{Mark,Header,UpdateBar,DemoBar,NotificationBell,StageTimeline}.vue`, `src/components/game/ShaTest.vue`, `src/islands/mount.ts`, `src/sw/sw.ts`, `pwa/manifest.webmanifest`, `public/*`), `app/templates/` (`base.html.j2`, `partials/*`, `pages/index.html.j2`, `pages/test.html.j2`), `app/web/` (Jinja-окружение, asset-manifest, обработчики страниц `/` и `/test`, статика/legacy-статика), общие Python-хелперы для шаблонов/даты/asset.
- Тесты: `frontend/src/**/*.test.ts` (перенесённые 11 + новые), `tests/web/test_templates_and_pages.py`, `tests/web/test_pwa_assets.py`, Playwright-сценарии `tests/e2e/landing.spec.ts`, `pwa.spec.ts`, `test-page.spec.ts`, `telegram.spec.ts`; фикстуры/снимки только на синтетических данных.
- Документация: `docs/reference/frontend.md` (конвейер, структура, острова, общие модули), `docs/reference/pwa.md` (манифест, SW, обновление, офлайн, push, совместимость старой PWA, legacy-ассеты, VAPID), `docs/reference/design-tokens.md` (токены, шрифты, лицензии/ограничения), `docs/reference/telegram-client.md` (inTelegram/initData/haptic); запись в `INDEX.md` — интегратор.
- Ассеты: перенесённые `public/brand/*` (логотипы, маскоты, объекты, стикеры, текстуры, `og.jpg`), `public/fonts/*`, `public/icons/*`, `public/favicon-32.png`, `public/offline.html`, `public/participation/parent-consent.docx`; при необходимости — Python-порт `scripts/make_stickers.py` (или оставить генерацию ассетов вне рантайма, решение в тикете 03).
- Обновлений README/INDEX/шаблона/чужих тикетов автор не делает.

## 14. Риски и открытые вопросы

- Риски:
  - Расхождение визуала/анимаций при переносе с Nuxt/Vue на Jinja2/Vite: мера — эталонные снимки/записи старого лендинга, портированные тесты, ручная проверка на устройствах, сохранение всех CSS-токенов и GSAP-параметров.
  - Потеря старой PWA/подписок из-за смены origin/путей манифеста/SW/VAPID: мера — жёсткие инварианты в `docs/reference/pwa.md`, проверка на стенде с копией старой БД и ключей, запрет менять `start_url/scope/id` и пути SW.
  - Тяжёлый Three.js/GSAP в общем бандле или в precache: мера — динамические import(), `maximumFileSizeToCacheInBytes=300KB`, проверка manifest/sw.js в CI, лимиты на размер JS.
  - Внешние шрифты/лицензии: Konkovo и Bickham Script One имеют неясные/рискованные условия распространения (см. `docs/brand.md`); Bickham — неофициальная кириллизация коммерческого шрифта, Konkovo — флаг «только просмотр»; Retrogression без явной лицензии. Мера: до публичного релиза получить решение владельца/юридическую проверку; при необходимости заменить Bickham на кривые/SVG или открытый аналог, Konkovo — только если разрешено; в публичном репозитории не публиковать файлы без права распространения.
  - Ошибки в SW могут закешировать приватные данные: мера — NetworkOnly для навигации, отсутствие runtime-кешей API/HTML, проверка Cache Storage в тестах, `cleanupOutdatedCaches`.
  - Разные версии Workbox/сервера могут отдавать `sw.js` с ошибкой MIME/кеша: мера — `application/javascript`, `no-cache`, проверка в браузере/Playwright.
- Открытые вопросы:
  - Лицензии/права на шрифты Konkovo, Bickham Script One (кириллизация), Retrogression и возможность их публикации в публичном репозитории/раздачи с сайта — **требует решения владельца** (варианты: оставить с текущими файлами, заменить на открытые шрифты/кривые, убрать Bickham из веб-шрифтов).
  - Сколько времени и каким способом хранить старые hashed-ассеты Nuxt `/_nuxt/*` и `/_fonts/*` после переключения (каталог старого релиза на сервере vs копия в образе): тикет 30 должен зафиксировать; предлагаемый минимум — 30 дней или до отдельного решения владельца.
  - Нужно ли на `/test` добавлять `X-Robots-Tag: noindex` (в исходнике его нет) — по умолчанию не добавлять; решение владельца.
  - Нужно ли сохранять dev-режим SW (`NUXT_PWA_DEV=1`) в новом стеке или достаточно production-сборки — предлагается сохранить флаг для отладки пушей; не влияет на прод.
  - Точный набор и формат self-host шрифтов Cormorant/Inter (какие веса/сабсеты/italics скачивать) — выбрать по используемым в CSS семействам/начертаниям (Cormorant 400–700 normal/italic latin+cyrillic; Inter 400–700 latin+cyrillic); вопрос к дизайнеру/владельцу только если нужны дополнительные начертания.
  - Нужно ли переносить `scripts/make-stickers.ts` в Python/Pillow или оставить только готовые webp-ассеты — зависит от решения тикета 03 по скриптам; на рантайм не влияет.
  - CSP/security headers для страниц не заданы в исходнике; если владелец хочет CSP, это отдельное решение (может потребовать nonce для JSON-LD/инлайн-стилей) — по умолчанию не вводить.

## 15. Чек-лист покрытия

- Маршруты API (потребляются; реализация — другие тикеты): `GET /api/site`, `GET /api/season`, `GET /api/session`, `GET /api/cabinet/test`, `POST /api/cabinet/test/submit`, `GET /api/notifications`, `POST /api/notifications/read`, `POST /api/auth/logout`, `POST /api/push/subscribe`, `POST /api/push/unsubscribe`, `POST /api/demo/reset`, `GET /api/avatars/[key]`.
- Публичные маршруты: `/` (страница), `/test` (страница), `/offline.html`, `/manifest.webmanifest`, `/sw.js`, статика `/icons/*`, `/fonts/*`, `/brand/*`, `/favicon-32.png`, `/participation/parent-consent.docx`; серверные `robots.txt`/`sitemap.xml`/`llms.txt`/`/media/site/*` — тикет 24 (27 даёт шаблоны/статику).
- Страницы (2 из 46): `/` (`app/pages/index.vue`), `/test` (`app/pages/test.vue`); офлайн-страница `public/offline.html`; общие шаблоны/макеты для остальных 44 страниц (`default`, `staff`, `AppHeader`, `AppNotificationBell`, `AppStageTimeline`).
- Составные части 33 из 88 компонентов:
  - `app/components/landing/*` — все 17;
  - `app/components/ui/*` — все 9;
  - `app/components/app/{Mark,Header,UpdateBar,DemoBar,NotificationBell,StageTimeline}.vue` — 6;
  - `app/components/game/ShaTest.vue` — 1.
  - Примечание: остальные 55 компонентов: 20 в 28 (6 app + 3 form + 11 game), 35 в 29 (18 staff + 6 admin + 10 dash + 1 app InviteForm).
- Таблицы / enum: не создаются; читаются через API (`site_contents`, `site_images`, `seasons`, `stages`, `users`, `sessions`, `quiz_questions`, `quiz_attempts`, `notifications`, `notification_preferences`, `push_subscriptions`, `uploads`/аватары косвенно). Enum не меняются.
- Команды и callback-кнопки бота: клиентская обработка deep links `/tg?screen=test|site` и `login_`, `reset`, `parent_consent` — контракты 19/20/28; 27 обеспечивает `telegramInitData`/`inTelegram`/SDK для `/tg` и страниц. Сами команды в 27 не реализуются.
- Задания worker: не относятся (тикеты 21/22 пишут доставки/пуши, которые принимает SW; 27 реализует `push`/`notificationclick` в SW и `usePush`).
- Скрипты: `scripts/make-stickers.ts` (ассеты/диспозиция в 03), порт проверок/сборки Vite/Workbox; `scripts/share.sh` не переносится; `scripts/set-password`, `demo-reset` и т.д. — тикеты 03/06.
- Тесты-источники: `app/landing/cta.test.ts`, `ribbon.test.ts`, `stickers.test.ts`; `app/games/games.test.ts`, `merge.test.ts`, `pixel.test.ts`, `quiz.test.ts`, `snake.test.ts`, `tetris.test.ts`; `app/utils/calendar.test.ts`, `rich-help.test.ts`; релевантные проверки `lib/auth/password-rules.test.ts`, `lib/auth/login.test.ts`, `lib/profile/onboarding.test.ts`, `lib/profile/faculty.test.ts`, `lib/applications/form.test.ts`, `lib/assessment/rules.test.ts`, `lib/site/content.test.ts`, `lib/site/landing.test.ts`, `lib/games/rules.test.ts` (клиентские копии shared-модулей); плюс новые PWA/Telegram/браузерные тесты.

## 16. Оценка

Ориентир: 6–8 человеко-дней. Основные риски по срокам: лендинг с Three.js/GSAP/стикерами/лентой и точным совпадением анимаций; аккуратный перенос общих Vue-островов и дизайн-системы; PWA/SW с сохранением старой установки и подписок; решение по лицензиям шрифтов и организация legacy-ассетов на переходный период (совместно с 30). Без готовых API 24/25/22 страницы можно собрать на контрактных фикстурах, но финальная приёмка PWA/пуша и `/test` закрывается после интеграции этих тикетов и репетиции 30.
