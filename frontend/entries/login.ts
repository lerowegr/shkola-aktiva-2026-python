import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/auth/LoginPage.vue";

const props = readIslandProps<Record<string, unknown>>("login", {});
mountWhenReady("login", Page, props as never);
