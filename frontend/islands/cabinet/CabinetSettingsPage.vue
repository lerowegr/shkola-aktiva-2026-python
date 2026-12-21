<script setup lang="ts">
import { BellRing, Send, Smartphone } from "lucide-vue-next";
import { onBeforeUnmount, onMounted, ref } from "vue";

import { apiGet, apiPost } from "@shared/api";
import { useAction } from "@shared/action";
import { usePush } from "@shared/push";
import type { CurrentUser, PreferenceRow } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";
import UiNotice from "../ui/UiNotice.vue";

const props = defineProps<{
  user: CurrentUser;
  rows?: PreferenceRow[];
  telegram?: { linked: boolean; username: string | null };
  pushDevices?: number;
}>();

const rows = ref<PreferenceRow[]>(props.rows ?? []);
const telegram = ref(props.telegram ?? { linked: Boolean(props.user?.hasTelegram), username: props.user?.telegramUsername ?? null });
const loading = ref(false);
const loadError = ref<string | null>(null);
const toggleError = ref<string | null>(null);
const busy = ref<string | null>(null);
const push = usePush();
const CHANNELS = ["TELEGRAM", "PUSH"] as const;
const link = useAction("/api/telegram/link");

async function refresh(): Promise<void> {
  loading.value = true;
  try {
    const response = await apiGet<{ rows: PreferenceRow[]; telegram: { linked: boolean; username: string | null } }>(
      "/api/notifications/preferences",
    );
    rows.value = response.rows ?? [];
    telegram.value = response.telegram ?? telegram.value;
    loadError.value = null;
  } catch (reason) {
    loadError.value = reason instanceof Error ? reason.message : "Не удалось обновить настройки уведомлений.";
  } finally {
    loading.value = false;
  }
}

async function toggle(row: PreferenceRow, channel: "TELEGRAM" | "PUSH"): Promise<void> {
  const key = `${row.category}:${channel}`;
  if (busy.value) return;
  const previous = row.channels[channel];
  busy.value = key;
  toggleError.value = null;
  row.channels[channel] = !previous;
  try {
    const result = await apiPost<{ ok: boolean; message?: string }>("/api/notifications/preferences", {
      channel,
      category: row.category,
      enabled: !previous,
    });
    if (!result.ok) {
      row.channels[channel] = previous;
      toggleError.value = result.message ?? "Не удалось сохранить настройку. Попробуйте ещё раз.";
    }
  } finally {
    busy.value = null;
  }
}

async function linkTelegram(): Promise<void> {
  if (link.pending.value) return;
  const result = await link.submit({});
  if (result.ok && typeof result.link === "string") window.open(result.link, "_blank", "noopener");
}

