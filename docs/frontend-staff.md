# Кабинет организатора, админка, дашборды и Mini App (тикет 29)

Документ описывает клиентскую часть тикета 29: 25 страниц кабинета
организатора и админки плюс `/tg` (всего 26), доступные SVG-графики,
мобильный вид 375 px, Mini App и интеграцию с каркасом тикета 27.
Серверные маршруты страниц реализованы в `app/web/staff_pages.py` и
подключены в `app/main.py`; API тикетов 19–26 используется как есть.

## 1. Что добавлено

| Слой | Где | Назначение |
|---|---|---|
| Jinja2-шаблоны | `app/templates/staff/**/*.html.j2`, `app/templates/tg/index.html.j2` | 26 страниц, собственный каркас `staff/base.html.j2` и мини-макросы `_ui.html.j2`, `_charts.html.j2`, `_review_panel.html.j2` |
| Прогрессивный клиент | `app/static/staff/staff.js`, `tg.js`, `staff.css` | Действия, подтверждения, автосохранение, опросы, доступные графики, Mini App; работает без сборки Vite |
| Хелперы Python | `app/web/staff.py` | Московское время, числа/склонения, математика SVG-графиков, вкладки по правам, разделы админки, реестр 26 страниц, регистрация Jinja-фильтров |
| Vite/Vue-острова | `frontend/islands/staff/*.vue`, `frontend/islands/admin/*.vue`, `frontend/islands/mount.ts`, `frontend/entries/*` | Дополнительные Vue 3-острова без Nuxt для сложных экранов; шаблоны работают и без них |
| Общие клиентские модули | `frontend/shared/*`, `frontend/charts/*` | Чистые TS-модули (Москва, Telegram, Mini App, права, оценки, анкета, графики) и тесты `node:test` |
| Тесты | `app/tests/test_staff_web.py`, `frontend/charts/chart.test.ts`, `frontend/shared/*.test.ts`, `frontend/e2e/staff/cabinet.spec.ts` | Рендер всех 26 шаблонов, права/вкладки, графики, контракты JS, 375 px; Playwright-сценарий staff — для стенда с синтетической БД |
| Документация | `docs/frontend-staff.md`, `docs/visual-baseline/staff/README.md` | Интеграция, матрица экранов, визуальный baseline |

После интеграции: маршруты `GET /staff/**` и `/tg` подключены в `app/main.py`
через `app/web/staff_pages.py`; `app/web/staff.py` остаётся реестром и
хелперами (он также используется шаблонами и тестами). `app/models` и
`alembic` не изменялись.

## 2. Карта 26 страниц

| URL | Шаблон | Право/условие (клиентская подсказка; сервер проверяет повторно) |
|---|---|---|
| `/staff` | `staff/index.html.j2` | `applications.review`; без него редирект на `/staff/all`, `/staff/stages` или `/cabinet` |
| `/staff/all` | `staff/all.html.j2` | `applications.view_all` |
| `/staff/applications/{id}` | `staff/applications/[id].html.j2` | назначена мастеру или `applications.view_all` |
| `/staff/homework` | `staff/homework.html.j2` | `applications.review` или `applications.view_all` |
| `/staff/assessment` | `staff/assessment/index.html.j2` | `applications.review` или `applications.assign` |
| `/staff/assessment/{id}` | `staff/assessment/[id].html.j2` | эксперт подгруппы, `assign` или `view_all` |
| `/staff/assessment/session/{id}` | `staff/assessment/session/[id].html.j2` | `applications.assign` или `view_all` |
| `/staff/assessment/non-attendance` | `staff/assessment/non-attendance.html.j2` | `applications.assign` или `view_all` |
| `/staff/interviews` | `staff/interviews.html.j2` | организатор; управление — `interviews.manage` |
| `/staff/decisions` | `staff/decisions.html.j2` | `applications.decide` |
| `/staff/dashboards` | `staff/dashboards.html.j2` | `dashboards.view` |
| `/staff/messages` | `staff/messages.html.j2` | `messages.reply` |
| `/staff/me` | `staff/me.html.j2` | организатор |
| `/staff/stages` | `staff/stages.html.j2` | `stages.manage` |
| `/staff/admin` | `staff/admin/index.html.j2` | любое из прав админки |
| `/staff/admin/people` | `staff/admin/people.html.j2` | `users.manage` |
| `/staff/admin/roles` | `staff/admin/roles.html.j2` | `roles.manage` или `users.manage` |
| `/staff/admin/forms` | `staff/admin/forms.html.j2` | `forms.manage` |
| `/staff/admin/forms-preview` | `staff/admin/forms-preview.html.j2` | `forms.manage` |
| `/staff/admin/guide` | `staff/admin/guide.html.j2` | `forms.manage` |
| `/staff/admin/broadcast` | `staff/admin/broadcast.html.j2` | `notifications.broadcast` |
| `/staff/admin/site` | `staff/admin/site.html.j2` | `content.manage` |
| `/staff/admin/quiz` | `staff/admin/quiz.html.j2` | `forms.manage` |
| `/staff/admin/audit` | `staff/admin/audit.html.j2` | `audit.view` |
| `/staff/admin/assessment-tasks` | `staff/admin/assessment-tasks.html.j2` | `forms.manage` |
| `/tg` | `tg/index.html.j2` | публичная оболочка Mini App, вход по `initData` |

