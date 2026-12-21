/** Строковые типы полей анкеты (совпадают с enum-ами Prisma/PostgreSQL). */
export type QuestionType = "SHORT_TEXT" | "LONG_TEXT" | "SINGLE_CHOICE" | "MULTI_CHOICE" | "URL";
export type QuestionFormat = "DIGITS" | "GROUP" | "PHONE" | "VK" | "TELEGRAM";
export type NotificationCategory = "SELECTION" | "MESSAGES" | "REVIEW" | "SYSTEM";
export type NotificationChannel = "INAPP" | "TELEGRAM" | "PUSH";
