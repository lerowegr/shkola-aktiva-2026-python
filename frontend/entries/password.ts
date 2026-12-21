import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/auth/PasswordPage.vue";

const props = readIslandProps<Record<string, unknown>>("password", {});
mountWhenReady("password", Page, props as never);
