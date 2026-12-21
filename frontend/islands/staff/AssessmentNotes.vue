<script setup lang="ts">
import { groupKey, taskKey, type AssessmentNotesStore } from "./useAssessmentNotes.ts";

defineProps<{
  store: AssessmentNotesStore;
  part: "group" | "tasks";
  applicationId?: string | null;
  candidateName?: string | null;
}>();
</script>

<template>
  <section v-if="part === 'group'" class="card">
    <div class="stack stack--sm">
      <h2 class="card-title">Фон подгруппы</h2>
      <p class="muted small">Как проходит ЦО в подгруппе в целом: атмосфера, кто тянет, что пошло не по плану. Видят эксперты подгруппы и организаторы.</p>
    </div>
    <div class="note-grid" :class="store.gridClass.value">
      <div
        v-for="column in store.visible.value"
        :key="column.id"
        class="note-cell"
        :class="column.isMine && store.canWrite ? 'is-mine' : ''"
      >
        <p class="note-meta">
          <span class="strong">{{ store.label(column) }}</span>
          <span v-if="!column.isMine && store.isTyping(groupKey(column.id))" class="typing" aria-live="polite">пишет…</span>
        </p>
        <template v-if="column.isMine && store.canWrite">
          <textarea
            rows="4"
            maxlength="4000"
            placeholder="Как идёт ЦО в подгруппе…"
            aria-label="Ваш фоновый комментарий подгруппы"
            :value="store.draft(groupKey(column.id))"
            @input="store.onGroup(($event.target as HTMLTextAreaElement).value)"
          />
          <p v-if="store.failed.value[groupKey(column.id)]" class="text-danger xs">{{ store.failed.value[groupKey(column.id)] }}</p>
        </template>
        <p v-else-if="store.texts.get(groupKey(column.id))" class="small pre-line">{{ store.texts.get(groupKey(column.id)) }}</p>
        <p v-else class="muted xs">Пока пусто</p>
      </div>
    </div>
  </section>

  <section v-else-if="applicationId && store.tasks.value.length" class="card">
    <div class="stack stack--sm">
      <h2 class="card-title">Задания: {{ candidateName }}</h2>
      <p class="muted small">Под каждым заданием — колонка каждого эксперта. Чужой текст появляется сразу. Кандидат этого не видит.</p>
    </div>
    <div v-for="task in store.tasks.value" :key="task.id" class="stack stack--sm">
      <h3 class="small strong">{{ task.title }}</h3>
      <div class="note-grid" :class="store.gridClass.value">
        <div
          v-for="column in store.visible.value"
          :key="column.id"
          class="note-cell"
          :class="column.isMine && store.canWrite ? 'is-mine' : ''"
        >
          <p class="note-meta">
            <span class="strong">{{ store.label(column) }}</span>
            <span v-if="!column.isMine && store.isTyping(taskKey(task.id, applicationId, column.id))" class="typing" aria-live="polite">пишет…</span>
          </p>
          <template v-if="column.isMine && store.canWrite">
            <textarea
              rows="2"
              maxlength="2000"
              placeholder="Что делал, какую роль взял, что сказал…"
              :aria-label="`Ваш комментарий: ${task.title}`"
              :value="store.draft(taskKey(task.id, applicationId, column.id))"
              @input="store.onTask(applicationId, task.id, ($event.target as HTMLTextAreaElement).value)"
            />
            <p v-if="store.failed.value[taskKey(task.id, applicationId, column.id)]" class="text-danger xs">
              {{ store.failed.value[taskKey(task.id, applicationId, column.id)] }}
            </p>
          </template>
          <p v-else-if="store.texts.get(taskKey(task.id, applicationId, column.id))" class="small pre-line">
            {{ store.texts.get(taskKey(task.id, applicationId, column.id)) }}
          </p>
          <p v-else class="muted xs">Пока пусто</p>
        </div>
      </div>
    </div>
  </section>
</template>
