# PWA: манифест, service worker, обновление и совместимость старой установки

Документация тикета 27. Главный инвариант: **новая версия сайта должна
обновлять уже установленную старую PWA, а не создавать вторую установку, и
не ломать существующие push-подписки.**

## Неизменные контракты

| Что | Значение |
|---|---|
| Манифест | `/manifest.webmanifest` (исходник `frontend/pwa/manifest.webmanifest`) |
| Service worker | `/sw.js`, scope `/` |
| Офлайн | `/offline.html` |
| Иконки | `/icons/icon-192.png`, `/icons/icon-512.png`, `/icons/maskable-512.png`, `/icons/apple-touch-icon.png` |
| `start_url` | `/cabinet` |
| `scope` | `/` |
| Цвета | `background_color`/`theme_color` `#252525` |
| Ориентация | `portrait`, `display: standalone` |
| Язык | `lang: ru`, `dir: ltr` |
| Shortcuts | «Анкета» `/cabinet/application`, «Сообщения» `/cabinet/messages` |
| Push payload | `{title, body, url}` (как в тикете 22) |
| VAPID | те же `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT` из старого окружения |
| `push_subscriptions` | не мигрируют и не пересоздаются |

Манифест перенесён **побайтно** из `.output/public/manifest.webmanifest`
(JSON-равенство проверяет `app/tests/web/test_pwa_assets.py`). Нельзя
добавлять `id`, менять `start_url`, `scope`, `orientation`, цвета, иконки
или shortcuts: иначе браузер может считать приложение другим и создать
вторую установку. `sw.js` и `manifest.webmanifest` отдаются с
`Cache-Control: no-cache`, чтобы браузер видел обновление; hashed-ассеты
`/assets/*` — `public, max-age=31536000, immutable`.

## Манифест

Поля (эталон):

```json
{
  "name": "Школа Актива 2026",
  "short_name": "Школа Актива",
  "description": "Отбор в Школу Актива: анкета, задания, собеседование и новости.",
  "start_url": "/cabinet",
  "scope": "/",
  "display": "standalone",
  "orientation": "portrait",
  "background_color": "#252525",
  "theme_color": "#252525",
  "lang": "ru",
  "dir": "ltr",
  "icons": [
    {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
    {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
    {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}
  ],
  "shortcuts": [
    {"name": "Анкета", "url": "/cabinet/application"},
    {"name": "Сообщения", "url": "/cabinet/messages"}
  ]
}
```

## Service worker (`frontend/src/sw/sw.ts`)

Собран Workbox (`injectManifest`):

1. `precacheAndRoute(self.__WB_MANIFEST)` + `cleanupOutdatedCaches()`.
   В precache попадают только публичные собранные JS/CSS/иконки/шрифты и
   `offline.html` (`globPatterns: ["**/*.{js,css,svg,png,ico,woff2}", "offline.html"]`,
   лимит файла 300 КБ). `three`- и `gsap`-чанки вынесены и исключены.
   Страницы/HTML (кроме `offline.html`) и `/api/*` в precache не попадают;
   сборка `scripts/build.mjs` это проверяет.
2. Навигация (`request.mode === "navigate"`) — `NetworkOnly`; при сбое
   сети — `createHandlerBoundToURL("/offline.html")`. Никаких runtime-кешей
   страниц, API или медиа: права/выход/блокировка действуют сразу, приватные
   данные не остаются в Cache Storage.
3. Обновление — с согласия: обработчик `message` с `{type: "SKIP_WAITING"}`
   вызывает `self.skipWaiting()`; в конце `clientsClaim()`. Автоматического
   `skipWaiting` нет, поэтому открытая анкета не перезагружается сама.
4. `push`: парсит JSON `{title, body, url}`; при ошибке JSON берёт
   `event.data.text()` в `body`; заголовок по умолчанию «Школа Актива».
   `safeUrl` (`src/sw/safe-url.ts`) пропускает только same-origin, иначе
   ведёт на `/cabinet`. Уведомление: `icon/badge: /icons/icon-192.png`,
   `lang: "ru"`, `data: {url}`.
5. `notificationclick`: закрывает уведомление, ищет уже открытое окно
   своего origin, фокусирует и навигирует (ошибку навигации игнорирует);
   иначе `openWindow(url)`.

## Регистрация и обновление

`frontend/src/entries/pwa.ts` вызывает `registerServiceWorker()` из
`shared/pwa.ts`:

