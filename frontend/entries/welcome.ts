import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/auth/WelcomePage.vue";

const props = readIslandProps<Record<string, unknown>>("welcome", {});
mountWhenReady("welcome", Page, props as never);
