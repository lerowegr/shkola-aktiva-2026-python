import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetParticipationPage.vue";

const props = readIslandProps<Record<string, unknown>>("participation", {});
mountWhenReady("participation", Page, props as never);
