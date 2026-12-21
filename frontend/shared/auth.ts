import type { CurrentUser } from "./types";

/** Где нужна сессия (как в старом auth.global.ts). */
export function needsUser(path: string): boolean {
  return path === "/test" || path.startsWith("/cabinet") || path.startsWith("/staff");
}

export function homeFor(user: CurrentUser | null | undefined): string {
  return user?.isStaff ? "/staff" : "/cabinet";
}

/**
 * Куда перенаправить до показа страницы, или null — показываем как есть.
 * Точная копия правил старого `app/middleware/auth.global.ts`:
 * временный пароль → /password; гость → /login?from=…; кандидат в /staff →
 * /cabinet; кандидат без знакомства → /cabinet/welcome?next=….
 */
export function authRedirect(path: string, fullPath: string, user: CurrentUser | null | undefined): string | null {
  if (!needsUser(path)) return null;
  if (user?.mustChangePassword) return "/password";
  if (!user) return `/login?from=${encodeURIComponent(fullPath)}`;
  if (path.startsWith("/staff") && !user.isStaff) return "/cabinet";
  if (path.startsWith("/cabinet") && path !== "/cabinet/welcome" && user.needsProfile) {
    return `/cabinet/welcome?next=${encodeURIComponent(fullPath)}`;
  }
  return null;
}

/** Редирект уже вошедшего со страницы /login. */
export function loginRedirect(user: CurrentUser | null | undefined): string | null {
  return user ? homeFor(user) : null;
}

/** После смены пароля: временный пароль снят — ведём по роли. */
export function afterPasswordChanged(user: CurrentUser | null | undefined): string {
  return homeFor(user);
}