function onVisible(): void {
  if (document.visibilityState === "visible") void refresh();
}
onMounted(() => document.addEventListener("visibilitychange", onVisible));
onBeforeUnmount(() => document.removeEventListener("visibilitychange", onVisible));
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-8">
      <div class="flex flex-col gap-1">
        <a href="/cabinet" class="text-ink-soft hover:text-ink text-sm">← Кабинет</a>
        <h1 class="font-display text-3xl">Уведомления</h1>
        <p class="text-ink-soft text-sm">
          На сайте уведомления видны всегда — в колокольчике. Здесь — куда ещё их присылать.
        </p>
      </div>

      <div v-if="loadError" class="bg-danger/10 text-danger flex flex-wrap items-center justify-between gap-2 rounded-2xl px-4 py-2 text-sm" role="alert">
        <span>{{ loadError }}</span>
        <button type="button" class="font-semibold underline" @click="refresh">Повторить</button>
      </div>
      <p v-if="loading" class="text-ink-soft text-sm" role="status">Обновляем настройки…</p>

      <section class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5">
        <div class="flex items-center gap-3">
          <span class="grid size-11 place-items-center rounded-2xl bg-[#229ED9]/15 text-[#229ED9]">
            <Send class="size-5" aria-hidden="true" />
          </span>
          <div class="flex-1">
            <h2 class="font-semibold">Telegram</h2>
            <p class="text-ink-soft text-sm">
              {{
                telegram.linked
                  ? `Привязан${telegram.username ? ` — @${telegram.username}` : ""}. Сообщения приходят от бота, кнопка в них открывает сайт прямо в Telegram.`
                  : "Не привязан. Привяжите, чтобы получать новости отбора и ответы организаторов в Telegram."
              }}
            </p>
          </div>
        </div>
        <template v-if="!telegram.linked">
          <UiButton variant="telegram" :pending="link.pending.value" @click="linkTelegram">Привязать Telegram</UiButton>
          <UiNotice :message="link.result.value?.ok === false ? link.result.value.message : null" />
          <p v-if="link.result.value?.ok" class="text-ink-soft text-sm">
            Нажмите Start в открывшемся боте и возвращайтесь — страница обновится сама.
          </p>
        </template>
      </section>

      <section class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5">
        <div class="flex items-center gap-3">
          <span class="bg-accent/10 text-accent grid size-11 place-items-center rounded-2xl">
            <Smartphone class="size-5" aria-hidden="true" />
          </span>
          <div class="flex-1">
            <h2 class="font-semibold">Уведомления на этом устройстве</h2>
            <p class="text-ink-soft text-sm">
              <template v-if="push.state.value === 'on'">Включены.</template>
              <template v-else-if="push.state.value === 'off'">Выключены.</template>
              <template v-else-if="push.state.value === 'denied'">
                Запрещены в настройках браузера. Разрешите уведомления для этого сайта и обновите страницу.
              </template>
              <template v-else-if="push.state.value === 'needs-install'">
                На iPhone уведомления работают только у приложения на экране «Домой»: нажмите «Поделиться» →
                «На экран „Домой“», откройте Школу Актива оттуда и включите здесь.
              </template>
              <template v-else-if="push.state.value === 'unsupported'">Этот браузер не умеет присылать уведомления.</template>
              <template v-else>Проверяем…</template>
            </p>
          </div>
        </div>
        <UiButton v-if="push.state.value === 'off'" @click="push.enable">
          <BellRing class="size-5" aria-hidden="true" /> Включить
        </UiButton>
        <UiButton v-else-if="push.state.value === 'on'" variant="ghost" @click="push.disable">Выключить на этом устройстве</UiButton>
        <UiNotice :message="push.message.value" />
      </section>

      <section class="bg-card border-line overflow-hidden rounded-3xl border">
        <div class="text-ink-soft border-line grid grid-cols-[1fr_64px_64px] items-center border-b px-4 py-3 text-xs font-semibold uppercase sm:grid-cols-[1fr_72px_72px] sm:px-5">
          <span>Тема</span>
          <span class="text-center">Telegram</span>
          <span class="text-center">Пуш</span>
        </div>
        <p v-if="rows.length === 0 && !loading" class="text-ink-soft px-5 py-6 text-center text-sm">Тем уведомлений пока нет.</p>
        <div
          v-for="row in rows"
          :key="row.category"
          class="border-line grid grid-cols-[1fr_64px_64px] items-center gap-2 border-b px-4 py-4 last:border-b-0 sm:grid-cols-[1fr_72px_72px] sm:px-5"
        >
          <div class="min-w-0">
            <p class="text-sm font-semibold">{{ row.label }}</p>
            <p class="text-ink-soft text-xs">{{ row.description }}</p>
          </div>
          <div v-for="channel in CHANNELS" :key="channel" class="flex justify-center">
            <button
              type="button"
              role="switch"
              :aria-checked="row.channels[channel]"
              :aria-label="`${row.label}: ${channel === 'TELEGRAM' ? 'Telegram' : 'пуш'}`"
              :disabled="busy !== null"
              class="relative h-7 w-12 shrink-0 rounded-full transition disabled:opacity-60"
              :class="row.channels[channel] ? 'bg-accent' : 'bg-line'"
              @click="toggle(row, channel)"
            >
              <span
                class="absolute top-1 left-1 size-5 rounded-full bg-white shadow transition"
                :class="row.channels[channel] ? 'translate-x-5' : ''"
              />
            </button>
          </div>
        </div>
      </section>
      <UiNotice :message="toggleError" />
    </main>
  </div>
</template>
