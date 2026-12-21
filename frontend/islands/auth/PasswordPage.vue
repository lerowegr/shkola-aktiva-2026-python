<script setup lang="ts">
import { KeyRound } from "lucide-vue-next";
import { computed, reactive, ref } from "vue";

import { useAction } from "@shared/action";
import { navigate } from "@shared/api";
import { afterPasswordChanged } from "@shared/auth";
import { refreshSessionSafe } from "@shared/auth-helpers";
import { passwordProblem } from "@shared/lib/auth/password-rules";
import type { CurrentUser } from "@shared/types";
import UiButton from "../ui/UiButton.vue";
import UiInput from "../ui/UiInput.vue";
import UiNotice from "../ui/UiNotice.vue";

/**
 * Новый пароль. Сюда сайт приводит после входа временным паролем из бота
 * и не пускает дальше, пока пароль не задан.
 */
const props = defineProps<{ user: CurrentUser | null }>();

const form = reactive({ password: "", repeat: "" });
const touched = reactive({ password: false, repeat: false });
const change = useAction<{ password: string; repeat: string }>("/api/auth/password-change");
const reply = computed(() => change.result.value);

const errors = computed(() => ({
  password:
    (touched.password && form.password ? passwordProblem(form.password) : null) ??
    (reply.value && !reply.value.ok && reply.value.field === "password" ? reply.value.message : null),
  repeat:
    (touched.repeat && form.repeat && form.repeat !== form.password ? "Пароли не совпадают." : null) ??
    (reply.value && !reply.value.ok && reply.value.field === "repeat" ? reply.value.message : null),
}));

const pending = computed(() => change.pending.value);

async function save(): Promise<void> {
  touched.password = touched.repeat = true;
  if (pending.value) return;
  if (passwordProblem(form.password) || form.password !== form.repeat) return;
  const result = await change.submit({ ...form });
  if (result.ok) {
    const fresh = await refreshSessionSafe();
    navigate(afterPasswordChanged(fresh ?? props.user));
  }
}
</script>

<template>
  <main class="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center gap-6 px-4 py-10">
    <div class="flex flex-col gap-2">
      <h1 class="font-display text-3xl">Новый пароль</h1>
      <p class="text-ink-soft">
        {{ user?.mustChangePassword ? "Вы вошли временным паролем из бота. Придумайте свой — временный после этого перестанет работать." : "Придумайте новый пароль для входа." }}
      </p>
    </div>
    <form class="flex flex-col gap-4" novalidate @submit.prevent="save">
      <div @focusout="touched.password = true">
        <UiInput v-model="form.password" label="Новый пароль — от 8 знаков" type="password" autocomplete="new-password" :hint="errors.password" :invalid="!!errors.password" />
      </div>
      <div @focusout="touched.repeat = true">
        <UiInput v-model="form.repeat" label="Пароль ещё раз" type="password" autocomplete="new-password" :hint="errors.repeat" :invalid="!!errors.repeat" />
      </div>
      <UiNotice :message="reply && !reply.ok && !reply.field ? reply.message : null" />
      <UiButton type="submit" :pending="pending"><KeyRound class="size-5" aria-hidden="true" /> Сохранить пароль</UiButton>
    </form>
  </main>
</template>
