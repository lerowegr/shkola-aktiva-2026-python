<script setup lang="ts">
import { ArrowLeft } from "lucide-vue-next";
import { ref } from "vue";

import { apiGet, apiUpload } from "@shared/api";
import { useAction } from "@shared/action";
import { avatarLetters } from "@shared/lib/profile/display";
import type { CurrentUser, ProfileData } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";
import UiInput from "../ui/UiInput.vue";
import UiNotice from "../ui/UiNotice.vue";

const props = defineProps<{
  user: CurrentUser;
  profile?: ProfileData | null;
}>();

const profile = ref<ProfileData | null>(props.profile ?? null);
const nickname = ref(props.profile?.nickname ?? "");
const saved = ref(false);
const problem = ref<string | null>(null);
const loading = ref(false);
const uploading = ref(false);

async function refresh(): Promise<void> {
  loading.value = true;
  try {
    const fresh = await apiGet<ProfileData>("/api/cabinet/profile");
    profile.value = fresh;
    if (fresh.nickname && !nickname.value) nickname.value = fresh.nickname;
  } catch (reason) {
    problem.value = reason instanceof Error ? reason.message : "Не удалось загрузить профиль.";
  } finally {
    loading.value = false;
  }
}

const rename = useAction<{ nickname: string }>("/api/cabinet/profile/nickname");
async function saveNickname(): Promise<void> {
  if (rename.pending.value) return;
  problem.value = null;
  saved.value = false;
  const result = await rename.submit({ nickname: nickname.value });
  if (!result.ok) {
    problem.value = result.message ?? "Не получилось.";
    return;
  }
  saved.value = true;
  await refresh();
}

async function upload(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const files = input.files;
  if (!files?.length) return;
  problem.value = null;
  uploading.value = true;
  const body = new FormData();
  body.append("file", files[0]!);
  const result = await apiUpload<{ ok: boolean; message?: string }>("/api/cabinet/profile/avatar", body);
  uploading.value = false;
  input.value = "";
  if (!result.ok) {
    problem.value = result.message ?? "Не получилось.";
    return;
  }
  await refresh();
}

const removeAvatar = useAction("/api/cabinet/profile/avatar-delete");
async function remove(): Promise<void> {
  if (removeAvatar.pending.value) return;
  problem.value = null;
  const result = await removeAvatar.submit({});
  if (!result.ok) {
    problem.value = result.message ?? "Не получилось.";
    return;
  }
  await refresh();
}
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-xl flex-col gap-5 px-4 py-6">
      <a href="/cabinet" class="text-ink-soft hover:text-ink inline-flex items-center gap-1 self-start text-sm">
        <ArrowLeft class="size-4" aria-hidden="true" /> Кабинет
      </a>
      <h1 class="font-display text-3xl">Профиль</h1>

      <p v-if="loading && !profile" class="bg-line/60 h-24 animate-pulse rounded-3xl" role="status" aria-label="Загружаем профиль" />

      <section v-else class="bg-card border-line flex items-center gap-4 rounded-3xl border p-5" aria-label="Как видят в рейтинге">
        <span class="font-display grid size-16 shrink-0 place-items-center overflow-hidden rounded-full bg-line text-xl">
          <img v-if="profile?.avatar" :src="profile.avatar" alt="" class="size-full object-cover">
          <span v-else aria-hidden="true">{{ avatarLetters(profile?.displayName ?? "?") }}</span>
        </span>
        <span>
          <span class="block text-lg font-semibold">{{ profile?.displayName ?? "…" }}</span>
          <span class="text-ink-soft block text-sm">Так вас видят в рейтинге. Настоящее имя — только у организаторов.</span>
        </span>
      </section>

      <section class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5">
        <h2 class="font-semibold">Никнейм</h2>
        <p class="text-ink-soft text-sm">От 3 до 20 символов: буквы, цифры и подчёркивание. Менять можно раз в 7 дней.</p>
        <div class="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div class="min-w-0 flex-1">
            <UiInput v-model="nickname" label="Никнейм" />
          </div>
          <div class="shrink-0">
            <UiButton :pending="rename.pending.value" @click="saveNickname">Ок</UiButton>
          </div>
        </div>
        <p v-if="saved" class="text-ok text-sm" role="status">Сохранено.</p>
        <UiNotice :message="problem" />
      </section>

      <section class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5">
        <h2 class="font-semibold">Аватарка</h2>
        <p class="text-ink-soft text-sm">Фото до 5 МБ — обрежем в квадрат сами.</p>
        <div class="flex flex-wrap gap-2">
          <label class="bg-accent text-accent-ink inline-flex min-h-11 cursor-pointer items-center justify-center rounded-2xl px-5 text-sm font-semibold">
            {{ uploading ? "Грузим…" : "Выбрать фото" }}
            <input type="file" accept="image/jpeg,image/png,image/webp" class="sr-only" :disabled="uploading" @change="upload">
          </label>
          <div v-if="profile?.avatar" class="shrink-0">
            <UiButton variant="ghost" :pending="removeAvatar.pending.value" @click="remove">Убрать</UiButton>
          </div>
        </div>
      </section>
    </main>
  </div>
</template>
