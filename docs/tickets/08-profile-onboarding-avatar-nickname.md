# 08 — Знакомство, профиль, аватар, ник, личный кабинет организатора и настройки уведомлений

## 1. Цель и результат

В Python-версии работают: экран знакомства («Давай познакомимся») с подстановкой уже известных данных и выдачей логина/почты/пароля пришедшим из Telegram; профиль для рейтинга (ник, аватарка, отображаемое имя); загрузка/удаление и обработка аватарки; смена ника с проверкой уникальности и паузой 7 дней; личный кабинет организатора (`/api/staff/me`, изменение имени/фамилии); настройки уведомлений (тумблеры Telegram/пуш по категориям, состояние привязки Telegram и число устройств). Поведение, JSON-поля, тексты ошибок, файловая раскладка аватарок и аудит совпадают с исходником.

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/cabinet/onboarding` — `server/api/cabinet/onboarding.get.ts`;
  - `POST /api/cabinet/onboarding` — `server/api/cabinet/onboarding.post.ts`;
  - `GET /api/cabinet/profile` — `server/api/cabinet/profile.get.ts`;
  - `POST /api/cabinet/profile/nickname` — `server/api/cabinet/profile/nickname.post.ts`;
  - `POST /api/cabinet/profile/avatar` — `server/api/cabinet/profile/avatar.post.ts` (multipart, мимо `defineAction`);
  - `POST /api/cabinet/profile/avatar-delete` — `server/api/cabinet/profile/avatar-delete.post.ts`;
  - `GET/POST /api/notifications/preferences` — `server/api/notifications/preferences.*.ts` (маршрут принадлежит тикету 21; 08 задаёт требования экрана настроек);
  - `GET /api/staff/me`, `POST /api/staff/me/profile` — `server/api/staff/me.get.ts`, `server/api/staff/me/profile.post.ts` (маршруты принадлежат тикету 23; 08 задаёт формат профиля/аватара).
  - Вне тикета, но использует этот домен: `GET /api/avatars/[key]` — `server/api/avatars/[key].get.ts` (раздача файла; тикет 24); `POST /api/admin/people/reset-nick` (`server/api/admin/people/reset-nick.post.ts`) — тикет 23 (вызывает `resetNickname` из этого тикета); `POST /api/telegram/link` — тикет 07.
- Публичные HTTP-маршруты: не относятся. `/api/avatars/[key]` — публичный API-маршрут раздачи аватарки, переносится тикетом 24 (в 08 — только формат ключа/файла и URL); публичные маршруты вне `/api` (`robots.txt`, `sitemap.xml`, `llms.txt`, `/media/site/...`) — тикет 24.
- Серверные утилиты:
  - `server/utils/session.ts`: `currentUser`, `requireUser`, `requireSignedIn`, `requirePermission`, `requireProfile` (реализация 05/06);
  - `server/utils/action.ts`: `defineAction`;
  - `server/utils/audit.ts`: `audit`;
  - `server/middleware/origin.ts` (05) — для всех POST, включая multipart-загрузку аватара.
- Модули `lib`:
  - `lib/profile/onboarding.ts`: `COURSES = ["1","2"]`, `FACULTIES = ["МЭО","СНиМК","ВШУ","НАБ","ИТиАБД","ФЭБ","ЮФ","ФФ"]`, `checkOnboarding`, `checkCredentials`, `suggestAnswers` (в Python `suggestAnswers` вынесен в тикет 10, чтобы не было цикла; контракт описан в 10 и должен совпадать с исходным), типы `OnboardingInput`/`CredentialsInput`/`OnboardingField`/`CredentialsField`;
  - `lib/profile/onboarding-store.ts`: `loadOnboarding`, `saveOnboarding`, типы `OnboardingView`, `SaveOnboardingResult`;
  - `lib/profile/display.ts`: `NICKNAME_MIN=3`, `NICKNAME_MAX=20`, `normalizeNickname`, `nicknameError`, `fallbackCode`, `displayName`, `avatarLetters`, зарезервированный набор `RESERVED`;
  - `lib/profile/nickname.ts`: `setNickname`, `resetNickname`, пауза `CHANGE_PAUSE_MS = 7 * 24 * 60 * 60 * 1000`;
  - `lib/profile/avatar.ts`: `AVATAR_MAX_BYTES = 5 * 1024 * 1024`, `AVATAR_SIZE = 256`, `AVATAR_ERRORS`, `avatarsDir`, `avatarFile`, `processAvatar`, `deleteAvatarFiles`;
  - `lib/profile/faculty.ts`: `FACULTIES`-зависимые `NO_FACULTY`, `FACULTY_OPTIONS`, `parseFacultyFilter`, `facultyMatches` (чистый модуль для фильтров списков; даётся тикетам 11+);
  - `lib/auth/actor.ts`: `loadUser`/`CurrentUser` (05/06), `displayName` для имён (не путать с `lib/profile/display.ts`);
  - `lib/auth/password.ts` (`hashPassword`), `lib/auth/login.ts` (`loginProblem`, `normalizeLogin`), `lib/auth/password-rules.ts` (`passwordProblem`), `lib/auth/email.ts` (`normalizeEmail`);
  - `lib/applications/form.ts`: `formatValue` (владелец — тикет 10; знакомство использует собственную нормализацию телефона в `onboarding.py`, чтобы не зависеть от 10);
  - `lib/notifications/categories.ts` и `lib/notifications/inbox.ts`: `CATEGORIES`, `EXTERNAL_CHANNELS`, `channelEnabled`, `readPreferences`, `setPreference`, `PreferenceRow` (владелец сервиса — тикет 21; 08 предоставляет HTTP-маршруты);
  - `lib/applications/review.ts`: `reviewSummary` (владелец — тикет 11; 08 не зависит от 11 и для `/api/staff/me` читает оценки по моделям из 02);
  - `lib/uploads.ts`: `uploadsDir` (раскладка `UPLOADS_DIR/avatars`).
- Таблицы и enum:
  - `users`: `firstName`, `lastName`, `middleName`, `course`, `faculty`, `studentId`, `phone`, `onboardedAt`, `login`, `email`, `passwordHash`, `passwordSetAt`, `tempPasswordHash`, `tempPasswordExpiresAt`, `mustChangePassword`, `nickname`, `nicknameNorm`, `nicknameChangedAt`, `avatarKey`, `seq`, `status`, `isOwner`, `telegramId`, `telegramUsername`, `createdAt`;
  - `applications` (чтение/синхронизация черновика текущего сезона: `lastName`, `firstName`, `middleName`, `studentId`, `status`, `seasonId`), `seasons` (`isCurrent`);
  - `notification_preferences` (`id`, `userId`, `channel`, `category`, `enabled`; уникальность `[userId, channel, category]`);
  - `push_subscriptions` (только `count` по `userId`);
  - `roles`, `user_roles` (права, `isStaff`, роли в `/api/staff/me`);
  - `reviews`, `criteria`, `slot_interviewers` (только чтение для `/api/staff/me`);
  - `audit_logs`;
  - enum `NotificationChannel` (`TELEGRAM`, `PUSH` в API; `INAPP` существует, но в prefs не используется), `NotificationCategory` (`SELECTION`, `MESSAGES`, `REVIEW`, `SYSTEM`), `UserStatus`.
- Страницы и компоненты (контракт; вёрстка — 28/29):
  - `app/pages/cabinet/welcome.vue`, `app/pages/cabinet/profile.vue`, `app/pages/cabinet/settings.vue`, `app/pages/staff/me.vue`;
  - `app/components/app/Header.vue` (аватар/имя из `useSession`, ссылка в профиль/мой кабинет), `app/components/game/Board.vue`/`ShaTest.vue` (используют `avatarLetters`/`testNextAction`), `app/pages/staff/dashboards.vue`/`people.vue` (аватары/имена);
  - `app/composables/useAction.ts`, `app/composables/useSession.ts`, `app/composables/usePush.ts` (пуши — 22/27), `app/utils/moscow.ts` (даты в `/staff/me`).
- Бот / worker / скрипты:
  - бот: `/start`/`/password`/привязка — 06/07; собственных команд у 08 нет;
  - worker: не относится (уведомления и их доставка — тикет 21; 08 только читает/пишет настройки);
  - скрипты: `scripts/apply-portrait.ts` (перенос портрета, использует участников/критерии — тикет 03); `scripts/demo-reset.ts`/`make-stickers.ts` — тикеты 03/27; собственных скриптов у 08 нет.
- Существующие тесты:
  - `lib/profile/display.test.ts`, `lib/profile/faculty.test.ts`, `lib/profile/onboarding.test.ts`, `lib/profile/onboarding-store.test.ts`, `lib/profile/profile.test.ts`;
  - `lib/auth/actor.test.ts` (нужны `needsProfile`/`isStaff`), `lib/auth/password.test.ts` (совместимость при выдаче пароля в знакомстве), `lib/auth/login.test.ts`, `lib/auth/password-rules.test.ts`;
  - API-тестов на перечисленные маршруты в исходнике нет; контрактные тесты создаются в этом тикете.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**`GET /api/cabinet/onboarding`**
- `requireUser` (нет сессии → 401 в формате h3 «Нужно войти.»; заблокированный не имеет сессии).
- Возвращает HTTP 200 плоский объект `OnboardingView`:
  ```
  {
    lastName, firstName, middleName, course, faculty, studentId, phone,   // string, пустая строка если null
    done: boolean,                 // onboardedAt !== null
    needsCredentials: boolean,     // passwordHash === null
    login, email                   // string, пустая строка если null
  }
  ```
- Заполнение: поля пользователя; для `applications` текущего сезона (`season.isCurrent = true`) при отсутствии значения у пользователя берутся `application.lastName`, `firstName`, `middleName`, `studentId` (у пользователя приоритет; `??` для nullable). Остальные поля только из `users`. `login`/`email` не маскируются (свои данные). Аудит не пишется.

**`POST /api/cabinet/onboarding`**
- `requireSignedIn` (любой вошедший; `mustChangePassword` не блокирует, но `needsProfile` не требуется — это и есть знакомство). Ошибка входа — 403 `{ok:false,message:"Нужно войти."}`.
- Тело (все поля имеют `.default("")`; отсутствие поля равно пустой строке):
  - `lastName: string.max(60)`, `firstName: string.max(60)`, `middleName: string.max(60)`;
  - `course: string.max(4)`, `faculty: string.max(20)`;
  - `studentId: string.max(30)`, `phone: string.max(30)`;
  - `login: string.max(64)`, `email: string.max(160)`, `password: string.max(256)`, `repeat: string.max(256)`.
  Сообщения превышения длины — стандартные сообщения zod (зафиксировать контрактным тестом); бизнес-проверки — ниже.
- `saveOnboarding(userId, profile, credentials)`:
  1. Прочитать `users` (`onboardedAt`, `passwordHash`); если пользователя нет — ошибка (пользователь сессии гарантирован).
  2. `checkOnboarding(profile)` — проверки по порядку и сообщения:
     - ФИО: `trim().replace(/\s+/g, " ")`; пустые фамилия/имя → `Укажите фамилию.` / `Укажите имя.`; отчество необязательно (пустое → `null`); формат `^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё' -]{0,59}$` (после trim/схлопывания пробелов) → `Фамилия — только буквы, пробел и дефис.` / `Имя — только буквы, пробел и дефис.` / `Отчество — только буквы, пробел и дефис.` (первая буква названия поля заглавная);
     - `course` строго из `["1","2"]` → `Выберите курс.`;
     - `faculty` строго из `["МЭО","СНиМК","ВШУ","НАБ","ИТиАБД","ФЭБ","ЮФ","ФФ"]` → `Выберите факультет.`;
     - `studentId`: пусто → `Укажите номер студенческого билета.`; `formatValue("DIGITS", studentId)` (удаление пробелов, только цифры) при ошибке → `Номер студенческого — только цифры.`; сохраняется без пробелов;
     - `phone`: пусто → `Укажите телефон — по нему свяжемся, если не ответите в Telegram.`; `formatValue("PHONE", phone)` (10 цифр после +7; 8/7 в начале допускаются) при ошибке → `Номер телефона — 10 цифр после +7, например +7 999 123-45-67.`; сохраняется в формате `+7 (XXX) XXX-XX-XX`.
     `checkOnboarding` возвращает `{ok:true, value:{lastName,firstName,middleName|null,course,faculty,studentId,phone}}` или `{ok:false, problems:[{field,message}]}` (порядок проблем: фамилия, имя, отчество, курс, факультет, студентческий, телефон).
  3. `needsCredentials = before.passwordHash === null`. Если `true` — `checkCredentials(credentials ?? {login:"",email:"",password:"",repeat:""})`; иначе присланные `login/email/password/repeat` игнорируются (не проверяются и не меняются).
     - `checkCredentials`: `login = normalizeLogin(login)` (trim+lowercase), `email = email.trim().toLowerCase()`; проверки:
       - `loginProblem(login)`: пусто `Придумайте логин.`; `<3` `Логин — от 3 знаков.`; `>32` `Логин — до 32 знаков.`; не начинается с латинской буквы `Логин начинается с латинской буквы.`; не `^[a-z][a-z0-9_.]*$` → `В логине — только латиница, цифры, «_» и «.»`; `/[._]{2}|[._]$/` → `«_» и «.» не ставятся подряд и в конце.`;
       - email: пусто `Укажите почту — на неё можно будет войти вместо логина.`; не `^[^\s@]+@[^\s@]+\.[^\s@]{2,}$` или длина `>120` → `Почта указана неверно: нужен адрес вида name@mail.ru.`;
       - `passwordProblem(password, {email})` (правила тикета 06: 8–128, NFKC, не пробелы, не `OBVIOUS`, не 1–2 разных знака, не включает локальную часть почты от 3 знаков);
       - если `login` и `password.toLowerCase().includes(login)` → `Пароль повторяет логин — его угадают с первой попытки.` (только если `passwordProblem` не вернул ошибку);
       - если `password` непустой и `repeat !== password` → `Пароли не совпадают.` (если `password` пуст, ошибка повтора не добавляется — её даст `passwordProblem`).
       Возвращает `{ok:true, value:{login,email,password}}` либо `problems` с полями `login`, `email`, `password`, `repeat` в этом порядке.
     - Если `checkCredentials` успешен: проверить занятость: `users.login = creds.login AND id <> userId` → проблема `{field:"login", message:"Такой логин уже занят — придумайте другой."}`; `users.email = creds.email AND id <> userId` → `{field:"email", message:"Эта почта уже привязана к другому аккаунту. Укажите другую или напишите организаторам."}`. Если обе заняты — обе проблемы (в порядке login, email). Если ни одной — вычислить `hashPassword(password)`.
  4. Если `!checkOnboarding.ok` или есть проблемы — вернуть `{ok:false, problems}` (объединённый список: сначала проблемы профиля, затем credentials; при занятости — проблемы занятости; хеш не считается при проблемах). Маршрут возвращает HTTP 200 `{ok:false, message: problems[0].message, problems}`.
  5. Иначе обновить `users`: все поля `checked.value` (`lastName`, `firstName`, `middleName`, `course`, `faculty`, `studentId`, `phone`), `onboardedAt = before.onboardedAt ?? now`; если были новые credentials — дополнительно `login`, `email`, `passwordHash`, `passwordSetAt = now` (temp-пароль не трогается). При `IntegrityError`/P2002 на уникальности `login` или `email` (гонка двух людей) → `{ok:false, problems:[{field:"login", message:"Такой логин или почта уже заняты — попробуйте другие."}]}`; прочие ошибки пробрасываются.
  6. Обновить черновики анкеты: `UPDATE applications SET lastName=..., firstName=..., middleName=..., studentId=... WHERE userId=:uid AND status='DRAFT'` для текущего сезона (`season.isCurrent = true`). Выполняется и при повторном прохождении знакомства. В исходнике отдельно от обновления пользователя (см. раздел 9).
