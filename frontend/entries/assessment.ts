import "@shared/shell";

import { mountWhenReady, readIslandProps } from "@shared/mount";
import Page from "../islands/cabinet/CabinetAssessmentPage.vue";

const props = readIslandProps<Record<string, unknown>>("assessment", {});
mountWhenReady("assessment", Page, props as never);
