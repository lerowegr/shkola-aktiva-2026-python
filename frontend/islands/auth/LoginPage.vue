<script setup lang="ts">
import { KeyRound, Send } from "lucide-vue-next";
import { ref } from "vue";

import { navigate, refreshSessionSafe, safeNextPath } from "@shared/auth-helpers";
import { useAction } from "@shared/action";
import { homeFor } from "@shared/auth";
import { runtimeConfig } from "@shared/runtime";
import { useTelegramLogin } from "@shared/telegram-login";
import AppMark from "../ui/AppMark.vue";
import UiButton from "../ui/UiButton.vue";
import UiInput from "../ui/UiInput.vue";
import UiNotice from "../ui/UiNotice.vue";
import DemoLogin from "../cabinet/DemoLogin.vue";

const props = withDefaults(defineProps<{ from?: string | null }>(), { from: null });
const config = runtimeConfig();

async function signedIn(): Promise<void> {
  const user = await refreshSessionSafe();
  const from = props.from ? safeNextPath(props.from, "") : "";
  navigate(from || homeFor(user));
}

const telegram = useTelegramLogin(signedIn);
const resetLink = config.telegramBotUsername ? `https://t.me/${config.telegramBotUsername.replace(/^@/, "")}?start=reset` : null;

const login = ref("");
const password = ref("");
const passwordLogin = useAction<{ email: string; password: string }>("/api/auth/password-login");

async function signInWithPassword(): Promise<void> {
  if (passwordLogin.pending.value) return;
  const result = await passwordLogin.submit({ email: login.value, password: password.value });
  if (result.ok) await signedIn();
}
</script>

<template>
  <main class="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center gap-8 px-4 py-10">
    <a href="/" class="flex items-center gap-2 self-start font-display text-sm">
      <AppMark class="size-9 rounded-xl text-sm" />
      Школа Актива 2026
    </a>

    <h1 class="font-display text-3xl">Вход</h1>

    <DemoLogin @signed-in="signedIn" />

    <section class="flex flex-col gap-5">
      <div class="flex flex-col gap-2">
        <UiButton
          v-if="telegram.available && telegram.link.value"
          variant="telegram"
          :href="telegram.link.value"
          target="_blank"
          @click="telegram.started"
        >
          <Send class="size-5" aria-hidden="true" />
          Регистрация и вход через Telegram
        </UiButton>
        <p v-else-if="telegram.available && !telegram.link.value" class="bg-brand-yellow-soft rounded-2xl px-4 py-3 text-sm" role="status">
          Готовим вход через Telegram…
        </p>
        <p v-else class="bg-brand-yellow-soft rounded-2xl px-4 py-3 text-sm">
          Регистрация — через Telegram. Бот вот-вот заработает, загляните чуть позже.
        </p>
        <p v-if="telegram.waiting.value" class="text-ink-soft text-center text-sm" aria-live="polite">
          Подтвердите вход в боте — эта страница обновится сама.
        </p>
        <UiNotice :message="telegram.message.value" />
        <a v-if="telegram.available" href="/tg" class="text-accent self-center text-sm font-medium hover:underline">
          Открыть мини-приложение в Telegram
        </a>
      </div>

      <div class="text-ink-soft flex items-center gap-3 text-sm" aria-hidden="true">
        <span class="bg-line h-px flex-1" />
        или по паролю
        <span class="bg-line h-px flex-1" />
      </div>

      <form class="flex flex-col gap-4" @submit.prevent="signInWithPassword">
        <UiInput
          v-model="login"
          label="Логин или почта"
          type="text"
          inputmode="text"
          autocomplete="username"
        />
        <div class="flex flex-col gap-1.5">
          <UiInput v-model="password" label="Пароль" type="password" autocomplete="current-password" />
          <a v-if="resetLink" :href="resetLink" target="_blank" rel="noopener" class="text-accent self-end text-sm font-medium hover:underline">Забыли пароль?</a>
        </div>
        <UiNotice :message="passwordLogin.result.value?.ok ? null : passwordLogin.result.value?.message" />
        <UiButton type="submit" :pending="passwordLogin.pending.value" :disabled="!login || !password">
          <KeyRound class="size-5" aria-hidden="true" />
          Войти
        </UiButton>
      </form>
    </section>
  </main>
</template>
