import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetSettingsPage.vue";

const props = readIslandProps<Record<string, unknown>>("settings", {});
mountWhenReady("settings", Page, props as never);
