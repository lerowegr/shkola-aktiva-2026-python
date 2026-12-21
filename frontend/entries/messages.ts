import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetMessagesPage.vue";

const props = readIslandProps<Record<string, unknown>>("messages", {});
mountWhenReady("messages", Page, props as never);
