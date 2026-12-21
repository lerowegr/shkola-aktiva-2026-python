<script setup lang="ts">
import {
  ChartColumn,
  ClipboardCheck,
  FileText,
  Gavel,
  Lock,
  MessageSquare,
  Mic,
  Settings2,
  UsersRound,
  UserCheck,
} from "lucide-vue-next";
import { computed, nextTick, onMounted, ref, watch } from "vue";

import { apiFetch } from "@/shared/api";

/**
 * Вкладки кабинета организатора: данные из GET /api/staff/nav. Вкладка
 * этапа, который ещё не начался, — под замком; активная вкладка на узком
 * экране сама подкручивается в зону видимости.
 */
interface StaffNav {
  can: Record<string, boolean>;
  stages: Record<string, "upcoming" | "open" | "closed">;
  todo: number;
  messages: number;
  homeworkTodo: number;
  assessmentTodo: number;
}

const nav = ref<StaffNav | null>(null);
const path = ref(typeof window === "undefined" ? "/staff" : window.location.pathname);
const tabsNav = ref<HTMLElement | null>(null);

const load = async () => {
  try {
    nav.value = await apiFetch<StaffNav>("/api/staff/nav");
  } catch {
    nav.value = null;
  }
};

onMounted(() => {
  void load();
  const sync = () => {
    path.value = window.location.pathname;
  };
  window.addEventListener("popstate", sync);
  window.addEventListener("click", (event) => {
    const target = (event.target as HTMLElement | null)?.closest('a[href^="/staff"]');
    if (target) setTimeout(sync, 0);
  });
  void nextTick(revealActive);
});
watch(path, () => nextTick(revealActive));

function revealActive() {
  tabsNav.value?.querySelector('[aria-current="page"]')?.scrollIntoView({ inline: "center", block: "nearest" });
}

const tabs = computed(() => {
  const value = nav.value;
  if (!value) return [];
  return [
    { to: "/staff", label: "Мои анкеты", icon: UserCheck, show: value.can.review, locked: value.stages.APPLICATION === "upcoming", badge: value.todo },
    { to: "/staff/all", label: "Все анкеты", icon: FileText, show: value.can.viewAll, locked: value.stages.APPLICATION === "upcoming", badge: 0 },
    { to: "/staff/messages", label: "Сообщения", icon: MessageSquare, show: value.can.messages, locked: false, badge: value.messages },
    { to: "/staff/homework", label: "Оценка ДЗ", icon: ClipboardCheck, show: value.can.review || value.can.viewAll, locked: value.stages.HOMEWORK === "upcoming", badge: value.homeworkTodo },
    {
      to: "/staff/assessment",
      label: "Центр оценки",
      icon: UsersRound,
      show: value.can.review || value.can.assign,
      locked: value.stages.ASSESSMENT === "upcoming" && !value.can.assign,
      badge: value.assessmentTodo,
    },
    {
      to: "/staff/interviews",
      label: "Собеседования",
      icon: Mic,
      show: true,
      locked: value.stages.INTERVIEW === "upcoming" && !value.can.interviews,
      badge: 0,
    },
    { to: "/staff/decisions", label: "Итоги", icon: Gavel, show: value.can.decide, locked: false, badge: 0 },
    { to: "/staff/dashboards", label: "Дашборды", icon: ChartColumn, show: value.can.dashboards, locked: false, badge: 0 },
    {
      to: "/staff/admin",
      label: "Админка",
      icon: Settings2,
      show:
        value.can.stages ||
        value.can.team ||
        value.can.roles ||
        value.can.forms ||
        value.can.content ||
        value.can.broadcast ||
        value.can.audit,
      locked: false,
      badge: 0,
    },
  ].filter((tab) => tab.show);
});

function active(to: string): boolean {
  if (to === "/staff") return path.value === "/staff";
  if (to === "/staff/admin") return path.value.startsWith("/staff/admin") || path.value === "/staff/stages";
  if (to === "/staff/all") return path.value === "/staff/all";
  return path.value.startsWith(to);
}
</script>

<template>
  <nav ref="tabsNav" class="mx-auto max-w-6xl overflow-x-auto px-2" aria-label="Разделы кабинета">
    <div class="mx-auto flex w-max gap-1">
      <template v-for="tab in tabs" :key="tab.to">
        <span
          v-if="tab.locked"
          class="text-paper/40 flex min-h-11 shrink-0 cursor-not-allowed items-center gap-2 border-b-2 border-transparent px-3 text-sm"
          title="Откроется на следующем этапе"
        >
          <component :is="tab.icon" class="size-4" aria-hidden="true" />
          {{ tab.label }}
          <Lock class="size-3.5" aria-label="откроется позже" />
        </span>
        <a
          v-else
          :href="tab.to"
          class="flex min-h-11 shrink-0 items-center gap-2 border-b-2 px-3 text-sm font-medium transition"
          :class="active(tab.to) ? 'border-brand-green text-paper' : 'text-paper/65 hover:text-paper border-transparent'"
          :aria-current="active(tab.to) ? 'page' : undefined"
        >
          <component :is="tab.icon" class="size-4" aria-hidden="true" />
          {{ tab.label }}
          <span
            v-if="tab.badge > 0"
            class="bg-brand-green-soft text-ink grid min-w-5 place-items-center rounded-full px-1.5 text-xs font-semibold"
          >
            {{ tab.badge }}
          </span>
        </a>
      </template>
    </div>
  </nav>
</template>
