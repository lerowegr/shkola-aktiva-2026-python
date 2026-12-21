import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/auth/InvitePage.vue";

const props = readIslandProps<Record<string, unknown>>("invite", {});
mountWhenReady("invite", Page, props as never);
