import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetArrivalPage.vue";

const props = readIslandProps<Record<string, unknown>>("arrival", {});
mountWhenReady("arrival", Page, props as never);
