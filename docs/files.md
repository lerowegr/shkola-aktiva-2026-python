# Файлы, медиа сайта и публичные маршруты

Документ фиксирует раскладку файлов, лимиты, права и заголовки ответов для
тикета 24. Все загруженные файлы лежат в `UPLOADS_DIR` (по умолчанию
`./uploads`) — вне `public/` и не раздаются статикой.

## Раскладка

| Что | Путь | Кто пишет |
|---|---|---|
| Работы кандидатов (PDF) | `UPLOADS_DIR/<32hex>.pdf` | `app/domain/files/uploads.py` |
| Аватары | `UPLOADS_DIR/avatars/<32hex>.webp` | `app/domain/profile/avatar.py` (сервис/реэкспорт в `app/domain/files/avatars.py`) |
| Фото сайта | `UPLOADS_DIR/site/<32hex>-{480,960,1600,master}.webp` | `app/domain/site/images.py` |

Ключи имён случайные (`secrets.token_hex(16)`). Настоящее имя PDF хранится в
`uploads.filename`. Все пути нормализуются через `Path.resolve()` и
проверяются на выход из каталога (`safe_path`, `is_relative_to`); `..`,
абсолютные пути, обратные слэши и NUL отклоняются.

## PDF-работы

- `MAX_UPLOAD_BYTES = 20 МБ`; пустой файл, перерост и не-PDF отклоняются.
- Тип проверяется по сигнатуре `%PDF-` в первых пяти байтах, а не по
  расширению: переименованный `.pdf` не проходит.
- `clean_filename` убирает путь, управляющие символы и кавычки, обрезает до
  120 знаков и добавляет `.pdf`, если расширения нет (`работа.pdf` по
  умолчанию).
- Запись файла и строки `Upload` согласованы: при ошибке БД файл удаляется,
  при ошибке диска строка не создаётся.
- `read_upload` читает только по `storageKey` из БД; `remove_upload` сначала
  удаляет строку (коммит), затем файл.

## Фото сайта

- `MAX_IMAGE_BYTES = 15 МБ`; на входе — JPEG/PNG/WebP.
- Декодирование Pillow с авто-поворотом по EXIF (`ImageOps.exif_transpose`),
  лимит 100 млн пикселей. Метаданные (EXIF/ICC/XMP) выбрасываются.
- Мастер вписывается в 2400×2400 без увеличения, WebP quality 86; варианты
  480/960/1600 — по ширине без увеличения, WebP quality 80.
- HEIC определяется по контейнеру `ftyp` + марке и даёт понятную русскую
  ошибку; не-изображение отклоняется.
- `POST /api/admin/site/images` (multipart, поле `file`) проверяет
  `Content-Length` до чтения тела: если больше `15 МБ + 64 КБ` — HTTP 400
  `{ok:false,message}`. Слишком большой файл, обнаруженный после чтения,
  также HTTP 400; остальные ошибки обработки — HTTP 200 `{ok:false,message}`.
- Без права `content.manage` (включая анонимного и `mustChangePassword`) —
  HTTP 403 `{ok:false,message:"Загружать фото сайта может только тот, кто
  правит тексты сайта."}`.

## Аватары

- Квадрат 256×256 WebP quality 82 без метаданных, лимит 5 МБ; ключ — 32
  hex-символа. Обработка и загрузка/удаление профиля остаются в тикете 08;
  здесь — сервис-реэкспорт и публичная раздача.

## Права и заголовки

| Маршрут | Доступ | Заголовки / ошибки |
|---|---|---|
| `GET /api/files/{id}` | владелец файла или `applications.review` / `applications.view_all`; анонимно — 401, чужим/нет файла — 404 | `Content-Type` из `uploads.mime`, `Content-Length`, `Content-Disposition: inline; filename*=UTF-8''<encodeURIComponent>`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |
| `GET /api/avatars/{key}` | публично; ключ `^[0-9a-f]{32}$` и есть пользователь с таким `avatarKey`; иначе 404 `"Нет такой аватарки."` | `Content-Type: image/webp`, `Cache-Control: public, max-age=31536000, immutable` (как в исходнике; ключ меняется с каждой загрузкой) |
| `GET /media/site/{id}/{file}` | публично; `id` `^[a-z0-9]{20,40}$`, файл `<480|960|1600>.webp`, есть `SiteImage`; иначе 404 `"Фото не найдено."` | `Content-Type: image/webp`, `Cache-Control: public, max-age=31536000, immutable`, `X-Content-Type-Options: nosniff`; мастер 2400 наружу не отдаётся |
| `GET /robots.txt` | публично | `Content-Type: text/plain; charset=utf-8`; запрещены `/cabinet`, `/staff`, `/login`, `/invite/`, `/tg`, `/api/`; ссылка на sitemap с `APP_URL` |
| `GET /sitemap.xml` | публично | `Content-Type: application/xml; charset=utf-8`; одна главная |
| `GET /llms.txt` | публично | `Content-Type: text/markdown; charset=utf-8`; собирается из текущего сезона, этапов и текстов сайта (как `lib/site/llms` в исходнике; без сезона — заголовок и ссылка) |

Ошибки GET-маршрутов отдаются в формате h3 `{statusCode, statusMessage}`.

## Контент сайта и рассылки

- `app/domain/site/content.py` — Pydantic-схема `SiteContent`, умолчания
  `DEFAULT_CONTENT`, `merge_content` (сломанный/недостающий раздел берётся по
  умолчанию), `has_content` (пустой раздел скрыт), `photo_ids`.
- `app/domain/site/store.py` — загрузка/сохранение текстов сезона и
  `images_meta`. Сохранение проверяет существование фото, меняет только
  изменившиеся разделы, под advisory-замком сезона удаляет фото без ссылок
  старше часа и удаляет файлы только после успешного коммита.
- `GET /api/admin/site` — `{content, defaults, images}`; `POST
  /api/admin/site/save` — `{ok, message}`, аудит `content.update` с
  `{sections,label,removedImages}`; право `content.manage`.
- `app/domain/site/landing.py` — `days_left` (календарные дни по Москве),
  `latest_events`, `timeline`.
- `app/domain/admin/broadcast.py` — 15 сегментов, `segment_user_ids`,
  `send_broadcast`; рассылка создаёт уведомления категории `SYSTEM` с общим
  ключом на отправку (`broadcast:<12hex>` или `sha-arrival:<seasonId>:<12hex>`),
  для `sha_arrival` — срочно и с Telegram, для `sha_test` ссылка `/test`.
- `GET /api/admin/broadcast/preview?segment=…` — `{count}`;
  `POST /api/admin/broadcast/send` — `{ok,message}`, аудит `broadcast.send` с
  `{segment,title,count}`; право `notifications.broadcast`. Для
  `sha_participation` используется `invite_to_participation` (тикет 15), для
  `sha_arrival` обязательны `arrivalOptions`.

## Подключение роутеров

`app/main.py` в ветке тикета не менялся. Интегратору нужно добавить:

```python
from app.api.admin.broadcast import router as admin_broadcast_router
from app.api.admin.site import router as admin_site_router
from app.api.avatars import router as avatars_router
from app.api.files import router as files_router
from app.web.public_routes import router as public_routes_router

app.include_router(admin_site_router)
app.include_router(admin_broadcast_router)
app.include_router(files_router)
app.include_router(avatars_router)
app.include_router(public_routes_router)
```

Маршруты не пересекаются с существующими (`/api/admin/site*`,
`/api/admin/broadcast/*`, `/api/files/*`, `/api/avatars/*`, публичные вне
`/api`). Схема БД и Alembic не менялись.
