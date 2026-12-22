# Реестр окружений и хранилищ

Документ фиксирует все контуры платформы «Школа Актива», их базы, тома
файлов, доступы и правила хранения. Заполняется до первой репетиции
переключения и обновляется при каждом изменении инфраструктуры.

> В документ и отчёты не записываются пароли, токены, строки подключения с
> секретами, содержимое анкет, имена/телефоны/почты людей и URL внешних
> файлов участников. Адреса серверов и имена баз допустимы; секреты хранятся
> только в закрытых файлах на сервере/в менеджере секретов.

## 1. Реестр окружений (шаблон)

| Поле | Боевое | Демо | Разработка | Тесты |
|---|---|---|---|---|
| Назначение | реальные пользователи, бот, worker, домен | витрина, вход «как…», без бота/пушей | локальная разработка | автотесты и репетиции |
| Compose-проект / каталог | `sha-site` / `/root/sha-site` | `sha-demo` / `/root/sha-demo` | локально | локально/CI |
| Имя базы | `sha` | `sha` | `sha_dev` | `sha_test` / `sha_rehearsal_*` |
| Хост:порт PostgreSQL | `db:5432` внутри compose (снаружи закрыт) | `db:5432` внутри compose | `localhost:5432` | `localhost:5432` |
| Версия PostgreSQL | 16 | 16 | 16 | 16 |
| Локаль / ICU / кодировка | `C.UTF-8`, ICU `ru-RU`, UTF8 | `C.UTF-8`, ICU `ru-RU`, UTF8 | ICU `ru-RU`, UTF8 | ICU `ru-RU`, UTF8 |
| Владелец/ответственный | заполнить | заполнить | заполнить | заполнить |
| Профиль доступа на чтение | `sha_snapshot_source` | `sha_snapshot_source` | локальный пользователь | локальный пользователь |
| Профиль восстановления | `sha_rehearsal_target` | `sha_rehearsal_target` | локальный | локальный |
| `_prisma_migrations` (кол-во/последняя) | заполнить | заполнить | заполнить | заполнить |
| `alembic current` | `0001_baseline` после stamp/upgrade | после stamp/upgrade | `0001_baseline` | `0001_baseline` |
| Размер БД (`pg_database_size`) | заполнить | заполнить | заполнить | заполнить |
| Том файлов (`UPLOADS_DIR`) | `sha-site_uploads` → `/data/uploads` | отдельный том `sha-demo_uploads` → `/data/uploads` | `./uploads` | временный каталог |
| Резервные копии | ночные `sha-*` в томе `backups`, хранение 14 дней | нет (пересоздаётся сидом/демо) | нет | нет |
| Секреты | `/root/sha-site/.env.production` (chmod 600) | `/root/sha-demo/.env.demo` (chmod 600) | `.env` (не в git) | env CI |

### Особенности контуров

- **Боевое**: PostgreSQL `sha` в проекте `sha-site`, том `sha-site_uploads`.
  Службы: `db`, одноразовая `migrate`, `app` (loopback `127.0.0.1:3110` и
  alias в общей сети `arkadium_shared`), `bot`, `backup`, при необходимости
  `tunnel`. На сервере общий edge-nginx держит 80/443.
- **Демо**: отдельный compose-проект `sha-demo`, отдельная база `sha` и
  отдельный том. В `deploy/compose.demo.yml` нет `bot`, `backup` и пушей;
  уведомления остаются в колокольчике. Включён `NUXT_PUBLIC_DEMO=true` /
  `DEMO_MODE=true`, вход «как…», сброс демо — только по подтверждению.
- **Разработка**: `sha_dev`, локальный `uploads/`, наполняется сидом/демо.
- **Тесты**: `sha_test` (или `sha_run1_*`), временный каталог файлов,
  обязательна ICU `ru-RU`, как на боевом.

## 2. Реестр хранилищ файлов