- Успех маршрута: `audit` `profile.onboarding` (`actorId=user.id`, `entityType="user"`, `entityId=user.id`, `ip`, `userAgent`); HTTP 200 `{ok:true, message:"Готово, добро пожаловать!"}`.
- Повторное прохождение: `onboardedAt` не сдвигается; если пароль уже есть, `needsCredentials=false` и credentials не требуются/не меняются; поля профиля обновляются.

**`GET /api/cabinet/profile`**
- `requireUser`; выбрать `users` (`nickname`, `seq`, `avatarKey`, `nicknameChangedAt`); если записи нет → 401 `"Нужно войти."` (createError).
- Ответ HTTP 200:
  ```
  {
    nickname: string | null,
    avatar: string | null,        // avatarKey ? "/api/avatars/<avatarKey>" : null
    displayName: string,          // displayName({nickname, seq}) из lib/profile/display
    nicknameChangedAt: string | null   // ISO дата
  }
  ```
- `displayName`: если `nickname` непустой — он; иначе `"Игрок " + fallbackCode(seq)`. `fallbackCode(seq)`: алфавит `0123456789ABCDEFGHJKMNPQRSTVWXYZ`, `hash = (Math.imul(seq, 2654435761) ^ 0x9e3779b9) >>> 0`, 4 итерации: символ `alphabet[hash % 32]`, `hash = floor(hash / 32)`; вернуть 4 символа. Важно воспроизвести 32-битную арифметику (`imul`, `>>> 0`) и порядок символов.
- `avatarLetters(name)`: первые два символа `trim` (по код-поинтам, не байтам), верхний регистр.

**`POST /api/cabinet/profile/nickname`**
- `requireSignedIn`; тело `{ nickname: string.max(40) }`; ошибка валидации — 200 `{ok:false,message}`.
- `setNickname(userId, nickname, now)`:
  1. `nicknameError(nickname)` по `trim`:
     - пусто → `Придумайте ник.`;
     - длина (по код-поинтам) `<3` или `>20` → `Ник — от 3 до 20 символов.`;
     - не `^[A-Za-zА-Яа-яЁё0-9_]+$` → `Только буквы, цифры и подчёркивание.`;
     - входит в `RESERVED` без учёта регистра: `admin`, `админ`, `администратор`, `организатор`, `организаторы`, `master`, `support`, `поддержка`, `sha`, `ша`, `moderator`, `модератор` → `Этот ник занят организаторами.`.
  2. Прочитать пользователя (`nicknameNorm`, `nicknameChangedAt`); нет пользователя → `{ok:false, message:"Войдите заново."}`.
  3. `norm = normalizeNickname(trimmed)` (trim+lowercase). Если `nicknameNorm === norm` → `{ok:true}` без обновления и без проверки паузы (идемпотентно, `nickname` может отличаться регистром при том же norm — запись не меняется).
  4. Если `nicknameChangedAt` есть и `now - nicknameChangedAt < 7 дней` → `{ok:false, message:"Ник можно менять раз в 7 дней."}`.
  5. Если `users.nicknameNorm = norm` занят другим `id !== userId` → `{ok:false, message:"Этот ник уже занят."}`.
  6. Обновить `users`: `nickname = trimmed`, `nicknameNorm = norm`, `nicknameChangedAt = now`; вернуть `{ok:true}`.
