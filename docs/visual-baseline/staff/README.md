# Визуальный эталон кабинета организатора (тикет 29)

Скриншоты в этом каталоге не сняты автоматически: для них нужен поднятый
стенд с синтетической БД (`@demo.local`, `DEMO_MODE=true`) и браузер
Playwright. Перед приёмкой (тикет 30) сюда складываются эталонные снимки
синтетических данных:

| Файл | Экран | Ширина |
|---|---|---|
| `dashboard-1440.png` | `/staff/dashboards` (все секции) | 1440 |
| `dashboard-375.png` | `/staff/dashboards` (без горизонтальной прокрутки) | 375 |
| `applications-1440.png` | `/staff` и `/staff/applications/{id}` | 1440 |
| `assessment-375.png` | `/staff/assessment` и подгруппа | 375 |
| `interviews-1440.png` | `/staff/interviews` | 1440 |
| `decisions-1440.png` | `/staff/decisions` | 1440 |
| `admin-forms-1440.png` | `/staff/admin/forms` | 1440 |
| `admin-site-1440.png` | `/staff/admin/site` | 1440 |
| `tg-375.png` | `/tg` (states: loading/ready/message/outside) | 375 |

Данные — только синтетические (`@demo.local`). Проверки 375 px и
доступности графиков автоматизированы в `frontend/e2e/staff/cabinet.spec.ts`;
структурные проверки шаблонов — в `app/tests/test_staff_web.py`.