| Хранилище | Где | Что лежит | Кто пишет | Резервная копия |
|---|---|---|---|---|
| Работы кандидатов (PDF) | `UPLOADS_DIR/<32hex>.pdf` | `uploads` | загрузка ДЗ | ночной tar тома |
| Аватары | `UPLOADS_DIR/avatars/<32hex>.webp` | `users.avatarKey` | профиль | ночной tar тома |
| Фото сайта | `UPLOADS_DIR/site/<32hex>-{480,960,1600,master}.webp` | `site_images` | админка сайта | ночной tar тома |
| Сканы согласий | `participation.consentScan` (BYTEA) в БД | `participation` | бот | дамп БД |
| Внешние ссылки участников | ответы анкеты / тексты сдач | `answers.value`, `submissions.text` | кандидаты | только манифест хешей/закрытый архив |

Скрипт `scripts/verify_uploads.py` составляет манифест тома, включая файлы
без ссылок из БД, и сверяет ссылки БД с файлами. Внешние ссылки сохраняются
только как SHA-256 и статус доступности; при необходимости доступные файлы
складываются в закрытый каталог **вне репозитория** (например,
`/root/sha-migration/external/<дата>/`, chmod 700).

## 3. Доступы и профили libpq

Секреты профилей не хранятся в git и не печатаются в отчётах. Файлы
`~/.pg_service.conf`/`.pgpass` создаются с `umask 077`, правами 600, только
у ответственного за перенос.

Пример `/root/.pg_service.conf` (подставить свои хосты, без пароля):

```ini
[sha_snapshot_source]
host=...
port=5432
dbname=sha
user=sha_snapshot_source
sslmode=prefer

[sha_rehearsal_target]
host=localhost
port=5432
dbname=sha_rehearsal
user=sha_rehearsal_target
```

Роли создаются с минимальными правами:

```sql
-- На источнике: только чтение (для pg_dump достаточно SELECT на все таблицы и последовательности).
CREATE ROLE sha_snapshot_source LOGIN PASSWORD '…';
GRANT CONNECT ON DATABASE sha TO sha_snapshot_source;
GRANT USAGE ON SCHEMA public TO sha_snapshot_source;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO sha_snapshot_source;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO sha_snapshot_source;

-- Целевая роль репетиции — владелец отдельной пустой базы/схемы.
CREATE ROLE sha_rehearsal_target LOGIN PASSWORD '…';
```

Проверка, что профиль чтения действительно не пишет (ожидается ошибка):

```sql
SET default_transaction_read_only = on;
CREATE TABLE public._should_fail (id int);
```

## 4. Инвентаризация перед репетицией

Выполнить на каждом контуре и сверить с таблицей выше:

```sql
SELECT current_database(), current_setting('server_version');
SELECT datname, pg_encoding_to_char(encoding) AS encoding,
       datcollate, datctype, datlocprovider, daticulocale,
       pg_size_pretty(pg_database_size(datname)) AS size
FROM pg_database
WHERE datname IN ('sha', 'sha_dev', 'sha_test', 'sha_rehearsal');

SELECT count(*), max(finished_at)
FROM _prisma_migrations WHERE finished_at IS NOT NULL;

SELECT count(*) AS tables FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
  AND c.relname <> 'alembic_version';

SELECT count(*) AS sequences FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'S';
```

Для тома файлов: число файлов, общий размер, владелец, свободное место на
диске/томе. Для архивов: путь, дата, размер, кто имеет доступ.

## 5. Чек-лист заполнения

- [ ] Для каждого контура заполнены все поля таблицы раздела 1.
- [ ] Подтверждены локаль/ICU/кодировка и версия PostgreSQL 16.
- [ ] Перечислены все тома и каталоги `UPLOADS_DIR`, их владельцы и бэкапы.
- [ ] Проверены профили `sha_snapshot_source` (read-only) и
      `sha_rehearsal_target`; пароли не попали в git/отчёты.
- [ ] Найдены и описаны внешние ссылки участников и место закрытого архива.
- [ ] Записаны дата, исполнитель и подпись ответственного (без секретов).