- Маршрут возвращает результат `setNickname` как есть (HTTP 200, `{ok:true}` или `{ok:false,message}`). Аудит не пишется (меняет кандидат).
- `resetNickname(userId)` (сервис для тикета 23): нет пользователя → `{ok:false, message:"Человек не найден."}`; нет ника → `{ok:false, message:"Ника и так нет."}`; иначе обнулить `nickname`, `nicknameNorm`, `nicknameChangedAt` → `{ok:true}`. Маршрут `POST /api/admin/people/reset-nick` принадлежит 23, пишет аудит `profile.reset_nick`.

**`POST /api/cabinet/profile/avatar`** (multipart, без `defineAction`)
- Аутентификация: `requireSignedIn(event).catch(() => null)`; если пользователь не получен → HTTP 403 `{ok:false, message:"Нужно войти."}` (именно 403, не 401).
- Проверка `Content-Length`: если заголовок задан и `Number > AVATAR_MAX_BYTES + 64*1024` (5 МБ + 64 КБ) → HTTP 200 `{ok:false, message:"Фото больше 5 МБ — выберите поменьше."}` без чтения файла.
- Прочитать multipart (`readMultipartFormData`); найти часть с `name === "file"` и `data.length > 0`; иначе → HTTP 200 `{ok:false, message:"Выберите фото."}`.
- `processAvatar(data)`:
  - если `data.length > 5*1024*1024` → `{ok:false, message:"Фото больше 5 МБ — выберите поменьше."}`;
  - декодировать изображение через Pillow (аналог sharp с `limitInputPixels: 50_000_000`, авто-поворот по EXIF `rotate()`), обрезать/масштабировать в квадрат 256×256 (`fit: cover`), сохранить WebP quality 82, без метаданных; при любой ошибке декодирования/обработки → `{ok:false, message:"Это не фото. Подойдут JPEG, PNG или WebP."}`;
  - ключ: 16 случайных байт в hex (32 символа `[0-9a-f]`); создать каталог `UPLOADS_DIR/avatars` (`mkdir -p`); записать файл `<key>.webp`.
- Обновить `users.avatarKey = storageKey`; если ранее был `avatarKey` — удалить старый файл `avatarsDir()/<old>.webp` (`rm -f`, ошибки удаления не валят запрос). Аудит не пишется.
- Успех: HTTP 200 `{ok:true, avatar:"/api/avatars/<storageKey>"}`.
- Важно: и старый, и новый файл могут существовать до удаления; при ошибке записи файла БД не меняется; при ошибке обновления БД файл может остаться — см. риски/открытые вопросы.

**`POST /api/cabinet/profile/avatar-delete`**
- `requireSignedIn`; тело `{}` (zod).
- Прочитать `avatarKey`; если пуст → HTTP 200 `{ok:true}` без изменений/удаления.
- Иначе `UPDATE users SET avatarKey = NULL`, затем удалить файл `<key>.webp`; HTTP 200 `{ok:true}`. Аудит не пишется. Идемпотентно.

**`GET /api/avatars/[key]`** (тикет 24, контракт для совместимости)
- Ключ должен соответствовать `^[0-9a-f]{32}$`, иначе 404 `"Нет такой аватарки."`; должен существовать пользователь с `avatarKey = key`, иначе 404; файл читается из `UPLOADS_DIR/avatars/<key>.webp`; заголовки `Content-Type: image/webp`, `Cache-Control: public, max-age=31536000, immutable`; при ошибке чтения — 404. В 08 не реализуется, но ключ/путь/URL должны совпадать.

**`GET /api/notifications/preferences`**
- `requireUser`.
- `devices = COUNT(push_subscriptions WHERE userId = user.id)`.
- `rows = readPreferences(user.id, user.isStaff)` (сервис тикета 21):
  - массив по категориям `Object.keys(CATEGORIES)` в порядке `SELECTION`, `MESSAGES`, `REVIEW`, `SYSTEM`, исключая `staffOnly`-категории для не-организатора (`REVIEW` только для `isStaff`);
  - элемент: `{ category, label, description, channels: { TELEGRAM: boolean, PUSH: boolean } }`; значения — из `notification_preferences` по `(userId, channel, category)`, при отсутствии записи — `CATEGORIES[category].defaults[channel]` (`SELECTION`/`MESSAGES`/`SYSTEM`: оба `true`; `REVIEW`: оба `false`). Тексты: `SELECTION` — «Отбор»/«Открытие этапов, дедлайны и результаты»; `MESSAGES` — «Сообщения»/«Ответы организаторов и новые сообщения»; `REVIEW` — «Анкеты на проверку»/«Вам назначили анкету»; `SYSTEM` — «Важное»/«Объявления организаторов».
- Ответ HTTP 200:
  ```
  {
    rows: PreferenceRow[],
    telegram: { linked: boolean, username: string | null },   // linked = hasTelegram (telegramId !== null), username = telegramUsername
    pushDevices: number
  }
  ```

**`POST /api/notifications/preferences`**
- `requireSignedIn`.
- Тело: `{ channel: "TELEGRAM" | "PUSH", category: "SELECTION" | "MESSAGES" | "REVIEW" | "SYSTEM", enabled: boolean }`; enum-ошибки — 200 `{ok:false,message}` zod.
- `setPreference(userId, channel, category, enabled)`: upsert `notification_preferences` по уникальному `(userId, channel, category)` (`enabled`), создавая/обновляя запись; возвращает HTTP 200 `{ok:true}`. Аудит не пишется. Ограничения «нельзя включить staffOnly REVIEW кандидату» в сервисе нет — кандидат может записать строку, но `readPreferences` не покажет её (и доставка `notify` использует категории/настройки — 21; проверить, что лишняя запись не влияет на `REVIEW` для кандидата).

**`GET /api/staff/me`**
- `requireUser`; если `!user.isStaff` → ошибка 403 `"Кабинет только для организаторов."` (createError в GET, формат h3; зафиксировать контрактным тестом).
- `season = currentSeason()` (может быть `null`).
- Запросы: пользователь (`firstName`, `lastName`, `email`, `login`, `telegramUsername`, `telegramId`, `passwordSetAt`, `isOwner`, `createdAt`, роли `name`, `color`); назначения мастера на APPLICATION/HOMEWORK/ASSESSMENT/INTERVIEW в текущем сезоне (`reviews` где `reviewerId = me.id`, `application.seasonId = season.id`, с баллами `criterionId, score`); критерии сезона (`id`, `stageKind`, `maxScore`); число собеседований впереди: `COUNT(slot_interviewers WHERE userId = me.id AND slot.startsAt > now)` (без фильтра `archivedAt`).
- `work`: для этапов в порядке `["APPLICATION","HOMEWORK","ASSESSMENT","INTERVIEW"]`:
  - `mine` — оценки этого этапа; `stageCriteria` — критерии этапа;
  - `assigned = mine.length`;
  - `done = количество mine, у которых reviewSummary(stageCriteria, review.scores).status === "done"`;
    правило `reviewSummary`: `max = sum(criteria.maxScore)`, учитываются баллы только по известным критериям этапа; если учитываемых баллов 0 → `status:"new"`, `total:null`; иначе `total = sum(scores)`, `done`, если по каждому критерию этапа есть балл, иначе `progress`; `max` всегда сумма максимумов (в т.ч. при `new`);
  - в ответ включаются только этапы с `assigned > 0`.
- Ответ HTTP 200:
  ```
  {
    firstName, lastName, email, login,
    telegram: { linked: telegramId !== null, username: telegramUsername },
    passwordSetAt: ISO | null,
    isOwner: boolean,
    since: ISO (createdAt),
    roles: [{ name, color }],
    work: [{ stage, assigned, done }],
    interviews: number
  }
  ```

**`POST /api/staff/me/profile`**
- `requireSignedIn`; тело `{ firstName: string.max(60), lastName: string.max(60) }`.
- Если `!user.isStaff` → HTTP 200 `{ok:false, message:"Это для организаторов."}` (не 403).
- `firstName`/`lastName`: trim, схлопывание пробелов; пустые → `{ok:false, message:"Укажите имя и фамилию."}`; не соответствуют `^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё' -]{0,59}$` → `{ok:false, message:"Имя и фамилия — только буквы, пробел и дефис."}`.
- Обновить `users.firstName`, `users.lastName`; аудит `staff.profile` (`actorId=user.id`, `entityType="user"`, `entityId=user.id`, `meta:{firstName,lastName}`, `ip`, `userAgent`); ответ HTTP 200 `{ok:true, message:"Сохранено."}`.

### 3.2 Выход и ошибки

