import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetDailyPage.vue";

const props = readIslandProps<Record<string, unknown>>("daily", {});
mountWhenReady("daily", Page, props as never);
