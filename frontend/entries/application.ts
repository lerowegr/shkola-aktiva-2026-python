import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetApplicationPage.vue";

const props = readIslandProps<Record<string, unknown>>("application", {});
mountWhenReady("application", Page, props as never);
