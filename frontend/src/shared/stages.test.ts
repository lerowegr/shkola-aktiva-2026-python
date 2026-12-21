import { describe, expect, it } from "vitest";

import { stageState } from "./stages";

const at = new Date("2026-10-10T12:00:00Z");

describe("stageState", () => {
  it("ручные режимы открывают и закрывают этап", () => {
    expect(stageState({ mode: "OPEN", opensAt: null, closesAt: null }, at)).toBe("open");
    expect(stageState({ mode: "CLOSED", opensAt: null, closesAt: null }, at)).toBe("closed");
  });

  it("автоматический режим считает по датам", () => {
    expect(stageState({ mode: "AUTO", opensAt: new Date("2026-10-11T00:00:00Z"), closesAt: null }, at)).toBe("upcoming");
    expect(stageState({ mode: "AUTO", opensAt: null, closesAt: null }, at)).toBe("upcoming");
    expect(stageState({ mode: "AUTO", opensAt: new Date("2026-10-09T00:00:00Z"), closesAt: new Date("2026-10-11T00:00:00Z") }, at)).toBe("open");
    expect(stageState({ mode: "AUTO", opensAt: new Date("2026-10-09T00:00:00Z"), closesAt: at }, at)).toBe("closed");
  });
});
