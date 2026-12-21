# Telegram Mini App: клиентская инициализация

Перенос `app/utils/telegram.ts` и `app/plugins/telegram.client.ts`.

## Модуль `frontend/src/shared/telegram.ts`

(`frontend/src/utils/telegram.ts` реэкспортирует его для совместимости
импортов.)

- `STASH = "sha:tg-init-data"` — ключ `sessionStorage`.
- `inTelegram(): boolean` — `true`, если:
  1. есть `window.Telegram.WebApp.initData` (SDK уже загружен);
  2. `location.hash` содержит `tgWebAppData` (Telegram дописывает подпись к
     адресу при открытии Mini App);
  3. в `sessionStorage` есть сохранённая подпись.
  Вне Telegram сторонний скрипт не загружается.
- `telegramInitData(): string | null` — приоритет:
  `Telegram.WebApp.initData` → `tgWebAppData` из hash (`URLSearchParams`) →
  `sessionStorage[STASH]`.
- `stashInitData(value)` — пишет в `sessionStorage`; ошибки приватного
  режима игнорируются.
- `loadTelegramSdk(): Promise<TelegramWebApp | null>` — вставляет
  `https://telegram.org/js/telegram-web-app.js` один раз (memoized promise),
  при `onerror` возвращает `null` и разрешает повторную попытку. Повторный
  вызов при уже существующем `Telegram.WebApp` сразу возвращает его.
- `haptic(kind: "tap" | "success" | "error")` — вызывает
  `Telegram.WebApp.HapticFeedback` только если он есть; вне Telegram молчит
  (`navigator.vibrate` не используется).

## Вход `frontend/src/entries/telegram.ts`

Подключается в `base.html.j2` на всех страницах (`vite_entry("telegram")`).
Порядок:

1. если `!inTelegram()` — выйти;
2. сразу забрать `initData` из адреса/хранилища и сохранить в
   `sessionStorage` (адресная строка теряет hash при переходах);
3. загрузить SDK;
4. вызвать `webApp.ready()` и `webApp.expand()`;
5. если в адресе подписи не было, а SDK отдал `initData` — сохранить её.

`AppUpdateBar` внутри Telegram не показывается (проверка `inTelegram()` в
компоненте). Viewport в `base.html.j2` содержит `viewport-fit=cover`;
UMD-конфликтов с `telegram-web-app.js` нет — клиентские модули собираются
как ES-модули, SDK подключается только по необходимости.

## Контракт ссылок `/tg`

Бот ведёт в Mini App через `/tg?screen=test|site` и `/tg?to=/...`.
Клиентские переходы Mini App (`miniAppTarget`, `testNextAction`,
`miniAppSitePath`) перенесены в `frontend/src/shared/auth/miniapp-entry.ts` и
покрыты тестами. Сама страница `/tg` и обработка `screen/to` относятся к
тикету 28; на `/test` кнопка результата использует `testNextAction(user)`:
`/staff` для организатора, `/cabinet/welcome` при `needsProfile`,
`/cabinet` для кандидата, `/` для гостя.

## Проверка

- `frontend/src/shared/telegram.test.ts`: `inTelegram` по hash и
  sessionStorage, приоритеты `telegramInitData`, `loadTelegramSdk` один раз
  и `null` при ошибке, `haptic` вне Telegram.
- Ручная/Playwright-эмуляция (после интеграции): hash
  `#tgWebAppData=...` → сохранение в sessionStorage, загрузка скрипта только
  в Telegram, `ready/expand`, скрытие `AppUpdateBar`; вне Telegram запросов
  к `telegram.org` нет.
