import { describe, expect, it } from "vitest";

import { afterPasswordChanged, authRedirect, homeFor, loginRedirect, needsUser } from "../shared/auth";
import { safeNextPath, unwrapKey } from "../shared/api";
import type { CurrentUser } from "../shared/types";

function user(overrides: Partial<CurrentUser> = {}): CurrentUser {
  return {
    id: "u1",
    email: "candidate@demo.local",
    firstName: "Анна",
    lastName: "Смирнова",
    name: "Анна Смирнова",
    telegramUsername: null,
    hasTelegram: false,
    avatar: null,
    status: "ACTIVE",
    isOwner: false,
    isActive: true,
    permissions: [],
    isStaff: false,
    needsProfile: false,
    mustChangePassword: false,
    ...overrides,
  };
}

describe("auth-guard (порт auth.global.ts)", () => {
  const candidate = user();
  const staff = user({ isStaff: true, permissions: ["applications.review"] });
  const temporary = user({ mustChangePassword: true });
  const fresh = user({ needsProfile: true });

  it("нужна сессия только для /test, /cabinet и /staff", () => {
    expect(needsUser("/login")).toBe(false);
    expect(needsUser("/test")).toBe(true);
    expect(needsUser("/cabinet/application")).toBe(true);
    expect(needsUser("/staff/applications")).toBe(true);
  });

  it("гостя ведём на вход с адресом возврата", () => {
    expect(authRedirect("/cabinet", "/cabinet", null)).toBe("/login?from=%2Fcabinet");
    expect(authRedirect("/cabinet/application", "/cabinet/application?step=2", null)).toBe(
      "/login?from=%2Fcabinet%2Fapplication%3Fstep%3D2",
    );
  });

  it("временный пароль — раньше всего остального", () => {
    expect(authRedirect("/cabinet", "/cabinet", temporary)).toBe("/password");
    expect(authRedirect("/staff", "/staff", temporary)).toBe("/password");
  });

  it("кандидата не пускаем в /staff, организатора пускаем", () => {
    expect(authRedirect("/staff", "/staff", candidate)).toBe("/cabinet");
    expect(authRedirect("/staff", "/staff", staff)).toBeNull();
  });

  it("кандидат без знакомства — на /cabinet/welcome?next=…", () => {
    expect(authRedirect("/cabinet/application", "/cabinet/application", fresh)).toBe(
      "/cabinet/welcome?next=%2Fcabinet%2Fapplication",
    );
    expect(authRedirect("/cabinet/welcome", "/cabinet/welcome", fresh)).toBeNull();
    expect(authRedirect("/cabinet", "/cabinet", candidate)).toBeNull();
  });

  it("homeFor и вход уже вошедшего", () => {
    expect(homeFor(candidate)).toBe("/cabinet");
    expect(homeFor(staff)).toBe("/staff");
    expect(homeFor(null)).toBe("/cabinet");
    expect(loginRedirect(null)).toBeNull();
    expect(loginRedirect(candidate)).toBe("/cabinet");
    expect(loginRedirect(staff)).toBe("/staff");
    expect(afterPasswordChanged(candidate)).toBe("/cabinet");
    expect(afterPasswordChanged(staff)).toBe("/staff");
  });
});

describe("безопасный возврат и конверт ответа", () => {
  it("from пропускает только свой путь от корня", () => {
    expect(safeNextPath("/cabinet/application?step=2", "/cabinet")).toBe("/cabinet/application?step=2");
    expect(safeNextPath("//evil.example", "/cabinet")).toBe("/cabinet");
    expect(safeNextPath("https://evil.example", "/cabinet")).toBe("/cabinet");
    expect(safeNextPath("/cabinet\\evil", "/cabinet")).toBe("/cabinet");
    expect(safeNextPath("/cabinet\n", "/cabinet")).toBe("/cabinet");
    expect(safeNextPath(null, "/cabinet")).toBe("/cabinet");
  });

  it("unwrapKey понимает и старый {assessment}, и прямой ответ FastAPI", () => {
    expect(unwrapKey({ assessment: { title: "ЦО" } }, "assessment")).toEqual({ title: "ЦО" });
    expect(unwrapKey({ title: "ЦО" }, "assessment")).toEqual({ title: "ЦО" });
    expect(unwrapKey({ assessment: null }, "assessment")).toBeNull();
    expect(unwrapKey(null, "assessment")).toBeNull();
  });
});