Машинный реестр тех же страниц — `app.web.staff.STAFF_PAGES`
(`page_for_url`, `can_access`, `nav_tabs`, `admin_sections`).

## 3. Как встроить

### 3.1 Jinja2-окружение

Интегратор создаёт обычное Jinja2-окружение тикета 27 и один раз
регистрирует фильтры/глобалы тикета 29:

```python
from app.web.staff import register_staff_filters

register_staff_filters(env)  # msk_*, format_*, nice_scale, nav_tabs, admin_sections, staff_asset…
```

Либо использует отдельное окружение для превью/тестов:

```python
from app.web.staff import create_staff_environment, render_staff_page

html = render_staff_page("staff/dashboards.html.j2", {"user": ..., "nav": ..., "data": payload})
```

`staff_asset(name)` по умолчанию возвращает `/static/staff/{name}`. Чтобы
отдать хешированные файлы Vite, переопределите глобал `staff_asset` в
окружении или передайте в контекст шаблона `vite_staff_css`, `vite_staff_js`,
`vite_tg_css`, `vite_tg_js` — `staff/base.html.j2` и `tg/index.html.j2`
предпочитают их.

### 3.2 Контекст страницы

Каждая страница ждёт словарь, совпадающий по полям с ответом
соответствующего API (сериализация через `json_ready`/`tojson`):

- общее: `user` (`CurrentUser`), `nav` (ответ `/api/staff/nav`),
  `current_path` (текущий путь для активной вкладки), `page_title`;
- `/staff`: `summary` (`/api/staff/applications?scope=mine`, только `counts`),
  `list` (полный `ListResult`), `filter`, `q`, `faculty`;
- `/staff/applications/{id}`: `data` = ответ
  `/api/staff/applications/{id}` (`card`, `stage`, `canEdit`, `canAssign`,
  `scope`, `guide`, `prev`, `next`), дополнительно `history`
  (`/api/staff/applications/{id}/history`, если не передан — шаблон лениво
  запрашивает его из браузера), `colleagues`, `reviewers`,
  `can_message`, `can_manage_interviews`;
- `/staff/assessment`: `data` = ответ `/api/staff/assessment`;
- `/staff/assessment/{id}`: `data` = ответ `/api/staff/assessment/{id}`,
  `selected` из `?m=`;
- `/staff/assessment/session/{id}`: `data` = ответ
  `/api/staff/assessment/session/{id}`;
- `/staff/interviews`: `data` = `{slots}` из `/api/staff/interviews`,
  `pool` = `/api/staff/interviewers`, `nav`, параметры фильтров `faculty`,
  `campus`, `master`, `only_mine`, `show_archived`, `initial_date`;
- `/staff/decisions`: `data` = `{rows}` из `/api/staff/decisions`, фильтры
  `faculty`, `participation`, `sort`;
- `/staff/dashboards`: `data` = полный ответ `/api/staff/dashboards`,
  фильтры `faculty`, `course`, `source`, `day`, `building`, `master`,
  `from`, `to`, `assessment_day`, `interview_day`, `quality_stage`,
  `review_stage`, `cumulative`, `updated_at`, `tomorrow`, `day_after`;
- `/staff/messages`: `list` из `/api/staff/messages`, `q`, `thread_id`,
  `thread` из `/api/staff/messages/{id}` (если не передан — загружается из
  браузера);
- `/staff/me`: `data` из `/api/staff/me`;
- `/staff/stages`: `data` из `/api/staff/stages`;
- `/staff/admin/people`: `data` из `/api/admin/people`, `roles` из
  `/api/admin/roles`, `q`, `scope`;
- `/staff/admin/roles`: `data` из `/api/admin/roles`;
- `/staff/admin/forms` и `forms-preview`: `data` из `/api/admin/forms`;
- `/staff/admin/guide`: `data` из `/api/admin/interview-guide`;
- `/staff/admin/broadcast`: `segment`, `preview` из
  `/api/admin/broadcast/preview`;
