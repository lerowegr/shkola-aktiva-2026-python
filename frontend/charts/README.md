# Графики тикетов 26/29

- `chart.ts` — чистые функции без DOM: `niceScale`, `formatCount`,
  `formatScore`, `formatDelta`, `percentOf`, `columnPath`, `linePath`
  (разрывы на пропусках), `xTicks`, `clamp`.
- `chart.test.ts` — тесты осей, округления, разрывов, форматирования.
- `ColumnsChart.vue`, `LineChart.vue` — Vue-острова для дашбордов (если
  интегратор собирает Vite); серверные SVG-графики с той же геометрией и
  доступностью лежат в `app/templates/staff/_charts.html.j2`, а подсказки
  наведения/клавиатуры — в `app/static/staff/staff.js`.

Правила доступности: одна ось, тонкие столбики со скруглённой вершиной,
легенда при двух и более рядах, подсказка наведением и с клавиатуры
(`tabindex="0"`, `role="img"`, `aria-label`, `role="status"`), таблица
данных под каждым графиком, цвета из бренд-палитры.
