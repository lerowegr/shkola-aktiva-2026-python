# Дашборды и административные выгрузки

Перенос тикета 26 (исходник — Nuxt/Prisma: `lib/dashboards.ts`, `lib/dashboards-export.ts`,
`lib/applications/final-export.ts`, `lib/interviews/candidate-export.ts`,
`lib/participation/export.ts`, `lib/games/sha-test*.ts`).

## Модули

| Модуль | Назначение |
|---|---|
| `app/services/reporting/timefmt.py` | московские дни/время, `round_js`/`round1`/`median`/`mean1`/`pct_round`, сортировка `localeCompare("ru")` |
| `app/services/dashboards.py` | все отчёты дашбордов и сборка `dashboard_payload` |
| `app/services/dashboards_export.py` | 14 CSV-отчётов дашбордов (`DASHBOARD_REPORTS`, `dashboard_csv`) |
| `app/services/exports/common.py` | `csv_cell`, `csv_value`, `safe_export_cell`, `bot_when`, `telegram_page`, XLSX-стили |
| `app/services/exports/candidate_export.py` | 11 подробных листов XLSX (`candidate_export_file`) |
| `app/services/exports/final_lists.py` | итоговые XLSX «Берём»/«Резерв» (`final_decision_export_file`) |
| `app/services/exports/selection.py` | CSV выборок `completed`/`participation` |
| `app/services/exports/quiz.py` | «Тест про ША»: `grade`, `read_answers`, `test_stats`, `test_rows`, `test_overview`, `quiz_results_csv` |
| `app/api/staff/dashboards.py` | `GET /api/staff/dashboards`, `GET /api/staff/dashboards/export` |
| `app/api/staff/decisions_exports.py` | `GET /api/staff/decisions/export`, `/selection.csv`, `/participation-scan` |
| `app/api/admin/quiz_results.py` | `GET /api/admin/quiz/results`, `/results.csv` |

## Подключение роутеров

```python
from app.api.admin.quiz_results import router as quiz_results_router
from app.api.staff.dashboards import router as dashboards_router
from app.api.staff.decisions_exports import router as decisions_exports_router

app.include_router(dashboards_router)
app.include_router(quiz_results_router)
app.include_router(decisions_exports_router)

# ВНИМАНИЕ: в app/api/decisions.py и app/api/participation.py остались
# старые обработчики тех же путей (/api/staff/decisions/export,
# /selection.csv, /participation-scan). Либо удалите их, либо
# подключайте decisions_exports_router РАНЬШЕ этих роутеров.
```

## Правила расчётов

- Время в БД — naive UTC. Московский день: `msk_day_key` через
  `Europe/Moscow`; границы дня `msk_day_range(day)` = `[00:00+03:00, +24ч)`.
- Сырые SQL (`daily`, `deliveries`, `engagement.daily.solvers7`) используют
  `("createdAt" AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Moscow'` и
  bind-параметры; `bigint` приводится к `int`.
- Округление как JS `Math.round`: `floor(x + 0.5)`; средние/медианы — один
  знак; `finalScores.mean` и `pct_round` — по правилам исходника.
- `deliveries` не фильтруется по сезону (как в исходнике).
- В `flow`/`faculties` CSV период всегда по умолчанию — 30 дней до `now`,
  параметры `from`/`to` страницы не передаются.

## Формат выгрузок

- CSV дашбордов: BOM, `;`, `\r\n`, завершающий `\r\n`, кавычки только при
  `"`, `;`, `\n`; без защиты от формул (поведение исходника).
- CSV выборок и теста: BOM, `;`, `\r\n`; `csvValue` (выборки) и `csvCell`
  (тест) обезвреживают формулы; `selection.csv` дополнительно превращает
  boolean в `Да`/`Нет` и массивы в `", "`.
- XLSX: `safe_export_cell` очищает управляющие символы и добавляет `'` перед
  `= + - @`; закрепление `C2`, автофильтр, шапка `FF242424`/белый жирный,
  зебра `FFF6F7FA`, ширины из исходника. `finalDecisionExportFile` пишет
  «Берём»/«Резерв» и вызывает `candidateExportFile` для 11 подробных листов.

## Права и аудит

- `dashboards.view` — `/api/staff/dashboards`, `/export` (без аудита).
- `applications.decide` — `/decisions/export` (аудит `decision.export`,
  `{passed, reserve}`), `/selection.csv` (аудит `decision.export`,
  `{kind, count}`), `/participation-scan` (аудит `participation.scan.download`).
- `forms.manage` — `/api/admin/quiz/results` (`canExport = can(user, "applications.view_all")`);
  `applications.view_all` — `/api/admin/quiz/results.csv` (аудит `quiz.export`, `{rows}`).
