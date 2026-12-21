/** Состояние этапа по датам и ручному режиму (порт lib/stages.ts, чистый модуль). */
export type StageState = "upcoming" | "open" | "closed";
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