- `defineAction`-маршруты (`onboarding POST`, `nickname`, `avatar-delete`, `preferences POST`, `staff/me/profile`): валидация → HTTP 200 `{ok:false,message}`; `ForbiddenError` → 403 `{ok:false,message}`; непредвиденная ошибка → 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}`.
- `GET`-маршруты (`onboarding`, `profile`, `preferences`, `staff/me`): `requireUser` → 401/403 в формате h3/Nuxt (зафиксировать в контрактном тесте; сообщение `"Нужно войти."` для 401, `"Кабинет только для организаторов."` для `/api/staff/me`); ответы 200.
- `avatar` multipart: ошибки всегда HTTP 200 `{ok:false,message}` (включая неавторизованного — исключение: HTTP 403 `{ok:false,message:"Нужно войти."}`), без `defineAction`; тело multipart ограничивать по размеру согласно `Content-Length` и лимиту запроса из 04.
- `onboarding POST` при проблемах возвращает `message` = сообщение первой проблемы и полный `problems`; в отличие от `password-change` нет поля `field` верхнего уровня.
- Даты в JSON (`nicknameChangedAt`, `passwordSetAt`, `since`) — ISO-8601 UTC со миллисекундами (как Nuxt/JS; сериализация тикета 04); `null` для отсутствующих.

### 3.3 Права и условия доступа

- `onboarding GET/POST`: `requireUser`/`requireSignedIn` — любой вошедший, включая кандидата без знакомства, организатора и пользователя с `mustChangePassword=true`. Заблокированный не имеет сессии (05). Повторное прохождение доступно всегда; чужие данные не отдаются (только `user.id`).
- `profile GET`, `nickname POST`, `avatar POST`, `avatar-delete POST`: `requireUser`/`requireSignedIn` — только свои данные (по `user.id`), без права администратора; `mustChangePassword` не блокирует (это не `requirePermission`/`requireProfile`).
- `notifications/preferences`: `requireUser`/`requireSignedIn` — только свои настройки; `REVIEW` показывается только `isStaff` (владелец или есть хотя бы одно право).
- `staff/me`: `requireUser` + проверка `isStaff` (владелец или любое право) → иначе 403.
- `staff/me/profile`: `requireSignedIn` + проверка `isStaff` внутри обработчика (не `requirePermission`); кандидат получает 200 `{ok:false,message:"Это для организаторов."}`.
- `onboarding` не требует `requireProfile` (иначе кандидат не смог бы пройти знакомство); `needsProfile` считается в `loadUser` (05) как `!(isOwner || permissions.length > 0) && onboardedAt === null`. После успешного знакомства `needsProfile` становится `false`; у организатора/владельца `needsProfile` всегда `false`.
- Ник: чужой ник занять нельзя (`nicknameNorm` уникален без учёта регистра); пауза 7 дней действует только на смену на другой ник; повторная отправка того же ника — `{ok:true}` без изменения `nicknameChangedAt`; сброс ника организатором — тикет 23, снимает паузу (`nicknameChangedAt = null`).
- Аватарка: только свой файл; ключ генерируется сервером; загрузка доступна и кандидату, и организатору (страница `/staff/me` использует тот же маршрут `/api/cabinet/profile/avatar`), и пользователю с `mustChangePassword`. Публичная раздача `/api/avatars/{key}` — без авторизации (тикет 24), только по существующему ключу.
- Настройки уведомлений: чужой `userId` не принимается (всегда из сессии); `INAPP` отключить нельзя (в API только `TELEGRAM`/`PUSH`).

### 3.4 Побочные эффекты и аудит

- `onboarding POST` успех: обновление `users` (профиль, `onboardedAt` при первом прохождении, при необходимости `login`, `email`, `passwordHash`, `passwordSetAt`), обновление `applications` (DRAFT текущего сезона — ФИО и студбилет), аудит `audit_logs`:
  - `action: "profile.onboarding"`, `actorId: user.id`, `entityType: "user"`, `entityId: user.id`, `meta` отсутствует, `ip`, `userAgent`.
- `nickname POST` успех: обновление `users.nickname`, `nicknameNorm`, `nicknameChangedAt`; аудит не пишется.
- `avatar POST` успех: запись файла `UPLOADS_DIR/avatars/<key>.webp`, обновление `users.avatarKey`, удаление старого файла (если был); аудит не пишется.
- `avatar-delete POST`: `users.avatarKey = null`, удаление файла; аудит не пишется (при отсутствии ключа — ничего).
- `preferences POST`: upsert `notification_preferences`; аудит не пишется; очередь доставок не меняется (доставки уже созданных уведомлений не пересчитываются; на будущие — влияет при `notify` в 21).
- `staff/me/profile POST`: обновление `users.firstName/lastName`; аудит `action:"staff.profile"`, `actorId`, `entityType:"user"`, `entityId`, `meta:{firstName,lastName}`, `ip`, `userAgent`.
- GET-маршруты: только чтение; запись в БД/аудит/уведомления отсутствуют.
- `resetNickname` (сервис 23): обновление `users` (три поля в null); аудит пишет вызывающий маршрут 23 (`profile.reset_nick`).

## 4. Входит в объём

1. Доменные модули профиля: правила знакомства и credentials, загрузка/сохранение знакомства, ник/отображаемое имя/`avatarLetters`, обработка и удаление аватарки, `faculty.ts` (чистый фильтр), `resetNickname`.
2. Маршруты `onboarding GET/POST`, `profile GET`, `nickname`, `avatar` (multipart), `avatar-delete`, `notifications/preferences GET/POST`, `staff/me GET`, `staff/me/profile POST`.
3. Интеграция с паролями/логином/почтой/аудитом/сессиями из 05/06 и с сервисом предпочтений/категорий из 21 (в 08 — HTTP-слой и проверка контракта).
4. Синхронизация ФИО/студбилета с черновиком анкеты и правила подстановки в анкету из знакомства (контракт `suggestAnswers` реализуется и проверяется в тикете 10, который зависит от 08).
5. Совместимость файлов аватарок (`UPLOADS_DIR/avatars/<32hex>.webp`), ключей и URL `/api/avatars/<key>` (раздача — 24).
6. Аудит `profile.onboarding`, `staff.profile`; тесты модульные, интеграционные, контрактные, гонки.

## 5. Не входит в объём

- Telegram-вход, привязка Telegram и `POST /api/telegram/link` — тикет 07 (08 только отображает `telegram.linked/username` и показывает `hasTelegram` из сессии).
- Раздача файла `GET /api/avatars/[key]` и медиа/загрузки вообще — тикет 24; 08 создаёт/удаляет файлы и формирует URL.
- Уведомления: `notify()`, категории, очередь доставок, `GET /api/notifications`, `POST /api/notifications/read`, `POST /api/notifications/arrival` — тикет 21; push-подписки `POST /api/push/subscribe|unsubscribe` — тикет 22. 08 реализует только `GET/POST /api/notifications/preferences` поверх сервиса 21.
- «Знакомство» как вёрстка `/cabinet/welcome`, профиль `/cabinet/profile`, настройки `/cabinet/settings`, `/staff/me` — тикеты 28/29 (здесь только серверные контракты и требования UI).
- Сброс чужого ника (`POST /api/admin/people/reset-nick`) — тикет 23; 08 даёт `resetNickname`.
- Изменение пароля/выход/вход по паролю — тикет 06; знакомство вызывает `hashPassword`/правила из 06.
- Загрузка других файлов (PDF ДЗ, фото сайта) — тикеты 10/24; импорт аватарки из Telegram не делается (решение владельца, зафиксировано в исходнике).
- Синхронизация `suggestAnswers` в анкете и подстановка ответов при отправке — тикет 10 (08 даёт профиль, из которого она берёт данные).
- Скрипты `apply-portrait`, `demo-reset`, генерация стикеров — тикеты 03/27.

## 6. Зависимости

- Требует:
  - **01** — каркас репозитория/запуск тестов/CLI;
  - **02** — модели `users`, `applications`, `seasons`, `notification_preferences`, `push_subscriptions`, `roles`, `user_roles`, `reviews`, `criteria`, `slot_interviewers`, `audit_logs`, enum `NotificationChannel`/`NotificationCategory`/`UserStatus`; последовательность `users.seq` (из baseline/DML 03);
  - **03** — воспроизведение DML миграции `20261006010528_profile_nicknames` (нумерация `seq` и sequence `users_seq_seq`), пользователи сида;
  - **04** — конфигурация (`UPLOADS_DIR`, `APP_URL`), Unit of Work, `defineAction`, ошибки, сериализация дат, request meta, обработка multipart/лимитов;
  - **05** — `loadUser`/`CurrentUser` (`needsProfile`, `isStaff`, `hasTelegram`, `telegramUsername`, `avatar`), сессии, `requireUser`/`requireSignedIn`/`requirePermission`, `can()`, Origin, аудит;
  - **06** — `hashPassword`, `passwordProblem`, `loginProblem`/`normalizeLogin`, `normalizeEmail`, контракт `sessions`/`startSession`;
  - **09** — `currentSeason()` (для `GET /api/staff/me`); 09 от 08 не зависит;
  - **21** — `CATEGORIES`/`EXTERNAL_CHANNELS`/`channelEnabled`/`readPreferences`/`setPreference` для маршрутов preferences и `/api/staff/me`/уведомлений; 21 не должен зависеть от 08 (читает модели напрямую).
- Даёт другим тикетам:
  - **10** — получает от 08 формат профиля (`course`, `faculty`, `phone`, `lastName`, `firstName`, `middleName`, `studentId`); `formatValue` и `suggestAnswers` реализуются в 10;
  - **11** — получает `lib/profile/faculty.ts` (`parseFacultyFilter`, `facultyMatches`, `FACULTY_OPTIONS`, `NO_FACULTY`) и контракт `resetNickname`;
  - **21** — сервис настроек уведомлений реализует 21; 08 даёт HTTP-маршруты и проверяет контракт; 21 использует `NotificationPreference` и `CATEGORIES`;
  - **23** — получает `resetNickname` и контракт настроек/профиля; админский `reset-nick` пишет аудит;
  - **24** — раскладка файлов `UPLOADS_DIR/avatars/<32hex>.webp` и ключ/URL `/api/avatars/<key>` для раздачи;
  - **28** — контракты страниц `/cabinet/welcome`, `/cabinet/profile`, `/cabinet/settings`;
  - **29** — контракты `/staff/me`, загрузка аватарки/имя организатора;
  - **25** — `displayName`/`avatarLetters` для рейтинга игр;
  - **30** — контрактные тесты профиля/настроек и совместимость файлов.
- Циклов нет: 08 зависит от 01,02,03,04,05,06,09,21; тикеты 10, 11, 23, 24, 28, 29 зависят от 08, но не наоборот. `formatValue`/`suggestAnswers`/`reviewSummary` принадлежат 10/11 и не импортируются в 08.

## 7. Пошаговый план реализации

Пути — предлагаемая раскладка `app/` (см. 01/04); имена модулей сохранить.

1. `app/domain/profile/onboarding.py` — `COURSES`, `FACULTIES`, `check_onboarding`, `check_credentials` (без `suggest_answers`; `suggest_answers` — в `app/domain/applications/prefill.py` тикета 10), точные сообщения и порядок проблем; использовать `format_value` из `app/domain/applications/form.py` (10) и `password_problem`/`login_problem`/`normalize_login` из 06.
2. `app/domain/profile/onboarding_store.py` — `load_onboarding(user_id)` (запрос `users` + `applications` текущего сезона), `save_onboarding(user_id, input, credentials=None)`:
   - прочитать `onboardedAt`, `passwordHash`;
   - выполнить проверки, занять логин/почту запросами `SELECT id FROM users WHERE (login=:login OR email=:email) AND id <> :uid` (два отдельных запроса, как в исходнике, чтобы получить обе проблемы);
   - хешировать пароль только если credentials валидны и свободны;
   - `UPDATE users ...` с обработкой `IntegrityError` (P2002) → проблема field `login`; `onboarded_at = COALESCE(onboarded_at, now)`;
   - `UPDATE applications SET lastName=:ln, firstName=:fn, middleName=:mn, studentId=:sid WHERE userId=:uid AND status='DRAFT' AND seasonId=(SELECT id FROM seasons WHERE "isCurrent" LIMIT 1)`; (если текущего сезона нет — 0 строк, без ошибки);
   - вернуть `{ok:true}` / `{ok:false, problems}`; при необходимости обернуть `users`+`applications` в одну транзакцию (наблюдаемый результат тот же; см. 9).
3. `app/domain/profile/display.py` — `NICKNAME_MIN/MAX`, `RESERVED`, `normalize_nickname`, `nickname_error`, `fallback_code(seq)` с 32-битной арифметикой (`((seq * 2654435761) & 0xFFFFFFFF) ^ 0x9e3779b9`; учесть signed/unsigned как в JS `Math.imul(seq, 2654435761) ^ 0x9e3779b9 >>> 0`: `imul` даёт signed 32-bit, XOR с 0x9e3779b9 (signed -1640531527) и `>>>0` — проверить на тестовых значениях 1, 2, 7, 100, 5000 и на `displayName` из `display.test.ts`), `display_name(nickname, seq)`, `avatar_letters(name)`.
4. `app/domain/profile/nickname.py` — `set_nickname(user_id, nickname, now=None)`, `reset_nickname(user_id)`; проверить уникальность `nicknameNorm` запросом и обработать `IntegrityError` на случай гонки (в исходнике не обрабатывается — в Python вернуть `{ok:false, message:"Этот ник уже занят."}` либо 500? См. открытые вопросы; по умолчанию сохранить обработку уникальности как понятную ошибку после согласования, зафиксировать тестом).
5. `app/domain/profile/avatar.py` — `AVATAR_MAX_BYTES`, `AVATAR_SIZE`, `AVATAR_ERRORS`, `avatars_dir`, `avatar_file` (путь `UPLOADS_DIR/avatars/<key>.webp`), `process_avatar(data)` на Pillow:
   - проверка размера; `Image.open` + `ImageOps.exif_transpose`, `limit`/проверка `width*height <= 50_000_000`; конвертация в RGB/RGBA с учётом прозрачности (WebP поддерживает альфа; sharp сохраняет как в исходнике — проверить на PNG с альфой: Pillow `convert("RGBA")` и сохранить webp quality=82; сверить размер/формат/визуально), `ImageOps.fit(..., (256,256), method=LANCZOS)`; сохранить без EXIF (`exif=b""`/не передавать);
   - ключ `secrets.token_hex(16)` (32 hex), mkdir `UPLOADS_DIR/avatars` recursive, запись атомарно (temp+rename или запись после успешной обработки);
   - `delete_avatar_files(key)` — удалить файл, игнорируя отсутствие.
6. `app/domain/profile/faculty.py` — перенос `NO_FACULTY`, `FACULTY_OPTIONS`, `parseFacultyFilter`, `facultyMatches`.
7. `app/api/schemas/profile.py` — Pydantic-схемы с `.default("")` и русскими сообщениями zod там, где они важны; маппинг ошибок валидации в 200 `{ok:false,message}` для действий.
8. `app/api/routers/cabinet_profile.py`:
   - `GET /api/cabinet/onboarding` (`require_user`), `POST /api/cabinet/onboarding` (`require_signed_in`, `define_action`, `audit`);
   - `GET /api/cabinet/profile` (`require_user`), `POST /api/cabinet/profile/nickname` (`require_signed_in`, `define_action`);
   - `POST /api/cabinet/profile/avatar` — отдельный обработчик multipart (не `define_action`), проверка Content-Length и части `file`, `process_avatar`, обновление `avatarKey`, удаление старого файла, ответы 403/200; `POST /api/cabinet/profile/avatar-delete`.
9. Маршруты `GET/POST /api/notifications/preferences` реализуются в тикете 21 (`read_preferences`/`set_preference`, `devices = COUNT(push_subscriptions)`); 08 только фиксирует их контракт 3.1 и требования экрана.
10. Маршруты `GET /api/staff/me` и `POST /api/staff/me/profile` реализуются в тикете 23; 08 фиксирует контракт 3.1, формат аватара и правило `reviewSummary` (совпадает с 11), которые 23 использует.
11. Подключить роутеры в `app/main.py`; убедиться, что middleware Origin (05) покрывает multipart `avatar` и `avatar-delete` до чтения файла (в исходнике middleware глобальный).
12. Совместимость: проверить чтение старых аватарок с диска по ключу из `users.avatarKey`; ключ не переименовывать; `/api/avatars/<key>` (24) будет читать тот же путь.
13. Тесты по разделу 11; контрактные сценарии старый Nuxt ↔ новый FastAPI.

## 8. Схема данных и Alembic

Изменения схемы не требуются. Используются существующие таблицы baseline 02: `"users"` (все поля профиля/ника/аватара/онбординга/логина/пароля/seq), `"applications"`, `"seasons"`, `"notification_preferences"`, `"push_subscriptions"`, `"roles"`, `"user_roles"`, `"reviews"`, `"criteria"`, `"slot_interviewers"`, `"audit_logs"`; enum `"NotificationChannel"`, `"NotificationCategory"`, `"UserStatus"`. Уникальные ограничения: `users.login`, `users.email`, `users.telegramId`, `users.nicknameNorm`, `users.seq`, `notification_preferences(userId, channel, category)`, `applications(seasonId, userId)`. DML миграции `20261006010528_profile_nicknames` (нумерация `seq` в два прохода и `users_seq_seq`, `setval` с учётом пустой таблицы) воспроизводится тикетом 03 и проверяется сравнением; в этом тикете ревизий Alembic нет. Колонка `onboardedAt` — результат переименования `consentAt` из `20261009004007_rename_consent`, физическое имя в baseline — `"onboardedAt"`.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `saveOnboarding`:
  - проверка занятости логина/почты и обновление пользователя не защищены блокировкой; два одновременных знакомства с одинаковым логином/почтой: один `UPDATE` проходит, второй ловит unique violation (`P2002`) и возвращает проблему `{field:"login", message:"Такой логин или почта уже заняты — попробуйте другие."}`; в Python перехватывать `IntegrityError` на `users_login_key`/`users_email_key` и возвращать ту же проблему (в исходнике любое P2002 маппится в field `login` — сохранить). Рекомендуется обернуть `UPDATE users` + `UPDATE applications` в одну транзакцию (в исходнике два запроса); при откате транзакции пользователь не сохранится частично.
  - `onboardedAt` выставляется через `COALESCE(onboardedAt, now)`; одновременные сохранения не должны сдвигать уже установленное время (в исходнике прочитанное `before.onboardedAt ?? now` и запись; при гонке двух первых сохранений второй может перезаписать время; в Python с `COALESCE` или условным обновлением сохраняется первое значение — безопаснее и соответствует комментарию «время прохождения сохраняется один раз»).
  - повторное сохранение профиля без credentials (пароль уже есть) не трогает `login`/`email`/`passwordHash`; при `passwordHash` появившемся между чтением и обновлением (гонка) — обновление credentials не должно перезаписать пароль (условие `WHERE "passwordHash" IS NULL` для установки credentials или блокировка строки `FOR UPDATE`; в исходнике проверка по прочитанному `before` — гонка возможна; рекомендуется `FOR UPDATE` строки пользователя внутри транзакции).
- `setNickname`:
  - проверка паузы/занятости + обновление не транзакционны; два одновременных запроса с разными никами могут оба пройти проверку паузы и последний перезапишет (в исходнике так); с одинаковым `nicknameNorm` второй получит unique violation. Рекомендуется блокировать строку пользователя `FOR UPDATE` и перехватывать unique violation как `{ok:false, message:"Этот ник уже занят."}`; наблюдаемый контракт при последовательных запросах сохраняется. Проверить, что `nicknameChangedAt` не обновляется при том же `nicknameNorm`.
- `avatar` upload:
  - запись файла → обновление `users.avatarKey` → удаление старого файла. При ошибке обновления БД новый файл остаётся «сиротой» (в исходнике тоже); рекомендуется удалить новый файл при ошибке БД. При двух одновременных загрузках возможен «осиротевший»/потерянный старый файл; блокировка строки пользователя (`FOR UPDATE`) вокруг чтения старого ключа и обновления делает поведение детерминированным; если блокировки нет — сохранить как в исходнике с риском. Удаление старого файла после успешного обновления БД (не раньше), иначе при ошибке БД пользователь останется со ссылкой на удалённый файл.
  - `avatar-delete`: `UPDATE` null → удаление файла; повторный вызов при `NULL` → `{ok:true}` без удаления. Одновременная загрузка и удаление — см. открытые вопросы.
- `preferences POST`: `INSERT ... ON CONFLICT ("userId","channel","category") DO UPDATE SET enabled=...`; идемпотентно по значению; повторный вызов с тем же `enabled` не создаёт дублей. Без блокировок.
- `staff/me/profile POST`: одно обновление `users` + отдельная запись аудита (в исходнике `audit` после update; в Python рекомендуется в одной транзакции, чтобы аудит не терялся/не писался при откате; наблюдаемый результат тот же).
- `GET`-маршруты: только чтение, без блокировок. Advisory-блокировки и `FOR UPDATE`/`FOR SHARE` в исходном коде тикета отсутствуют; применение `FOR UPDATE` в onboarding/nickname/avatar — рекомендуемое улучшение, требующее проверки на отсутствие изменения контракта (см. открытые вопросы).

## 10. Интерфейс, PWA, Telegram

- Страницы реализуются в тикетах 28/29; серверные контракты и обязательные элементы:
  - **`/cabinet/welcome`** (`app/pages/cabinet/welcome.vue`, 28): заголовок «Давай познакомимся», подзаголовок «Один раз — и дальше всё подставится само: в тест, анкету и запись на этапы.»; поля: фамилия/имя/отчество (отчество необязательно), курс (радио `COURSES`: «1 курс»/«2 курс»), факультет (радио `FACULTIES`, сетка 4 колонки), студенческий билет (`inputmode="numeric"`), телефон (`type="tel"`); блок «Данные для входа» показывается только при `needsCredentials`: логин, почта, пароль, повтор; кнопка «Готово»; ошибки по полям из `problems` (маппинг `field -> message`), общий `problem` «Проверьте выделенные поля.» при наличии проблем, скролл к первому невалидному полю, `aria-invalid`/`data-invalid`; при успехе `refreshSession` и переход на `?next=` (только внутренний путь, не `//`) или `/cabinet`; состояния `pending` и ошибки сети «Нет связи с сайтом. Проверьте интернет и нажмите ещё раз.»; мобильный вид 375 px, радио-кнопки `role="radio"`/`aria-checked`, минимальная высота 44–48 px;
  - **`/cabinet/profile`** (28): блок предпросмотра «Как видят в рейтинге» (аватар или `avatarLetters(displayName)`, `displayName`, пояснение), форма ника (от 3 до 20 символов, буквы/цифры/подчёркивание, смена раз в 7 дней; сообщение сервера при отказе, «Сохранено.» при успехе), блок аватарки (выбор файла `accept="image/jpeg,image/png,image/webp"`, кнопка «Выбрать фото»/«Грузим…», «Убрать» при наличии аватара; ошибка сервера показывается текстом); после загрузки/удаления/смены ника — перечитать `/api/cabinet/profile` и сессию (для шапки);
  - **`/cabinet/settings`** (28): блок Telegram (состояние `linked`/`username`, кнопка «Привязать Telegram» вызывает `POST /api/telegram/link` и открывает ссылку в новом окне; при возврате фокус `visibilitychange` перечитывает настройки); блок пушей (состояния из `usePush` тикета 22/27: `on/off/denied/needs-install/unsupported`, кнопки «Включить»/«Выключить на этом устройстве»); таблица тумблеров по категориям с колонками Telegram/Пуш (`role="switch"`, `aria-checked`, `aria-label`), оптимистичное переключение с `POST /api/notifications/preferences`; мобильный вид 375 px;
  - **`/staff/me`** (29): аватарка (загрузка/удаление через те же `/api/cabinet/profile/avatar*`), форма имени/фамилии (`POST /api/staff/me/profile`, сообщения «Сохранено.»/ошибки), блок «Вход» (почта, Telegram со состоянием и кнопкой «Привязать»/ссылкой на 07, пароль с датой `passwordSetAt` и кнопкой «Сменить» → `/password`), роли/бейдж владельца, «Моя работа в сезоне» (этапы `assigned/done`, собеседования впереди), ссылки «Уведомления» → `/cabinet/settings`, пояснение про роли; даты по Москве (`mskFormat`).
