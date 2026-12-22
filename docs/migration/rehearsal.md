# Репетиция переноса и восстановления

Цель репетиции — на отдельной пустой базе с ICU `ru-RU` восстановить снимок
PostgreSQL 16 и том файлов, сверить данные скриптами и измерить время всех
шагов. Все дампы, архивы и отчёты хранятся в закрытом каталоге вне
репозитория (`/root/sha-migration/...`, `artifacts/` локально — он в
`.gitignore`), доступ только у ответственного.

## 1. Подготовка

```sh
umask 077
install -d -m 700 /root/sha-migration/2026-01-01
cd /root/sha-migration/2026-01-01
export PGSERVICEFILE=/root/.pg_service.conf
export PGPASSFILE=/root/.pgpass
```

Требования:

- `pg_dump`, `pg_restore`, `psql` версии 16 (та же мажорная, что у сервера);
- свободное место: размер БД + размер тома файлов + запас 30–50%;
- на источнике профиль `sha_snapshot_source` (только чтение), на цели —
  пустая база под `sha_rehearsal_target`;
- запись в источник на время репетиции не обязательна (снимок `pg_dump`
  согласован внутри одной транзакции), но на боевом лучше предупредить
  организаторов и не делать репетицию в момент активных броней.

## 2. Пустая база с ICU `ru-RU`

```sh
createdb --maintenance-db=postgres --template=template0 \
  --encoding=UTF8 --locale=C.UTF-8 \
  --locale-provider=icu --icu-locale=ru-RU \
  sha_rehearsal
```

Проверить локаль и кодировку:

```sh
psql "service=sha_rehearsal_target" -Atc \
  "SELECT pg_encoding_to_char(encoding), datlocprovider, daticulocale
   FROM pg_database WHERE datname = current_database();"
```

Ожидается `UTF8|i|ru-RU`. Если база уже существует — удалить/пересоздать
только пустую репетиционную базу (не боевую!) и повторить.

## 3. Снимок базы

```sh
pg_dump "service=sha_snapshot_source" \
  --format=custom --no-owner --no-privileges \
  --file=/root/sha-migration/2026-01-01/sha.dump
sha256sum sha.dump > sha.dump.sha256
ls -lh sha.dump
pg_restore --list sha.dump > sha.dump.list
```

Зафиксировать в отчёте: время начала/окончания, размер, SHA-256, число
объектов в `--list`. Для контрольного снимка боевого можно использовать
`--lock-wait-timeout=60000`, чтобы не ждать вечно блокировку.

## 4. Восстановление одной транзакцией

```sh
time pg_restore "service=sha_rehearsal_target" \
  --single-transaction --exit-on-error \
  --no-owner --no-privileges \
  /root/sha-migration/2026-01-01/sha.dump
```

`--single-transaction` вместе с `--exit-on-error` гарантирует: при первой
ошибке база остаётся пустой, половины схемы не появляется. Повторный
`pg_restore` выполнять только в **новую пустую** базу.

Повторить восстановление во вторую пустую базу (проверка повторяемости) и
сравнить обе с источником скриптом `verify_snapshot.py` (раздел 6).

## 5. Копия тома файлов

```sh
install -d -m 700 /root/sha-migration/2026-01-01/uploads
# С боевого тома (пример через контейнер/том; путь и имя тома уточнить в реестре):
docker run --rm --volumes-from sha-site-app-1:ro -v /root/sha-migration/2026-01-01/uploads:/out alpine \
  sh -c 'cp -a /data/uploads/. /out/'
# Локально/на репетиционном стенде:
# rsync -a --delete /источник/uploads/ /root/sha-migration/2026-01-01/uploads/
```

Проверить, что в копии нет лишних файлов, и посчитать манифест:

```sh
python scripts/verify_uploads.py /root/sha-migration/2026-01-01/uploads \
  --format markdown --output /root/sha-migration/2026-01-01/uploads.md
```

Дампы и архивы не коммитить; после приёмки репетиции удалить по регламенту
(или перенести в защищённый архив с ограниченным доступом).

## 6. Сверка после восстановления

```sh
python scripts/verify_snapshot.py \
  "postgresql+psycopg://sha_snapshot_source:…@host:5432/sha" \
  "postgresql+psycopg://sha_rehearsal_target:…@localhost:5432/sha_rehearsal" \
  --format markdown --output /root/sha-migration/2026-01-01/snapshot.md
# или через сервисы/переменные, не печатая пароль в истории shell:
#   --source/--target — позиционные аргументы DATABASE_URL

python scripts/verify_uploads.py \
  /root/sha-migration/2026-01-01/uploads \
  --source-db "postgresql+psycopg://sha_snapshot_source:…@host:5432/sha" \
  --format markdown --output /root/sha-migration/2026-01-01/uploads-source.md
```

Оба скрипта возвращают 0 при совпадении и 1 при расхождении. Отчёты не
содержат персональных данных — только имена таблиц/путей, количества,
хеши, размеры и агрегаты.

## 7. Alembic на восстановленной базе

Первый релиз не меняет прикладную схему, поэтому на восстановленной копии:

```sh
alembic current                         # ожидается пусто/нет версии
alembic stamp 0001_baseline
alembic upgrade head
alembic current                         # ожидается 0001_baseline (head)
```

`_prisma_migrations` сохраняется. Для проверки схемы на пустой базе:

```sh
alembic upgrade head   # на отдельной пустой базе
scripts/compare_schema.sh "<URL базы после Prisma>" "<URL базы после Alembic>"
```

Повторный `alembic upgrade head` безопасен и ничего не меняет.

## 8. Отчёт о репетиции (шаблон)

```markdown
# Репетиция переноса YYYY-MM-DD

- Ответственный:
- Источник (контур/база/PG): 
- Цель (база/PG/локаль ICU): 
- Коммит старой версии / ветка новой версии:
- Каталог дампов (закрытый): /root/sha-migration/…
- Дамп: размер, SHA-256, время снятия:
- Восстановление: старт/конец, длительность, результат (0/ошибка):
- Повторное восстановление: результат, длительность:
- Сверка БД (`verify_snapshot.py`): exit code, число таблиц/строк, расхождения:
- Последовательности/BYTEA/агрегаты: совпали да/нет, расхождения:
- Файлы: файлов/байт, ссылок БД, без ссылок, расхождения:
- Внешние ссылки: уникальных, доступно/недоступно, архив (путь/размер):
- Alembic stamp/upgrade/current: результат:
- Контрактное сравнение (`contract_compare.py`): проверок/расхождений:
- Удаление дампов после приёмки: дата/кто:
```

## 9. Чек-лист

- [ ] Дамп снят в закрытый каталог, `umask 077`, права 600/700.
- [ ] Целевая база создана с ICU `ru-RU`, UTF8, PostgreSQL 16.
- [ ] `pg_restore --single-transaction --exit-on-error` прошёл с первой попытки.
- [ ] Повторное восстановление в чистую базу прошло и совпало.
- [ ] `verify_snapshot.py` вернул 0; расхождений нет или они объяснены.
- [ ] `verify_uploads.py` вернул 0; файлы без ссылок перечислены.
- [ ] Внешние ссылки проверены; доступные сохранены в закрытый архив вне git.
- [ ] `alembic stamp 0001_baseline` и `upgrade head` прошли, схема совпала.
- [ ] Время шагов замерено, отчёт сохранён вне репозитория.
