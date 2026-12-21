import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetGamePage.vue";

const props = readIslandProps<Record<string, unknown>>("game", {});
mountWhenReady("game", Page, props as never);