- `registerType: prompt`: новый SW получает `installed`/`waiting`, страница
  показывает `AppUpdateBar` («Вышло обновление сайта.», «Обновить»,
  «Закрыть»). «Обновить» отправляет `SKIP_WAITING` и перезагружает страницу
  по `controllerchange` (со страховочным таймером 1.5 с); «Закрыть» скрывает
  баннер до следующего обновления.
- Проверка обновлений — раз в час (`setInterval` 3 600 000 мс, аналог
  `periodicSyncForUpdates: 3600`), плюс проверка waiting при возврате на
  вкладку.
- Внутри Telegram (`inTelegram()`) `AppUpdateBar` не показывается.
- В dev SW выключен; включается `PWA_DEV=1` (сервер кладёт `pwaDev: true`
  в `app-config`). Ошибка регистрации не ломает сайт.
- `usePush` (`composables/usePush.ts`): состояния
  `loading | unsupported | needs-install | denied | off | on`.
  `unsupported` — нет VAPID-ключа/API; `needs-install` — iOS Safari вне
  standalone; `denied` — запрет в браузере; `on/off` — по
  `pushManager.getSubscription()`. Разрешение не запрашивается само:
  только по действию пользователя `enable()`:
  `Notification.requestPermission()` → `pushManager.subscribe({userVisibleOnly: true, applicationServerKey})`
  → `POST /api/push/subscribe {endpoint, keys}`; `disable()` →
  `POST /api/push/unsubscribe {endpoint}` → `subscription.unsubscribe()`.
  Тексты ошибок: «Приложение ещё загружается. Обновите страницу и попробуйте
  снова.», «Не получилось включить уведомления. Попробуйте ещё раз или в
  другом браузере.».

## Офлайн

`frontend/public/offline.html` — самостоятельная страница без внешних
файлов: тёмный фон `#252525`, знак «ША», «Нет связи», текст «Проверьте
интернет. Ответы анкеты, которые успели сохраниться, никуда не денутся.»,
кнопка «Попробовать ещё раз» (`location.reload()`), `lang="ru"`, viewport.
Копируется Vite в `.frontend-dist/offline.html` и прекешируется SW.

## Совместимость со старой PWA и переходный период

- Домен/origin, `/sw.js`, `/manifest.webmanifest`, `/offline.html`,
  `/icons/*`, scope `/` — те же. Старый зарегистрированный SW обновится
  новым файлом `/sw.js`, как только браузер увидит изменение байтов
  (страница регистрирует тот же URL; повторная регистрация идемпотентна).
- Старые открытые вкладки могут запрашивать старые hashed-ассеты
  `/_nuxt/*` и `/_fonts/*`. Сервер отдаёт их из read-only каталога старого
  релиза: переменная `LEGACY_PUBLIC_DIR` (или `<repo>/legacy-public/`),
  внутри ожидаются подкаталоги `_nuxt/` и `_fonts/` из
  `.output/public/` релиза `654630f`. Каталог лежит на сервере в
  `/root/sha-site/legacy-public` и монтируется read-only в
  `/app/legacy-public` (см. `docs/deploy.md`); срок хранения — не менее 30
  дней после переключения или до решения владельца. При отсутствии файлов —
  404; новые hashed-ассеты живут в `/assets/*`.
- VAPID-ключи не генерируются заново: `usePush` берёт публичный ключ из
  `VAPID_PUBLIC_KEY` (старый `NUXT_PUBLIC_VAPID_PUBLIC_KEY`) через
  `app-config`; приватный ключ использует серверная рассылка тикета 22.
  Существующие записи `push_subscriptions` продолжают получать пуши с тем
  же payload/TTL 24 ч без повторного `subscribe`.
- После переключения проверить на стенде (тикет 30): установленная старая
  PWA обновляется на новый `/sw.js` без второй установки; старые ссылки
  `/_nuxt/*` отвечают 200; старая подписка получает тестовый пуш и открывает
  нужный экран по `url`; офлайн показывает `/offline.html`; в Cache Storage
  нет HTML/API/приватных ответов.

## Проверки

- `app/tests/web/test_pwa_assets.py`: JSON-равенство манифеста, MIME и
  Cache-Control (`no-cache` у sw/manifest, `immutable` у `/assets/*`),
  `/offline.html`, статика, legacy-пути, инварианты исходников SW и CSS,
  проверка собранного `.frontend-dist/sw.js` (если сборка есть).
- `frontend/src/sw/safe-url.test.ts`: same-origin/чужой/невалидный URL.
- `frontend/scripts/build.mjs`: сборка падает при нарушении состава
  precache/отсутствии чанков.
- Ручная/Lighthouse-проверка установки, офлайна, обновления и пуша на
  старую подписку — после интеграции API 22 и стенда 30.