- PWA/service worker: аватарки раздаются с `Cache-Control: immutable` (24), в service worker кеширование аватарок/страниц не меняется (27); формы не офлайн-first, при ошибке сети показывать сообщение (28/29). Сохранение старой PWA и пуш-подписок — 27/22.
- Telegram Mini App: `/cabinet/welcome` открывается после `/tg` при `needsProfile` (см. 07/28), настройки доступны в Mini App как обычная страница; привязка Telegram в Mini App уже привязана (обычно `linked=true`); `POST /api/telegram/link` доступен, но при `hasTelegram` вернёт «Telegram уже привязан.» — UI не должен показывать кнопку привязки при `linked=true`. `testNextAction` ведёт нового пользователя на `/cabinet/welcome` (07).
- Доступность: подписи `label`/`legend`, ошибки `aria-live="polite"` или `role="status"`, фокус на первом невалидном поле, контраст токенов из 27, отсутствие горизонтального скролла на 375 px, кнопки ≥44 px.

## 11. Тесты

- Модульные (`tests/unit/profile/`):
  - `test_display.py`: перенос `lib/profile/display.test.ts` (пустой/короткий/длинный/мусор/зарезервированные ники, `normalizeNickname`, `displayName`, `fallbackCode` стабильность и различимость, `avatarLetters`); дополнительно сверить `fallbackCode` для seq 1,2,3,7,100,5000 с реализацией Node (фикстуры).
  - `test_faculty.py`: перенос `faculty.test.ts` (парсинг адреса/`none`/неизвестный/undefined, `facultyMatches` для пустого/`NO_FACULTY`/конкретного, `FACULTY_OPTIONS` порядок).
  - `test_onboarding.py`: перенос `onboarding.test.ts` (нормализация ФИО/пробелов, каждое поле — своя ошибка, цифры в имени, `suggestAnswers` — тест переносится в тикет 10, здесь только проверка входа профиля; `checkCredentials` нормализация и ошибки по полям). При необходимости совместный тест с 10 проверяет `suggestAnswers` на профиле, созданном этим тикетом.
  - `test_onboarding_store.py`: перенос `onboarding-store.test.ts` (до знакомства `needsProfile=true`, после `false`; `onboardedAt` не сдвигается; без credentials при Telegram нельзя без пароля; сохранение логина/почты/пароля и `verifyPassword`; формат телефона; анкета видит курс/факультет/ФИО/студбилет из знакомства (при наличии 10); занятые логин/почта → проблемы у своих полей; повтор без credentials не меняет пароль; синхронизация DRAFT-анкеты).
  - `test_nickname.py`: `set_nickname` первая установка, повтор того же ника `{ok:true}`, смена раньше 7 дней — отказ, ровно через 7 дней/позже — успех (управляемое `now`), уникальность без учёта регистра, `resetNickname` (успех, нет ника, нет пользователя).
  - `test_avatar.py`: перенос `profile.test.ts` в части аватара: PNG/JPEG/WebP → 256×256 WebP, разные ключи, старый файл удаляется, мусор и >5 МБ отклоняются, `deleteAvatarFiles`; дополнительно: ключ 32 hex, путь `UPLOADS_DIR/avatars/<key>.webp`, отсутствие EXIF/метаданных, альфа-канал, большие пиксели >50M отклоняются, поворот EXIF.
  - `test_staff_me_summary.py`: локальная функция `done` совпадает с контрактом `reviewSummary`: нет баллов → `new`, часть → `progress`, все критерии → `done`, баллы по чужим критериям не учитываются, `max` = сумма максимумов этапа.
