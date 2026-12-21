import { navigate, safeNextPath } from "./api";
import { refreshSession } from "./session";

/** Запасной вариант: если сессия не перечиталась, ведём по роли/кабинету. */
export async function refreshSessionSafe() {
  try {
    return await refreshSession();
  } catch {
    return null;
  }
}

export { navigate, safeNextPath };
