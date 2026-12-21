import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetIndexPage.vue";

const props = readIslandProps<Record<string, unknown>>("cabinet-index", {});
mountWhenReady("cabinet-index", Page, props as never);
