import type { StageState } from "@/shared/stages";

/**
 * Типы записи на собеседование для клиентских страниц. Сама бизнес-логика
 * записи живёт на сервере (Python); браузеру нужны только формы ответов.
 */
export type BookingResult = { ok: true; message: string } | { ok: false; message: string };

export interface CandidateInterview {
  state: StageState;
  /** Для записи нужны отправленная анкета и отметка явки на ЦО. */
  allowed: boolean;
  eligibilityMessage: string | null;
  final: "PASSED" | "REJECTED" | null;
  booking: {
    slotId: string;
    startsAt: Date;
    endsAt: Date;
    location: string;
    room: string | null;
    canChange: boolean;
    changeDeadline: Date;
  } | null;
  reschedulesUsed: number;
  bookingCancelled: boolean;
  slots: { id: string; startsAt: Date; endsAt: Date; location: string; room: string | null }[];
}
