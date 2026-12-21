/**
 * Этапы отбора: чистые типы и вычисление состояния по датам.
 *
 * Серверная загрузка сезона живёт в Python (app.domain.stages); браузеру
 * нужны только типы и правило stageState для тестов и будущих страниц.
 */
export type StageState = "upcoming" | "open" | "closed";
export type StageKind = "APPLICATION" | "HOMEWORK" | "ASSESSMENT" | "INTERVIEW" | "RESULTS";
export type StageMode = "AUTO" | "OPEN" | "CLOSED";

export interface StageTiming {
  mode: StageMode;
  opensAt: Date | null;
  closesAt: Date | null;
}

export function stageState(stage: StageTiming, now: Date = new Date()): StageState {
  if (stage.mode === "OPEN") return "open";
  if (stage.mode === "CLOSED") return "closed";

  if (!stage.opensAt || now < stage.opensAt) return "upcoming";
  if (stage.closesAt && now >= stage.closesAt) return "closed";
  return "open";
}

export interface SeasonStage {
  id: string;
  kind: StageKind;
  title: string;
  order: number;
  opensAt: Date | null;
  closesAt: Date | null;
  state: StageState;
}

export interface CurrentSeason {
  id: string;
  slug: string;
  title: string;
  year: number;
  stages: SeasonStage[];
}
