<script setup lang="ts">
import { onMounted, ref } from "vue";
import { apiFetch } from "../../shared/api.ts";

interface HistoryReview {
  reviewer: string;
  total: number | null;
  max: number;
  percent: number | null;
  comment: string;
  criteria: { title: string; max: number; score: number | null; comment: string | null }[];
  markers: { title: string; note: string }[];
}
interface ReviewHistoryData {
  stages: { label: string; reviews: HistoryReview[] }[];
}

const props = defineProps<{ applicationId: string }>();
const data = ref<ReviewHistoryData | null>(null);
const loading = ref(true);
const error = ref(false);

onMounted(async () => {
  const result = await apiFetch<ReviewHistoryData>(`/api/staff/applications/${encodeURIComponent(props.applicationId)}/history`, { method: "GET" });
  loading.value = false;
  if (result.ok) data.value = result.data as unknown as ReviewHistoryData;
  else error.value = true;
});
</script>

<template>
  <details id="previous-reviews" open class="card">
    <summary class="strong" style="cursor: pointer">Оценки и комментарии по этапам</summary>
    <p v-if="loading" class="muted small">Загружаем оценки…</p>
    <p v-if="error" class="text-danger small">Не удалось открыть предыдущие оценки.</p>
    <div v-if="data" class="stack" style="margin-top: 0.75rem">
      <section v-for="stage in data.stages" :key="stage.label" class="stack stack--sm">
        <h3 class="font-display">{{ stage.label }}</h3>
        <p v-if="!stage.reviews.length" class="muted small">Оценок пока нет.</p>
        <article v-for="(review, i) in stage.reviews" :key="i" class="subcard">
          <p class="small strong">
            {{ review.reviewer }} · {{ review.total ?? "—" }}/{{ review.max }}
            <span v-if="review.percent !== null"> · {{ review.percent }}%</span>
            <span v-else class="muted" style="font-weight: 400"> · оценка не завершена</span>
          </p>
          <ul class="mini-list" style="margin-top: 0.5rem">
            <li v-for="(criterion, j) in review.criteria" :key="j" style="display: block">
              <p class="small">{{ criterion.title }}: <strong>{{ criterion.score ?? "—" }}/{{ criterion.max }}</strong></p>
              <p v-if="criterion.comment" class="muted small pre-line">{{ criterion.comment }}</p>
            </li>
          </ul>
          <p v-for="(marker, j) in review.markers" :key="j" class="small pre-line"><strong>{{ marker.title }}:</strong> {{ marker.note }}</p>
          <p v-if="review.comment" class="small pre-line" style="border-top: 1px solid var(--color-line); padding-top: 0.4rem; margin-top: 0.4rem">
            <strong>Комментарий:</strong> {{ review.comment }}
          </p>
        </article>
      </section>
    </div>
  </details>
</template>