- Интеграционные на PostgreSQL 16 (`tests/integration/profile/`):
  - `GET /api/cabinet/onboarding`: подстановка из анкеты и Telegram, `done`/`needsCredentials`/`login`/`email`; `POST`: успешное прохождение, аудит `profile.onboarding`, `onboardedAt` не сдвигается при повторе, credentials обязательны только при `passwordHash === null`, ошибки по полям в `problems`, `message` = первая проблема, P2002 при гонке логина/почты, синхронизация DRAFT-анкеты текущего сезона (и не трогает SUBMITTED/прошлый сезон), при наличии пароля присланные credentials игнорируются;
  - `GET /api/cabinet/profile`: поля, `avatar` URL, `displayName` с ником и без (fallbackCode), `nicknameChangedAt` ISO; 401 без сессии;
  - `nickname`: все тексты ошибок, резервные ники, уникальность, пауза 7 дней, идемпотентность; без аудита;
  - `avatar`: multipart с полем `file`, ошибки «Выберите фото.»/«Фото больше 5 МБ…»/«Это не фото…», успешная загрузка обновляет `avatarKey` и пишет файл, повторная заменяет и удаляет старый, `Content-Length` больше лимита отклоняется без чтения, неавторизованный 403 `{ok:false,message}`; `avatar-delete` без аватара `{ok:true}` и с аватаром удаляет файл/обнуляет ключ; проверить, что `/api/avatars/<key>` (24 или заглушка в интеграционном тесте чтения файла) находит созданный файл;
  - `notifications/preferences`: `GET` для кандидата (3 категории без REVIEW) и организатора (4), дефолты, явные записи, `telegram.linked/username`, `pushDevices`; `POST` upsert по каждому каналу/категории, `enabled=false/true`, повтор идемпотентен, ответ `{ok:true}`, аудита нет; невалидные enum → 200 `{ok:false,message}`;
  - `staff/me`: кандидат → 403 с текстом; организатор/владелец → все поля, роли, `work` только с назначениями, `done` по критериям, `interviews` считает только будущие слоты; без сезона — `work:[]`/`interviews` считается; `staff/me/profile`: кандидат → 200 `{ok:false,message:"Это для организаторов."}`, организатор — валидация имени/фамилии, обновление, аудит `staff.profile` с meta, `ip`/`userAgent`;
  - `resetNickname`: успех/нет ника/нет пользователя (через сервис; HTTP-маршрут проверяется в 23).
