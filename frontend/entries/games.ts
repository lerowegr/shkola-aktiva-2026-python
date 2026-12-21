import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetGamesPage.vue";

const props = readIslandProps<Record<string, unknown>>("games", {});
mountWhenReady("games", Page, props as never);