- `/staff/admin/site`: `data` из `/api/admin/site` (`content`, `defaults`,
  `images`);
- `/staff/admin/quiz`: `results` из `/api/admin/quiz/results` и `quiz` из
  `/api/admin/quiz`;
- `/staff/admin/audit`: `data` из `/api/admin/audit`, `group`;
- `/staff/admin/assessment-tasks`: `data` из `/api/admin/assessment-tasks`;
- `/tg`: контекст не обязателен.

Для ошибок 403/404 предусмотрен отдельный шаблон `staff/error.html.j2`
(контекст: `error_status`, `error_message`, `user`, `nav`).

### 3.3 Маршруты страниц

Обработчики реализованы в `app/web/staff_pages.py` (`router`) и подключены в
`app/main.py` после `include_web(app)`; они проверяют сессию,
`mustChangePassword`, `isStaff` и право из `STAFF_PAGES`, собирают контекст из
тех же сервисов, что и JSON API, и рендерят шаблоны в общем Jinja-окружении
тикета 27. Логика доступа повторяет Nuxt-middleware и серверные проверки;
упрощённая схема обработчика:

```python
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from app.web.staff import STAFF_PAGES, create_staff_environment, page_for_url


def staff_page(request: Request, path: str, context: dict):
    user = request.state.user  # из тикета 05
    if user is None:
        return RedirectResponse(f"/login?from={request.url.path}", status_code=303)
    if not user.is_staff:
        return RedirectResponse("/cabinet", status_code=303)
    if user.must_change_password:
        return RedirectResponse("/password", status_code=303)
    # 403/редиректы по правам — по STAFF_PAGES и nav_tabs/can_access
    template = page_for_url(path)["template"]
    html = create_staff_environment().get_template(template).render(**context)
    return HTMLResponse(html, headers={"X-Robots-Tag": "noindex"})
```

Для `/tg` сессия не требуется; сервер отдаёт `tg/index.html.j2` с
заголовком `X-Robots-Tag: noindex`. Проверка `initData` выполняется
`POST /api/auth/telegram-miniapp` (тикет 07); неверная подпись показывается
экраном ошибки с кнопкой «Попробовать ещё раз».

## 4. Поведение клиента

`app/static/staff/staff.js` (ES-модуль без зависимостей):

- **Действия форм** `data-action`: JSON из полей (включая вложенные
  `questions[consent]`, `levels[0][text]`, `people[items][0][...]`, массивы
  `applicationIds`, `experts`, `faculties`), `credentials: same-origin`,
  блокировка повторной отправки (`data-pending`), тост/уведомление об успехе
  через `sessionStorage` после перезагрузки, ошибка не скрывается успехом.
- **Ошибки**: сеть — «Нет связи с сайтом. Проверьте интернет.»; 401 —
  редирект на `/login?from=…`; 403 — серверный русский текст или
  «Недостаточно прав для этого действия.»; 409/сообщение об устаревшей
  версии — предложение «Перезагрузить страницу»; 500 — общий текст без
  подробностей.
- **Подтверждения**: `data-confirm` у форм/кнопок открывает
  `<dialog aria-labelledby>` с «Отмена»/«Подтвердить»; опасные действия
  (удаление слота/сбора/группы/роли/организатора, рассылка, возврат без
  сохранения, перевод из резерва) подтверждаются.
- **Автосохранение**: `data-autosave-url` с `data-autosave-body` и полем —
  очередь по ключу строго последовательная, задержка 500 мс, состояние в
  `[data-save-status]`, предупреждение `beforeunload` и `flush` при уходе.
  Оценка (`ReviewPanel`), сценарий собеса и комментарии ЦО сохраняются сами;
  кнопки баллов отправляют `/api/staff/reviews/score` и пересчитывают итог.
- **Опросы**: заметки ЦО и сценарий — раз в 2 с, переписка — раз в 10 с,
  дашборд — раз в 30 с, только при видимой вкладке; чужие правки видны без
  перезагрузки, черновик своей ячейки не затирается.
- **Фильтры**: `data-query-param`/`data-search-debounce` сохраняют query
  (`faculty`, `q`, `filter`, `sort`, `from`, `to`, `master` и др.).
- **Графики**: SVG рендерится сервером (Jinja-макросы), `staff.js`
  добавляет наведение, стрелки ←/→, Home/End, Escape, подсказку в
  `role="status" aria-live="polite"`; под каждым графиком `<details>` с
  таблицей данных. Одна ось, скруглённая вершина столбиков, легенда, палитра
  бренда.
- **Формы сайта**: вложенный JSON, загрузка фото (`POST
  /api/admin/site/images`), добавление/удаление/перестановка пунктов,
  валидация до отправки, индикатор несохранённых изменений и подтверждение
  ухода.
