<script setup lang="ts">
import { computed, ref } from "vue";
import { formatCount, linePath, niceScale, valueAt } from "./chart.ts";

interface Series {
  name: string;
  color: string;
  values: (number | null)[];
}

const props = defineProps<{ labels: string[]; series: Series[]; caption: string }>();

const WIDTH = 640;
const HEIGHT = 220;
const PAD = { top: 14, right: 12, bottom: 30, left: 38 };
const plotW = WIDTH - PAD.left - PAD.right;
const plotH = HEIGHT - PAD.top - PAD.bottom;

const active = ref<number | null>(null);
const maximum = computed(() => Math.max(0, ...props.series.flatMap((item) => item.values.map((value) => (typeof value === "number" && Number.isFinite(value) ? value : 0)))));
const scale = computed(() => niceScale(maximum.value));
const x = (index: number) => PAD.left + (props.labels.length <= 1 ? plotW / 2 : (index / (props.labels.length - 1)) * plotW);
const y = (value: number) => PAD.top + plotH - (value / scale.value.max) * plotH;

const paths = computed(() => props.series.map((item) => linePath(item.values, x, y)));
const activate = (index: number) => {
  active.value = Math.max(0, Math.min(props.labels.length - 1, index));
};
function onMove(event: PointerEvent) {
  const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
  if (!rect.width) return;
  activate(Math.round(((event.clientX - rect.left) / rect.width) * (props.labels.length - 1)));
}
function onKey(event: KeyboardEvent) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Home") return activate(0);
  if (event.key === "End") return activate(props.labels.length - 1);
  activate((active.value ?? props.labels.length - 1) + (event.key === "ArrowLeft" ? -1 : 1));
}
const tipStyle = computed(() => {
  if (active.value === null) return {};
  const at = x(active.value);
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
        @pointermove="onMove"
        @pointerleave="active = null"
        @focus="activate(labels.length - 1)"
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
        <path v-for="(item, i) in series" :key="item.name" class="chart-line" :d="paths[i]" fill="none" :stroke="item.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
        <g v-if="active !== null" class="chart-focus" aria-hidden="true">
          <line :x1="x(active)" :x2="x(active)" :y1="PAD.top" :y2="PAD.top + plotH" />
          <circle v-for="item in series" :key="item.name" :cx="x(active)" :cy="y(valueAt(item.values, active))" r="4" :fill="item.color" stroke="var(--color-card)" stroke-width="2" />
        </g>
        <template v-for="(label, i) in labels" :key="i">
          <rect
            class="chart-hit"
            :x="PAD.left + (plotW / Math.max(1, labels.length)) * i"
            :y="PAD.top"
            :width="plotW / Math.max(1, labels.length)"
            :height="plotH"
            fill="transparent"
            @pointerenter="activate(i)"
          />
          <text v-if="i === 0 || i === labels.length - 1 || labels.length <= 8" class="chart-axis-label" :x="x(i)" :y="HEIGHT - 8" :text-anchor="i === 0 ? 'start' : i === labels.length - 1 ? 'end' : 'middle'">
            {{ label }}
          </text>
        </template>
      </svg>
      <div v-if="active !== null" class="chart-tip" :style="tipStyle" role="status" aria-live="polite">
        <p class="muted">{{ labels[active] }}</p>
        <p v-for="item in series" :key="item.name" class="chart-tip-row">
          <span class="chart-tip-swatch" :style="{ background: item.color }" aria-hidden="true"></span>
          <strong>{{ formatCount(valueAt(item.values, active)) }}</strong>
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
              <td v-for="item in series" :key="item.name" class="num">{{ formatCount(valueAt(item.values, i)) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
