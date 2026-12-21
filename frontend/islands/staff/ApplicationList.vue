<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskIsToday, mskTime, mskFormat } from "../../shared/moscow.ts";
import StatusPill from "./StatusPill.vue";
import Avatar from "./Avatar.vue";
import FacultyFilter from "./FacultyFilter.vue";
import type { FacultyFilter as FacultyFilterValue } from "../../shared/faculty.ts";

interface ListRow {
  id: string;
  name: string;
  initials: string;
  telegramUsername: string | null;
  faculty: string | null;
  submittedAt: string | null;
  reviewers: { id: string; name: string; isMe: boolean; released: boolean }[];
  mine: boolean;
  summary: { total: number | null; max: number; status: "new" | "progress" | "done" };
  missedAssessment: boolean;
  markers: string[];
}
interface ListResult {
  rows: ListRow[];
  counts: Record<"all" | "todo" | "done" | "missed", number>;
  unassigned: number;
  faculties: Record<string, number>;
}

const props = withDefaults(defineProps<{ scope: "mine" | "all"; stage?: "APPLICATION" | "HOMEWORK" | "INTERVIEW"; initial?: ListResult | null }>(), {
  stage: "APPLICATION",
  initial: null,
});
const emit = defineEmits<{ loaded: [data: ListResult] }>();

const search = ref("");
const q = ref("");
const filter = ref<"all" | "todo" | "done" | "missed">("all");
const faculty = ref<FacultyFilterValue>("");
const data = ref<ListResult | null>(props.initial);
const pending = ref(false);
let timer: ReturnType<typeof setTimeout> | null = null;

const FILTERS = [
  { key: "all", label: "Все" },
  { key: "todo", label: "Не проверены" },
  { key: "done", label: "Проверены" },
  { key: "missed", label: "ЦО не пройден" },
] as const;

const link = (id: string) => `/staff/applications/${id}?from=${props.scope}${props.stage === "APPLICATION" ? "" : `&stage=${props.stage}`}`;
const emptyText = computed(() => {
  if (q.value) return "Никого не нашли. Проверьте написание.";
  if (faculty.value) return "С этого факультета здесь никого нет.";
  if (filter.value === "missed") return "Нет кандидатов с пометкой «ЦО не пройден».";
  if (filter.value === "todo") return "Всё проверено 🎉";
  if (props.stage === "HOMEWORK") return "Работ пока нет.";
  return "Анкет пока нет.";
});

async function refresh(): Promise<void> {
  pending.value = true;
  const params = new URLSearchParams({ scope: props.scope, filter: filter.value, q: q.value, stage: props.stage, faculty: faculty.value });
  const result = await apiFetch<ListResult>(`/api/staff/applications?${params.toString()}`, { method: "GET", redirectOn401: false });
  pending.value = false;
  if (result.ok) {
    data.value = result.data as unknown as ListResult;
    emit("loaded", data.value);
  }
}

watch(search, (value) => {
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => {
    q.value = value.trim();
    void refresh();
  }, 250);
});
watch([filter, faculty], () => void refresh());
watch(
  () => props.stage,
  () => void refresh(),
);
onMounted(() => {
  if (!props.initial) void refresh();
});

defineExpose({ refresh });
</script>

<template>
  <section class="card card--flush">
    <div class="app-list-toolbar">
      <div class="filter-bar">
        <label class="search-box">
          <span class="sr-only">Поиск</span>
          <input v-model="search" type="search" class="input" placeholder="ФИО, студбилет или Telegram" aria-label="Поиск по анкетам" />
        </label>
        <FacultyFilter v-model="faculty" :counts="data?.faculties" />
      </div>
      <div class="tablist" role="tablist" aria-label="Фильтр по проверке">
        <button
          v-for="item in FILTERS"
          :key="item.key"
          type="button"
          role="tab"
          class="tab"
          :aria-selected="filter === item.key"
          @click="filter = item.key"
        >
          {{ item.label }} <span class="tab-count">{{ data?.counts[item.key] ?? 0 }}</span>
        </button>
      </div>
    </div>
    <p class="item-meta app-list-hint">Во вкладке «Все» — все анкеты выбранного списка и факультета. Пометка «ЦО не пройден» не ограничивает оценку.</p>
    <ul class="app-list-rows" :aria-busy="pending">
      <li v-for="row in data?.rows ?? []" :key="row.id">
        <a class="app-row" :class="{ 'item-mine': row.mine }" :href="link(row.id)">
          <span class="item-main">
            <Avatar :seed="row.id" :text="row.initials" />
            <span class="min-w-0">
              <span class="item-title block truncate">{{ row.name }}</span>
              <span v-if="row.missedAssessment" class="text-danger xs block">ЦО не пройден</span>
              <span class="item-meta block truncate">{{ [row.faculty, row.telegramUsername ? `@${row.telegramUsername}` : null].filter(Boolean).join(" · ") }}</span>
            </span>
          </span>
          <span class="app-row-mobile-status"><StatusPill :status="row.summary.status" /></span>
          <span v-if="scope === 'all'" class="app-row-reviewers">
            <template v-if="row.reviewers.length">
              <span class="muted">Проверяет:</span>
              <span class="truncate">{{ row.reviewers.map((reviewer) => reviewer.name).join(", ") }}</span>
              <span v-if="row.mine" class="tag tag--green">вы</span>
            </template>
            <span v-else class="text-danger">Не распределена</span>
          </span>
          <span class="app-row-scores">
            <span class="small"><b>{{ row.summary.total ?? "—" }}</b><span class="muted"> / {{ row.summary.max }}</span></span>
            <span v-if="row.markers.length" class="row" style="gap: 0.25rem">
              <span v-for="marker in row.markers" :key="marker" class="tag">{{ marker }}</span>
            </span>
          </span>
          <span class="app-row-status"><StatusPill :status="row.summary.status" /></span>
        </a>
      </li>
      <li v-if="data && data.rows.length === 0" class="empty-state" style="border: 0; border-radius: 0">{{ emptyText }}</li>
    </ul>
  </section>
</template>