- Контрактные со старой версией (`tests/contract/profile_*.pytest`):
  - сравнить ответы старых и новых маршрутов на одинаковых данных: `GET/POST /api/cabinet/onboarding` (включая `problems` и сообщения), `GET /api/cabinet/profile`, `POST /api/cabinet/profile/nickname` (все отказы/успех/пауза), `avatar` (ошибки/успех, `Content-Type` multipart не важен — важен JSON и файл/URL/атрибуты ответа), `avatar-delete`, `GET/POST /api/notifications/preferences` (порядок строк, тексты, дефолты), `GET /api/staff/me` (поля, роли, work, interviews), `POST /api/staff/me/profile` (отказы/аудит);
  - сравнить созданный аватар: размер 256×256, формат webp, ключ 32 hex, имя файла `<key>.webp`, `Cache-Control`/`Content-Type` при раздаче (совместно с 24);
  - сравнить `displayName`/`fallbackCode` с Node на фиксированных `seq` и никах;
  - проверить совместимость: пользователь, прошедший знакомство в старом приложении (логин/почта/пароль/аватар/ник), виден новому без миграции данных; и наоборот.
- Гонки и повторные запросы (`tests/integration/profile/test_profile_races.py`):
  - два одновременных `POST /api/cabinet/onboarding` с одинаковым новым логином/почтой → один успех, второй `{ok:false,problems:[{field:"login",...}]}`, в БД один пользователь с этим логином; без частичных обновлений;
  - два одновременных `nickname` разными никами / одинаковым ником → зафиксировать результат (один успех/второй отказ по паузе или занятости; нет двух пользователей с одинаковым `nicknameNorm`, нет 500 при unique violation — см. открытые вопросы);
  - две одновременные загрузки аватара → в БД один ключ, файл по нему существует; старые/промежуточные файлы не ломают выдачу (проверить отсутствие 500; при реализованной блокировке — без сирот);
  - повторный `onboarding`/`preferences`/`avatar-delete` — идемпотентность/стабильные ответы.
- Браузерные / визуальные: в 08 не реализуются; сценарии `/cabinet/welcome` (валидация полей, радио-курс/факультет, ошибки, 375 px), `/cabinet/profile` (ник/аватар/предпросмотр), `/cabinet/settings` (тумблеры, привязка Telegram, пуши), `/staff/me` (аватар, имя, роли, работа) проверяются в 28/29 и E2E 30. В 08 — ручная проверка API и файлов.
- Ручная проверка:
  1. `uv run pytest tests/unit/profile tests/integration/profile tests/contract/profile_*` — зелёные;
  2. Пройти знакомство новым Telegram-пользователем (логин/почта/пароль), выйти, войти по логину и по почте (06), увидеть знакомство завершённым и данные в анкете (10);
  3. Загрузить JPEG/PNG/WebP, проверить квадрат 256×256 webp и старую ссылку `/api/avatars/<key>` (24), заменить и удалить аватар;
  4. Сменить ник, получить отказ при повторной смене до 7 дней, занятый ник, зарезервированный ник; проверить `displayName` без ника;
  5. Открыть настройки, выключить/включить Telegram/пуш по категориям, проверить записи в `notification_preferences`; привязать Telegram (07) и увидеть `linked=true`;
  6. Организатор: `/staff/me`, сменить имя/фамилию, загрузить аватар, увидеть роли/работу/собеседования; кандидат получает 403 на `/api/staff/me` и `{ok:false}` на `/api/staff/me/profile`.

## 12. Измеримые критерии приёмки

- [ ] Все десять маршрутов тикета доступны по исходным путям/методам; контрактные тесты JSON/статусов/текстов с старым Nuxt совпадают (включая `problems` знакомства, порядок строк preferences, все ошибки ника/аватара/имени).
- [ ] `GET /api/cabinet/onboarding` возвращает ровно поля `lastName, firstName, middleName, course, faculty, studentId, phone, done, needsCredentials, login, email`, подставляет значения из анкеты текущего сезона при отсутствии у пользователя и из Telegram-имени; `done` отражает `onboardedAt`, `needsCredentials` — `passwordHash === null`.
- [ ] `POST /api/cabinet/onboarding`: проверяет все правила (ФИО-регулярка, курсы 1/2, факультеты из списка 8, студбилет только цифры, телефон 10 цифр→`+7 (XXX) XXX-XX-XX`, логин 3–32 латиница/цифры/`_`/`.` с буквы, почта, пароль 8–128 и правила 06, повтор логина, повтор пароля, занятость логина/почты); возвращает `problems` с точными сообщениями и `message` первой; при `passwordHash !== null` credentials не требуются и не меняются; `onboardedAt` не сдвигается; синхронизирует DRAFT-анкету текущего сезона; пишет аудит `profile.onboarding`.
- [ ] `GET /api/cabinet/profile` возвращает `nickname`, `avatar` (`/api/avatars/<key>` или `null`), `displayName` (ник или `Игрок <4 символа>` по 32-битному `fallbackCode(seq)`, совпадающему с Node), `nicknameChangedAt`; `avatarLetters` берёт первые 2 символа в верхнем регистре.
- [ ] `POST /api/cabinet/profile/nickname`: отклоняет пустой/короткий/длинный/с недопустимыми символами/зарезервированный ник с точными текстами, занятый ник без учёта регистра; пауза 7 дней (ровно 7×24ч — разрешает); повтор того же `nicknameNorm` → `{ok:true}` без изменения `nicknameChangedAt`; аудит не пишется.
- [ ] `POST /api/cabinet/profile/avatar`: multipart-поле `file`, лимит 5 МБ (+64 КБ по Content-Length), не-изображение отклоняется с точным текстом, успех создаёт файл `UPLOADS_DIR/avatars/<32hex>.webp` 256×256 WebP без метаданных, обновляет `avatarKey`, удаляет старый файл, отвечает `{ok:true, avatar:"/api/avatars/<key>"}`; неавторизованный — HTTP 403 `{ok:false,message:"Нужно войти."}`; `avatar-delete` идемпотентно удаляет файл и обнуляет ключ; `/api/avatars/<key>` (24) отдаёт созданный файл с `image/webp` и вечным кешем.
- [ ] `GET /api/notifications/preferences` возвращает строки категорий в порядке `SELECTION, MESSAGES, REVIEW, SYSTEM` (без `REVIEW` для кандидата), дефолты `true/true` для SELECTION/MESSAGES/SYSTEM и `false/false` для REVIEW, `telegram:{linked,username}` и `pushDevices` (реальный COUNT); `POST` upsert-ит `(userId, channel, category, enabled)` без аудита, только каналы TELEGRAM/PUSH и категории из enum; невалидные значения — 200 `{ok:false,message}`.
- [ ] `GET /api/staff/me` для кандидата — 403 `"Кабинет только для организаторов."`; для владельца/организатора — точные поля (`firstName,lastName,email,login,telegram,passwordSetAt,isOwner,since,roles,work,interviews`), `work` только этапы с назначениями, `done` по правилу «балл по каждому критерию этапа», `interviews` — только будущие слоты; `POST /api/staff/me/profile` кандидату — 200 `{ok:false,message:"Это для организаторов."}`, организатору — проверка регулярки, обновление, аудит `staff.profile` с `meta:{firstName,lastName}`, `ip`, `userAgent`.
- [ ] `resetNickname` работает по контракту (для 23): нет пользователя → `{ok:false,message:"Человек не найден."}`, нет ника → `{ok:false,message:"Ника и так нет."}`, иначе очищает три поля.
- [ ] Все POST отклоняют чужой Origin с 403 (05); ошибки валидации действий — 200 `{ok:false,message}`; непредвиденные ошибки — 500 с общим текстом; GET-ошибки (401/403) в формате h3 из 04/05.
- [ ] Миграций Alembic нет; существующие данные `users` (`seq`, `nicknameNorm`, `avatarKey`, `onboardedAt`) читаются без изменений; старые аватарки по ключу находятся по тому же пути; пользователь, прошедший знакомство в старом приложении, видит `done=true`/`needsProfile=false`, и наоборот.
- [ ] Модульные тесты исходника перенесены (`display`, `faculty`, `onboarding`, `onboarding-store`, `profile`, `actor` в части `needsProfile`), новые интеграционные/контрактные/race-тесты проходят на PostgreSQL 16; `uv run ruff check`, `uv run mypy`, `uv run pytest` — без ошибок.
- [ ] В `docs/INDEX.md` (интегратор) отражены зависимости 08→01,02,03,04,05,06,09,10,21 и 08→11,23,24,25,28,29,30; циклов 08↔11/10/21 нет.

