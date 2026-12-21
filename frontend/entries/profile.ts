import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetProfilePage.vue";

const props = readIslandProps<Record<string, unknown>>("profile", {});
mountWhenReady("profile", Page, props as never);
