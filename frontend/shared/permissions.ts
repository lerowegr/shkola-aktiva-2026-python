/** Права платформы (клиентская копия lib/permissions.ts). */
export interface Actor {
  isOwner: boolean;
  isActive: boolean;
  permissions: readonly string[];
}

export const PERMISSION_KEYS = [
  "applications.review",
  "applications.view_all",
  "applications.assign",
  "applications.decide",
  "messages.reply",
  "interviews.manage",
  "stages.manage",
  "forms.manage",
  "users.manage",
  "roles.manage",
  "notifications.broadcast",
  "content.manage",
  "dashboards.view",
  "audit.view",
] as const;

const KNOWN = new Set<string>(PERMISSION_KEYS);

export function isKnownPermission(key: string): boolean {
  return KNOWN.has(key);
}

export function can(actor: Actor, permission: string): boolean {
  if (!isKnownPermission(permission)) return false;
  if (actor.isOwner) return true;
  if (!actor.isActive) return false;
  return actor.permissions.includes(permission);
}

export function canAny(actor: Actor, permissions: readonly string[]): boolean {
  return permissions.some((permission) => can(actor, permission));
}

export function missingPermissions(actor: Actor, permissions: readonly string[]): string[] {
  return permissions.filter((permission) => !can(actor, permission));
}

export function canGrantRole(actor: Actor, rolePermissions: readonly string[]): boolean {
  return missingPermissions(actor, rolePermissions).length === 0;
}

export function sanitizePermissions(keys: readonly string[]): string[] {
  return [...new Set(keys.filter(isKnownPermission))];
}
