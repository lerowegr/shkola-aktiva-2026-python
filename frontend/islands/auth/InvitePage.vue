<script setup lang="ts">
import { computed, ref } from "vue";

import { useAction } from "@shared/action";
import { navigate } from "@shared/api";
import { refreshSessionSafe } from "@shared/auth-helpers";
import { passwordProblem } from "@shared/lib/auth/password-rules";
import AppMark from "../ui/AppMark.vue";
import UiButton from "../ui/UiButton.vue";
import UiInput from "../ui/UiInput.vue";
import UiNotice from "../ui/UiNotice.vue";

/** Приглашение организатора: проверка ссылки и задание пароля. */
interface InviteInfo {
  ok: boolean;
  email?: string | null;
  name?: string | null;
  message?: string;
}
const props = defineProps<{ token: string; invite: InviteInfo | null }>();

const password = ref("");
const repeat = ref("");
const accept = useAction<{ token: string; password: string }>("/api/auth/invite-accept");

const problem = computed(() =>
  password.value ? passwordProblem(password.value, { email: props.invite?.ok ? props.invite.email : null }) : null,
);
const mismatch = computed(() => repeat.value.length > 0 && repeat.value !== password.value);

async function submit(): Promise<void> {
  if (accept.pending.value) return;
  const result = await accept.submit({ token: props.token, password: password.value });
  if (result.ok) {
    await refreshSessionSafe();
    navigate("/staff");
  }
}
</script>

<template>
  <main class="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center gap-6 px-4 py-10">
    <AppMark class="size-12 rounded-2xl text-base" />

    <template v-if="invite?.ok">
      <div class="flex flex-col gap-2">
        <h1 class="font-display text-3xl">
          {{ invite.name ? `${invite.name}, добро пожаловать` : "Добро пожаловать" }}
        </h1>
        <p class="text-ink-soft">
          Вас пригласили в команду отбора Школы Актива. Придумайте пароль — логином будет почта
          <b>{{ invite.email }}</b>.
        </p>
      </div>

      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <input type="email" :value="invite.email ?? ''" autocomplete="username" class="hidden" readonly>
        <UiInput
          v-model="password"
          label="Пароль"
          type="password"
          autocomplete="new-password"
          :hint="problem ?? 'Не короче 8 знаков. Фраза из нескольких слов — отличный пароль.'"
          :invalid="!!problem"
        />
        <UiInput
          v-model="repeat"
          label="Ещё раз"
          type="password"
          autocomplete="new-password"
          :hint="mismatch ? 'Пароли не совпадают.' : null"
          :invalid="mismatch"
        />
        <UiNotice :ok="accept.result.value?.ok" :message="accept.result.value?.ok ? null : accept.result.value?.message" />
        <UiButton
          type="submit"
          :pending="accept.pending.value"
          :disabled="!password || !!problem || repeat !== password"
        >
          Задать пароль и войти
        </UiButton>
      </form>
    </template>

    <template v-else>
      <h1 class="font-display text-2xl">Ссылка не работает</h1>
      <UiNotice :message="invite?.message ?? 'Приглашение не найдено.'" />
      <UiButton href="/login" variant="ghost">На страницу входа</UiButton>
    </template>
  </main>
</template>