- **Рассылки**: предпросмотр числа получателей, варианты опроса явки,
  вопросы анкеты участника, подтверждение перед отправкой, результаты
  последнего опроса.

## 5. Доступность и 375 px

- Один `h1` на страницу, `aria-label` у навигаций, `aria-current="page"` у
  активной вкладки, `role="tablist"/"tab"`, `aria-pressed` у решений/явки,
  `aria-expanded` у раскрывашек, `role="radiogroup"` у шкал и режимов,
  `aria-live="polite"` у статусов и подсказок.
- Фокус-кольца `:focus-visible`, минимальная высота кнопок/полей 44–48 px,
  скрытые подписи `sr-only`, `prefers-reduced-motion` отключает анимации.
- `body { overflow-x: hidden }`, таблицы и вкладки прокручиваются внутри
  своих контейнеров (`.table-wrap`, `.staff-tabs`, `.tablist`), на 375 px
  сетки складываются в одну колонку, шапка скрывает текст имени,
  мессенджер показывает список и переписку по очереди.

## 6. Mini App `/tg`

`app/templates/tg/index.html.j2` + `app/static/staff/tg.js`:

- `inTelegram()` по SDK/hash/sessionStorage; SDK `telegram-web-app.js`
  грузится только внутри Telegram;
- `initData` забирается из hash до загрузки SDK и сохраняется в
  `sessionStorage["sha:tg-init-data"]`, затем `ready()` и `expand()`;
- `POST /api/auth/telegram-miniapp` с `{initData}`; ошибка подписи/сети
  показывается экраном `data-tg-state="message"` с retry; вне Telegram —
  `data-tg-state="outside"` со ссылкой на `/login`;
- после входа `GET /api/session`; `mustChangePassword` → `/password`;
  `allows_write_to_pm === false` → `requestWriteAccess` (с таймаутом 4 с);
- `?to=` (только внутренний путь, не `//`, не `\`, не control chars, не
  `/tg…`) и `?screen=test|site`; иначе экран выбора «Тест про ША» / «Сайт и
  личный кабинет»;
- работает в Telegram iOS/Android/desktop и во фрейме; cookie —
  `SameSite=None` на HTTPS (тикет 05).

## 7. Тесты и проверки

Общая проверка в репозитории (так же в CI):

```bash
cd frontend && npm ci && npm run typecheck && npm test && npm run build
uv run ruff check . && uv run ruff format --check . && uv run mypy app
uv run pytest app/tests/test_staff_web.py app/tests/test_candidate_pages.py
```

- `frontend/charts/chart.test.ts` и `frontend/shared/*.test.ts` — 24 теста
  `node --test` (оси/округление/разрывы/числа/Москва/Mini App/Telegram/права/
  оценки);
- `app/tests/test_staff_web.py` — рендер всех 26 шаблонов, права вкладок,
  экранирование, доступность графиков, контракты `staff.js`/`tg.js`, 375 px;
- `frontend/e2e/staff/cabinet.spec.ts` — Playwright-сценарии организатора
  против стенда с синтетической БД (`@demo.local`, демо-сид/`DEMO_MODE=true`);
  в CI сейчас запускается `frontend/e2e/cabinet` против превью-стенда.

## 8. Что осталось / открытые вопросы

1. **Маршруты страниц** — подключены (`app/web/staff_pages.py` в
   `app/main.py`); серверные проверки 200/редирект/403 выполняются тестами и
   интеграционной приёмкой на тестовой БД.
2. **Общий каркас 27** — `staff/base.html.j2` остаётся собственным каркасом
   staff-страниц; он использует общий `asset_url`/`vite_entry` и общий
   веб-слой, замена наследованием `base.html.j2` не обязательна.
3. **Vue-острова** — ключевые компоненты перенесены (оценка, заметки ЦО,
   сценарий, список анкет, ЦО-формы, собеседования, чат, формы админки);
   остальные экраны работают как Jinja + `staff.js`. `npm run build`
   собирает вход `staff` вместе с остальными; `frontend/package-lock.json`
   зафиксирован.
4. **Playwright/скриншоты и реальный Telegram** — сценарий
   `frontend/e2e/staff/cabinet.spec.ts` и матрица baseline готовы; прогон на
   стенде с демо-БД, снятие скриншотов и ручная проверка реального Telegram
   остаются на приёмку (тикет 30).
5. **Старые хешированные чанки** — раздаются веб-слоем из
   `LEGACY_PUBLIC_DIR`/`legacy-public` (см. `docs/reference/pwa.md` и
   `docs/deploy.md`), не входят в образ и монтируются read-only на сервере.
