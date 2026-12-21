import type { Actor } from "@/shared/permissions";

/**
 * Текущий человек вместе с правами. Только тип для клиента: на сервере
 * объект собирает Python (app.domain.users.actor).
 */
export interface CurrentUser extends Actor {
  id: string;
  email: string | null;
  firstName: string | null;
  lastName: string | null;
  /** Как обращаться в интерфейсе: «Имя Фамилия», или ник, или почта. */
  name: string;
  telegramUsername: string | null;
  hasTelegram: boolean;
  /** Своя аватарка (/api/avatars/…) — в шапке и у организаторов в списках. */
  avatar: string | null;
  status: "ACTIVE" | "BLOCKED";
  /** Есть хоть одно право или владелец — значит, пускаем в кабинет организатора. */
  isStaff: boolean;
  /** Кандидат ещё не прошёл знакомство (/cabinet/welcome): кабинет закрыт. */
  needsProfile: boolean;
  /** Вошёл временным паролем из бота — сначала задать свой (/password). */
  mustChangePassword: boolean;
}
