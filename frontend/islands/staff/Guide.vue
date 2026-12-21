<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";
import { createAutosave } from "../../shared/autosave.ts";

interface Column {
  id: string;
  name: string;
  isMine: boolean;
  assigned: boolean;
}
interface NoteRow {
  questionId: string;
  authorId: string;
  note: string;
}
interface Notes {
  columns: Column[];
  notes: NoteRow[];
}
interface GuideData extends Notes {
  blocks: { block: string; items: { id: string; text: string; intro: boolean }[] }[];
}

const props = defineProps<{ guide: GuideData; applicationId: string; canWrite: boolean; myId: string | null }>();

const POLL_MS = 2000;
const TYPING_MS = 4000;
const key = (questionId: string, authorId: string) => `${questionId}:${authorId}`;

const columns = ref<Column[]>(props.guide.columns);
const notes = reactive(new Map<string, string>());
const typing = reactive(new Map<string, number>());
const drafts = reactive(new Map<string, string>());
const failed = reactive<Record<string, string | null>>({});

function absorb(data: Notes, initial = false) {
  columns.value = data.columns;
  const seen = new Set<string>();
  const now = Date.now();
  for (const row of data.notes) {
    const id = key(row.questionId, row.authorId);
    seen.add(id);
    if (!initial && notes.get(id) !== row.note) typing.set(id, now + TYPING_MS);
    notes.set(id, row.note);
  }
  for (const id of [...notes.keys()]) {
    if (seen.has(id)) continue;
    if (!initial) typing.set(id, now + TYPING_MS);
    notes.delete(id);
  }
}
absorb(props.guide, true);

for (const block of props.guide.blocks) {
  for (const item of block.items) {
    if (props.myId) drafts.set(item.id, notes.get(key(item.id, props.myId)) ?? "");
  }
}

function hasNotes(authorId: string) {
  return [...notes.keys()].some((id) => id.endsWith(`:${authorId}`));
}

const visible = computed<Column[]>(() => {
  const list = columns.value.filter(
    (column) => column.assigned || column.isMine || [...notes.keys()].some((id) => id.endsWith(`:${column.id}`)),
  );
  const shown = list.filter((column) => !column.isMine || props.canWrite || hasNotes(column.id));
  if (props.canWrite && props.myId && !shown.some((column) => column.id === props.myId)) {
    shown.push({ id: props.myId, name: "Вы", isMine: true, assigned: false });
  }
  return shown;
});

const label = (column: Column) => (column.isMine && column.name !== "Вы" ? `${column.name} (вы)` : column.name);
const legend = computed(() => {
  const list = visible.value;
  if (list.length === 2) return `Записи мастеров: ${label(list[0]!)}, ${label(list[1]!)}. Комментарии прежнего мастера сохраняются после переноса. Кандидат этого не видит.`;
  if (list.length > 2) return `Сохранённые записи мастеров: ${list.map(label).join(", ")}. Каждый редактирует только свои комментарии. Кандидат этого не видит.`;
  return "Сценарий заполняет мастер собеседования. Комментарии сохраняются автоматически. Кандидат этого не видит.";
});
const gridClass = computed(() =>
  visible.value.length >= 3 ? "note-grid--3" : visible.value.length === 2 ? "note-grid--2" : "",
);

const now = ref(Date.now());
let timer: ReturnType<typeof setInterval> | null = null;
let polling = false;

// Опрос по правильному URL с applicationId.
async function pollNotes() {
  now.value = Date.now();
  if (polling || document.visibilityState !== "visible") return;
  polling = true;
  try {
    const result = await apiFetch<Notes>(`/api/staff/interviews/notes?applicationId=${encodeURIComponent(props.applicationId)}`, {
      method: "GET",
      redirectOn401: false,
    });
    if (result.ok) absorb(result.data as unknown as Notes);
  } catch {
    // Сеть моргнула — заберём на следующем круге.
  } finally {
    polling = false;
  }
}
void poll;

onMounted(() => {
  timer = setInterval(pollNotes, POLL_MS);
});

const autosave = createAutosave({
  delay: 300,
  onChange: (state, error) => {
    if (state === "error" && error) failed["_global"] = error;
  },
});

async function persist(questionId: string, value: string): Promise<ActionResult> {
  const response = await apiFetch<ActionResult>("/api/staff/interviews/note", {
    method: "POST",
    body: { applicationId: props.applicationId, questionId, note: value },
  });
  const result: ActionResult = response.ok ? response.data : { ok: false, message: response.data.message || "Не сохранилось." };
  failed[questionId] = result.ok ? null : (result.message ?? "Не сохранилось.");
  if (result.ok && props.myId) {
    if (value.trim()) notes.set(key(questionId, props.myId), value);
    else notes.delete(key(questionId, props.myId));
  }
  return result;
}

function onInput(questionId: string, value: string) {
  drafts.set(questionId, value);
  autosave.schedule(questionId, () => persist(questionId, value));
}

onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
  void autosave.flush();
});

function isTyping(questionId: string, authorId: string) {
  return (typing.get(key(questionId, authorId)) ?? 0) > now.value;
}
</script>

<template>
  <section class="stack" :data-poll-guide="applicationId">
    <div class="stack stack--sm">
      <h2 class="font-display" style="font-size: 1.5rem">Сценарий собеседования</h2>
      <p class="muted small">{{ legend }}</p>
    </div>
    <section v-for="block in guide.blocks" :key="block.block" class="card">
      <h3 class="font-display" style="font-size: 1.3rem">{{ block.block }}</h3>
      <div v-for="item in block.items" :key="item.id" class="stack stack--sm">
        <p class="small strong pre-line">{{ item.text }}</p>
        <div v-if="!item.intro && visible.length" class="note-grid" :class="gridClass">
          <div v-for="column in visible" :key="column.id" class="note-cell" :class="column.isMine && canWrite ? 'is-mine' : ''">
            <p class="note-meta">
              <span class="strong">{{ label(column) }}</span>
              <span v-if="!column.isMine && isTyping(item.id, column.id)" class="typing" aria-live="polite">пишет…</span>
            </p>
            <template v-if="column.isMine && canWrite">
              <textarea
                rows="2"
                maxlength="2000"
                placeholder="Что ответил, как держался…"
                :aria-label="`Ваш комментарий: ${item.text}`"
                :value="drafts.get(item.id) ?? ''"
                @input="onInput(item.id, ($event.target as HTMLTextAreaElement).value)"
              />
              <p v-if="failed[item.id]" class="text-danger xs">{{ failed[item.id] }}</p>
            </template>
            <p v-else-if="notes.get(`${item.id}:${column.id}`)" class="small pre-line">{{ notes.get(`${item.id}:${column.id}`) }}</p>
            <p v-else class="muted xs">Пока пусто</p>
          </div>
        </div>
      </div>
    </section>
  </section>
</template>
