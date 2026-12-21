<script setup lang="ts">
import { computed } from "vue";

import LandingAbout from "@/components/landing/About.vue";
import LandingFinale from "@/components/landing/Finale.vue";
import LandingFooter from "@/components/landing/Footer.vue";
import LandingFaq from "@/components/landing/Faq.vue";
import LandingHeader from "@/components/landing/Header.vue";
import LandingHero from "@/components/landing/Hero.vue";
import LandingHistory from "@/components/landing/History.vue";
import LandingInterlude from "@/components/landing/Interlude.vue";
import LandingMarquee from "@/components/landing/Marquee.vue";
import LandingPeople from "@/components/landing/People.vue";
import LandingProgram from "@/components/landing/Program.vue";
import LandingScrollbar from "@/components/landing/Scrollbar.vue";
import LandingSelection from "@/components/landing/Selection.vue";
import LandingVenue from "@/components/landing/Venue.vue";
import { landingCta, type LandingStage } from "@/landing/cta";
import { hasContent, type SiteContent } from "@/shared/site/content";
import { mskFormat } from "@/utils/moscow";

/**
 * Клиентский остров главной: те же разделы, что рендерит Jinja для первого
 * кадра и поиска. Начальные данные приходят из JSON-острова; GSAP/Three.js
 * подключаются динамически только из компонентов, которым они нужны.
 */
const props = defineProps<{
  content: SiteContent;
  stages: LandingStage[];
  user: { isStaff: boolean; needsProfile?: boolean } | null;
  year: number;
  appUrl: string;
}>();

const cta = computed(() => landingCta(props.stages, props.user, mskFormat));
const closesAt = computed(() => props.stages.find((stage) => stage.kind === "APPLICATION")?.closesAt ?? null);
const show = (key: Parameters<typeof hasContent>[1]) => hasContent(props.content, key);

const links = computed(() =>
  [
    { href: "#o-shkole", label: "О Школе", show: show("about") },
    { href: "#otbor", label: "Отбор", show: props.stages.length > 0 },
    { href: "#programma", label: "Программа", show: show("program") },
    { href: "#lyudi", label: "Люди", show: show("people") },
    { href: "#mesto", label: "Где и когда", show: show("venue") },
    { href: "#voprosy", label: "Вопросы", show: show("faq") },
  ].filter((link) => link.show),
);
</script>

<template>
  <div class="relative overflow-x-clip">
    <LandingHeader :cta="cta" :links="links" />
    <main>
      <LandingHero :cta="cta" :tagline="content.hero.tagline" :closes-at="closesAt" />
      <LandingMarquee />
      <LandingAbout v-if="show('about')" :about="content.about" />
      <LandingSelection v-if="stages.length" :selection="content.selection" :stages="stages" :cta="cta" />
      <LandingInterlude />
      <LandingProgram v-if="show('program')" :program="content.program" />
      <LandingPeople v-if="show('people')" :people="content.people" />
      <LandingHistory v-if="show('history')" :history="content.history" />
      <LandingVenue v-if="show('venue')" :venue="content.venue" />
      <LandingFaq v-if="show('faq')" :faq="content.faq" />
      <LandingFinale :cta="cta" :stages="stages" :telegram="content.contacts.telegram" :closes-at="closesAt" />
    </main>
    <LandingFooter :contacts="content.contacts" :year="year" />
    <LandingScrollbar />
  </div>
</template>
