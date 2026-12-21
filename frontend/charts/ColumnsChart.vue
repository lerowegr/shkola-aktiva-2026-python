<script setup lang="ts">
import { computed, ref } from "vue";
import { columnPath, formatCount, niceScale } from "./chart.ts";

interface Series {
  name: string;
  color: string;
  values: number[];
}

const props = withDefaults(
  defineProps<{
    labels: string[];
    series: Series[];
    caption: string;
    stacked?: boolean;
  }>(),
  { stacked: true },
);

const WIDTH = 640;
const HEIGHT = 220;
const PAD = { top: 22, right: 12, bottom: 30, left: 36 };
const plotW = WIDTH - PAD.left - PAD.right;
const plotH = HEIGHT - PAD.top - PAD.bottom;

const active = ref<number | null>(null);

const valueAt = (item: Series, index: number) => {
  const value = item.values[index];
  return value === null || value === undefined || !Number.isFinite(value) ? 0 : value;
};
const totals = computed(() =>
  props.labels.map((_, index) =>
    props.stacked
      ? props.series.reduce((sum, item) => sum + valueAt(item, index), 0)
      : Math.max(0, ...props.series.map((item) => valueAt(item, index))),
  ),
);
const scale = computed(() => niceScale(Math.max(0, ...totals.value)));
const band = computed(() => plotW / Math.max(1, props.labels.length));
const barWidth = computed(() => {
  const raw = props.stacked ? Math.min(36, band.value - 6) : Math.min(22, band.value / Math.max(1, props.series.length) - 3);
  return Math.max(2, raw);
});
const y = (value: number) => PAD.top + plotH - (value / scale.value.max) * plotH;
const center = (index: number) => PAD.left + band.value * (index + 0.5);

const columns = computed(() =>
  props.labels.map((_, index) => {
    let base = PAD.top + plotH;
    const segments: { x: number; y: number; width: number; height: number; color: string; top: boolean }[] = [];
    if (props.stacked) {
      const values = props.series.map((item) => valueAt(item, index));
      const topIndex = values.reduce((last, value, i) => (value > 0 ? i : last), -1);
      props.series.forEach((item, i) => {
        const value = values[i] ?? 0;
        if (value <= 0) return;
        const height = (value / scale.value.max) * plotH;
        segments.push({ x: center(index) - barWidth.value / 2, y: base - height, width: barWidth.value, height, color: item.color, top: i === topIndex });
        base -= height;
      });
    } else {
      const groupW = Math.min(band.value - 8, props.series.length * 22);
      const bw = Math.max(3, groupW / Math.max(1, props.series.length));
      const gx = PAD.left + band.value * index + (band.value - groupW) / 2;
      props.series.forEach((item, i) => {
        const value = valueAt(item, index);
        if (value <= 0) return;
        const height = (value / scale.value.max) * plotH;
        segments.push({ x: gx + bw * i, y: PAD.top + plotH - height, width: Math.max(1, bw - 2), height, color: item.color, top: true });
      });
    }
    return segments;
  }),
);

function activate(index: number) {
  active.value = Math.max(0, Math.min(props.labels.length - 1, index));
}
function peak(): number {
  const index = totals.value.indexOf(Math.max(...totals.value));
  return index < 0 ? 0 : index;
}
function onKey(event: KeyboardEvent) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Home") return activate(0);
  if (event.key === "End") return activate(props.labels.length - 1);
  activate((active.value ?? peak()) + (event.key === "ArrowLeft" ? -1 : 1));
}
const tipStyle = computed(() => {
  if (active.value === null) return {};
  const at = center(active.value);
  return at > WIDTH / 2 ? { right: `${Math.max(4, WIDTH - at + 10)}px` } : { left: `${at + 10}px` };
});
</script>

<template>
  <div class="chart-wrap">
    <ul class="chart-legend">
      <li v-for="item in series" :key="item.name">
        <span class="chart-swatch" :style="{ background: item.color }" aria-hidden="true"></span>{{ item.name }}
      </li>
    </ul>
    <div class="chart-canvas" :style="{ height: `${HEIGHT}px` }">
      <svg
        class="chart-svg"
        :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
        width="100%"
        :height="HEIGHT"
        preserveAspectRatio="none"
        tabindex="0"
        role="img"
        :aria-label="caption"
        @pointerleave="active = null"
        @focus="activate(peak())"
        @blur="active = null"
        @keydown="onKey"
      >
        <title>{{ caption }}</title>
        <g class="chart-grid">
          <template v-for="tick in scale.ticks" :key="tick">
            <line :x1="PAD.left" :x2="WIDTH - PAD.right" :y1="y(tick)" :y2="y(tick)" />
            <text :x="PAD.left - 6" :y="y(tick) + 4" text-anchor="end">{{ formatCount(tick) }}</text>
          </template>
        </g>
        <template v-for="(segments, i) in columns" :key="i">
          <template v-for="(segment, j) in segments" :key="j">
            <path
              v-if="segment.top"
              class="chart-bar"
              :d="columnPath(segment.x, segment.y, segment.width, segment.height)"
              :fill="segment.color"
              :opacity="active === null || active === i ? 1 : 0.35"
            />
            <rect
              v-else
              class="chart-bar"
              :x="segment.x"
              :y="segment.y"
              :width="segment.width"
              :height="segment.height"
              :fill="segment.color"
              :opacity="active === null || active === i ? 1 : 0.35"
            />
          </template>
          <rect
            class="chart-hit"
            :x="PAD.left + band * i"
            :y="PAD.top"
            :width="band"
            :height="plotH"
            fill="transparent"
            @pointerenter="activate(i)"
          />
          <text v-if="i === 0 || i === labels.length - 1 || labels.length <= 8" class="chart-axis-label" :x="center(i)" :y="HEIGHT - 8" text-anchor="middle">
            {{ labels[i] }}
          </text>
        </template>
      </svg>
      <div v-if="active !== null" class="chart-tip" :style="tipStyle" role="status" aria-live="polite">
        <p class="muted">{{ labels[active] }}</p>
        <p v-for="item in series" :key="item.name" class="chart-tip-row">
          <span class="chart-tip-swatch" :style="{ background: item.color }" aria-hidden="true"></span>
          <strong>{{ formatCount(valueAt(item, active)) }}</strong>
          <span class="muted">{{ item.name }}</span>
        </p>
      </div>
    </div>
    <details class="chart-table">
      <summary>Таблица данных: {{ caption }}</summary>
      <div class="table-wrap" role="region" :aria-label="`Таблица: ${caption}`" tabindex="0">
        <table>
          <caption>{{ caption }}</caption>
          <thead>
            <tr>
              <th scope="col">День</th>
              <th v-for="item in series" :key="item.name" scope="col" class="num">{{ item.name }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(label, i) in labels" :key="label">
              <th scope="row">{{ label }}</th>
              <td v-for="item in series" :key="item.name" class="num">{{ formatCount(valueAt(item, i)) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
