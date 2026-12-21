import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetRatingPage.vue";

const props = readIslandProps<Record<string, unknown>>("rating", {});
mountWhenReady("rating", Page, props as never);
