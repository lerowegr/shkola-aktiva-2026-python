import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetInterviewPage.vue";

const props = readIslandProps<Record<string, unknown>>("interview", {});
mountWhenReady("interview", Page, props as never);
