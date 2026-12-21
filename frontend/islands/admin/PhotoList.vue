<script setup lang="ts">
import { ref } from "vue";
import { apiFetch } from "../../shared/api.ts";

export interface PhotoRef {
  id: string;
  alt: string;
}

const props = withDefaults(defineProps<{ max: number; label?: string }>(), { label: "Фото" });
const photos = defineModel<PhotoRef[]>({ required: true });

const input = ref<HTMLInputElement | null>(null);
const uploading = ref<{ done: number; total: number } | null>(null);
const errors = ref<string[]>([]);

async function upload(files: FileList | null) {
  if (!files?.length) return;
  const room = props.max - photos.value.length;
  const list = [...files].slice(0, Math.max(0, room));
  errors.value = files.length > room ? [`Поместится ещё ${room} — остальные не загружены.`] : [];
  uploading.value = { done: 0, total: list.length };

  for (const file of list) {
    const form = new FormData();
    form.append("file", file);
    const result = await apiFetch<{ image?: { id: string } }>("/api/admin/site/images", { method: "POST", body: form });
    if (result.ok && result.data.image) photos.value = [...photos.value, { id: result.data.image.id, alt: "" }];
    else errors.value.push(`${file.name}: ${result.data.message ?? "не получилось загрузить."}`);
    uploading.value = { done: (uploading.value?.done ?? 0) + 1, total: list.length };
  }

  uploading.value = null;
  if (input.value) input.value.value = "";
}

function move(index: number, direction: -1 | 1) {
  const next = [...photos.value];
  const [item] = next.splice(index, 1);
  next.splice(index + direction, 0, item!);
  photos.value = next;
}

const remove = (index: number) => (photos.value = photos.value.filter((_, i) => i !== index));
const setAlt = (index: number, alt: string) =>
  (photos.value = photos.value.map((item, i) => (i === index ? { ...item, alt } : item)));
</script>

<template>
  <div class="stack stack--sm">
    <p class="small strong">{{ label }} <span class="muted" style="font-weight: 400">· до {{ max }}</span></p>
    <ul v-if="photos.length" class="photo-grid">
      <li v-for="(photo, index) in photos" :key="photo.id" class="photo-card">
        <img :src="`/media/site/${photo.id}/480.webp`" :alt="photo.alt" loading="lazy" />
        <div class="stack stack--sm" style="flex: 1; min-width: 0">
          <span class="muted xs">{{ index === 0 ? "Обложка" : `Фото ${index + 1}` }}</span>
          <input
            class="input input--sm"
            :value="photo.alt"
            maxlength="160"
            placeholder="Что на фото"
            :aria-label="`Что на фото ${index + 1}`"
            @input="setAlt(index, ($event.target as HTMLInputElement).value)"
          />
          <span class="row" style="gap: 0.1rem">
            <button type="button" class="icon-btn" :disabled="index === 0" :aria-label="`Фото ${index + 1} раньше`" @click="move(index, -1)">↑</button>
            <button type="button" class="icon-btn" :disabled="index === photos.length - 1" :aria-label="`Фото ${index + 1} позже`" @click="move(index, 1)">↓</button>
            <button type="button" class="icon-btn is-danger" :aria-label="`Убрать фото ${index + 1}`" @click="remove(index)">✕</button>
          </span>
        </div>
      </li>
    </ul>
    <label v-if="photos.length < max" class="upload-box" :class="{ 'pointer-events-none opacity-60': uploading }">
      {{ uploading ? `Загружаю ${uploading.done + 1} из ${uploading.total}…` : "Загрузить фото — JPEG, PNG или WebP, до 15 МБ" }}
      <input
        ref="input"
        type="file"
        accept="image/jpeg,image/png,image/webp,image/heic,image/*"
        multiple
        class="sr-only"
        @change="upload(($event.target as HTMLInputElement).files)"
      />
    </label>
    <ul v-if="errors.length" class="text-danger small" role="status">
      <li v-for="(error, index) in errors" :key="index">{{ error }}</li>
    </ul>
  </div>
</template>
