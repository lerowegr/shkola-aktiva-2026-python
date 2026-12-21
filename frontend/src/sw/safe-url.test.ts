import { describe, expect, it } from "vitest";

import { safeUrl } from "./safe-url";

const ORIGIN = "https://sha.example";

describe("safeUrl для push-уведомлений", () => {
  it("пропускает свой адрес", () => {
    expect(safeUrl("/cabinet/messages?thread=1", ORIGIN)).toBe("https://sha.example/cabinet/messages?thread=1");
    expect(safeUrl("https://sha.example/staff", ORIGIN)).toBe("https://sha.example/staff");
  });

  it("чужой origin, пустое и невалидное — на /cabinet", () => {
    expect(safeUrl("https://evil.example/phish", ORIGIN)).toBe("https://sha.example/cabinet");
    expect(safeUrl("//evil.example", ORIGIN)).toBe("https://sha.example/cabinet");
    expect(safeUrl(null, ORIGIN)).toBe("https://sha.example/cabinet");
    expect(safeUrl("javascript:alert(1)", ORIGIN)).toBe("https://sha.example/cabinet");
    expect(safeUrl("http://[::1", ORIGIN)).toBe("https://sha.example/cabinet");
  });
});