## 13. Артефакты и документация

- Код: `app/domain/profile/{onboarding.py,onboarding_store.py,display.py,nickname.py,avatar.py,faculty.py}`; `app/api/schemas/profile.py`; `app/api/routers/{cabinet_profile.py,notifications_preferences.py,staff_me.py}`; подключение в `app/main.py`.
- Тесты: `tests/unit/profile/*`, `tests/integration/profile/*`, `tests/contract/profile_*`.
- Документация: описание правил знакомства/ника/аватара/настроек и форматов в `docs/` (по раскладке 01); запись в `docs/INDEX.md` — интегратор. Миграции Alembic не создаются.
- Файлы данных: только рантайм `UPLOADS_DIR/avatars/*.webp` (не коммитятся).

## 14. Риски и открытые вопросы

- Риски:
  - `fallbackCode` зависит от 32-битной арифметики JS (`Math.imul`, `>>> 0`); неверная реализация в Python изменит публичные имена игроков в рейтинге — обязательны фикстуры из Node.
  - `formatValue`/`numeric` правила студбилета/телефона общие с 10; расхождение в реализации сломает и знакомство, и анкету — один модуль `form.py` из 10, тесты на границы.
  - Pillow vs sharp: различие в EXIF-повороте, альфе, `limitInputPixels`, качестве/размере WebP; проверить визуально и метаданными (256×256, webp, нет EXIF), размер файла не гарантируется побайтно — сверять размеры/формат/качество разумным допуском, а не хеш файла.
  - multipart-загрузка идёт мимо `defineAction`: легко забыть проверку Origin/лимита/ошибок и получить 500 вместо `{ok:false,message}`; middleware 05 обязателен, тесты на неавторизованного/битый файл/большой `Content-Length`.
  - `readPreferences`/`setPreference` живут в 21; если 21 ещё не готова, 08 не должна дублировать логику категорий и дефолтов — согласовать интерфейс и порядок реализации (21 раньше 08 или заглушка-контракт с тестами).
  - `staff/me` локально дублирует `reviewSummary` из 11; при изменении правил в 11 нужно синхронно обновить и 08 (тест на совпадение поведения). Альтернатива — вынесение чистой функции в общий модуль по решению интегратора без цикла.
  - P2002/unique violation на `nicknameNorm` в исходнике не обрабатывается (даёт 500); в Python стоит обработать как понятную ошибку, но это меняет ответ в редкой гонке — согласовать (см. ниже).
- Открытые вопросы (требуют решения владельца/интегратора):
  1. **Гонка `setNickname`**: в исходнике два одновременных запроса с одинаковым ником могут дать 500 (`P2002`), с разными — оба проходят проверку паузы. Вариант по умолчанию: последовательный контракт сохранить, при гонке перехватывать unique violation и возвращать `{ok:false,message:"Этот ник уже занят."}`, а изменение ника выполнять под `FOR UPDATE` строки пользователя (рекомендуется). Требует подтверждения, что 409/500 не ожидается контрактными тестами в гонке.
  2. **Транзакционность `saveOnboarding`/аватара**: в исходнике обновление пользователя и анкеты — отдельные запросы, файл и БД аватара не атомарны. Разрешить в Python объединить пользователя+анкету в транзакцию и удалять новый файл при ошибке БД (рекомендуется) или строго повторять последовательность? По умолчанию — транзакция и очистка сирот, наблюдаемые ответы не меняются.
  3. **Загрузка аватара и удаление одновременно**: поведение не определено исходником (возможны сироты/ссылка на удалённый файл). Нужна ли блокировка строки пользователя на время загрузки/удаления и очистка старых файлов? Рекомендуется `FOR UPDATE` строки пользователя вокруг смены `avatarKey` и удаление старого файла после коммита.
  4. **Нужно ли ограничивать `POST /api/notifications/preferences` категорией `REVIEW` для не-организатора?** В исходнике запись разрешена (валидация только enum), отображение скрыто; доставка для кандидата по REVIEW не создаётся по другим причинам, но строгой проверки нет. Вариант по умолчанию — сохранить как в исходнике (200 `{ok:true}`, строка в БД); альтернатива — отказ 200 `{ok:false}`/403, требует решения.
  5. **Поведение `saveOnboarding`, если у пользователя уже есть пароль, но `email`/`login` пустые** (например, организатор, вошедший по приглашению): `needsCredentials` = false (по `passwordHash`), поля credentials игнорируются. Сохранить как в исходнике? Подтвердить, что это ожидаемо для всех организаторов (логин не обязателен, вход по email/приглашению).
  6. **Формат ошибки `GET /api/staff/me` для кандидата** (createError 403): точные ключи JSON h3 фиксируются контрактным тестом (общий вопрос 04/05); в FastAPI использовать тот же формат/сообщение «Кабинет только для организаторов.». Аналогично 401 `requireUser` на GET-маршрутах.
  7. **Реализация `suggestAnswers` и `formatValue`**: настоящий тикет зависит от 10; если интегратор захочет разместить `lib/applications/form.ts` в 08 или 09, пересмотреть граф зависимостей, не создавая цикл 08↔10. По умолчанию — как зафиксировано в разделе 6.
  8. **Аватарки в Telegram Mini App/пушах**: импорт из Telegram не делается (подтверждено комментарием в коде); использование аватарки в рассылках/уведомлениях не требуется — подтвердить, что 08 достаточно URL/файла для 24.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/cabinet/onboarding` — закрыт;
  - `POST /api/cabinet/onboarding` — закрыт;
  - `GET /api/cabinet/profile` — закрыт;
  - `POST /api/cabinet/profile/nickname` — закрыт;
  - `POST /api/cabinet/profile/avatar` — закрыт (multipart);
  - `POST /api/cabinet/profile/avatar-delete` — закрыт;
  - `GET /api/notifications/preferences` — закрыт (HTTP-слой; сервис — 21);
  - `POST /api/notifications/preferences` — закрыт (HTTP-слой; сервис — 21);
  - `GET /api/staff/me` — закрыт;
  - `POST /api/staff/me/profile` — закрыт.
  - Вне тикета: `GET /api/avatars/[key]` — 24 (использует ключ/путь из 08); `POST /api/admin/people/reset-nick` — 23 (сервис `resetNickname` из 08); `POST /api/telegram/link` — 07; `POST /api/push/subscribe|unsubscribe` — 22; `GET/POST /api/notifications`, `/api/notifications/read`, `/api/notifications/arrival` — 21/15.
- Публичные маршруты: не относятся (4 публичных маршрута вне `/api` и `/api/avatars/[key]` — тикет 24).
- Страницы:
  - `/cabinet/welcome` (`app/pages/cabinet/welcome.vue`) — контракт и требования UI; вёрстка — 28;
  - `/cabinet/profile` (`app/pages/cabinet/profile.vue`) — контракт; вёрстка — 28;
  - `/cabinet/settings` (`app/pages/cabinet/settings.vue`) — контракт; вёрстка — 28;
  - `/staff/me` (`app/pages/staff/me.vue`) — контракт; вёрстка — 29;
  - `Header.vue`, `useSession` (аватар/имя/выход) — контракт; UI — 27/28/29.
- Таблицы / enum: `users` (профиль/онбординг/ник/аватар/seq/логин/пароль/telegram-поля/status/isOwner), `applications`, `seasons`, `notification_preferences`, `push_subscriptions`, `roles`, `user_roles`, `reviews`, `criteria`, `slot_interviewers`, `audit_logs`; enum `NotificationChannel`, `NotificationCategory`, `UserStatus`.
- Команды и callback-кнопки бота: не относятся (в 08 нет собственных команд; `/start`/`/password` — 06/07; привязка Telegram запускается из `/cabinet/settings` и обрабатывается ботом 07).
- Задания worker: не относятся (очередь и материализаторы уведомлений — 21; 08 только читает/пишет настройки и очередь не двигает).
- Скрипты: собственных нет; `scripts/apply-portrait.ts`, `scripts/demo-reset.ts` — тикеты 03/27; `scripts/set-password.ts` — 03.
- Тесты-источники: `lib/profile/display.test.ts`, `lib/profile/faculty.test.ts`, `lib/profile/onboarding.test.ts`, `lib/profile/onboarding-store.test.ts`, `lib/profile/profile.test.ts`; косвенно `lib/auth/actor.test.ts`, `lib/auth/password*.test.ts`, `lib/auth/login.test.ts`, `lib/applications/*` в части `suggestAnswers` (10).

## 16. Оценка

Ориентир: 4–6 человеко-дней. Основные риски по срокам: аккуратный перенос Pillow-обработки (EXIF/альфа/качество WebP), точная 32-битная арифметика `fallbackCode`, согласование границ с тикетами 10/11/21 (общие модули `form`, `reviewSummary`, `categories` без циклов), точные сообщения валидации знакомства и контрактные тесты multipart/файлов. Дополнительное время — на race-тесты сохранения профиля/ника/аватара и сверку старых файлов аватарок.
