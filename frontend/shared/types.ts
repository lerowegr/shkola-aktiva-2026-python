/** Типы данных, которые сервер отдаёт в начальных данных и API кабинета. */

export type StageState = "upcoming" | "open" | "closed";
export type StageKind = "APPLICATION" | "HOMEWORK" | "ASSESSMENT" | "INTERVIEW" | "RESULTS";

export interface CurrentUser {
  id: string;
  email: string | null;
  firstName: string | null;
  lastName: string | null;
  name: string;
  telegramUsername: string | null;
  hasTelegram: boolean;
  avatar: string | null;
  status: "ACTIVE" | "BLOCKED";
  isOwner: boolean;
  isActive: boolean;
  permissions: string[];
  isStaff: boolean;
  needsProfile: boolean;
  mustChangePassword: boolean;
}

export interface SeasonStage {
  id: string;
  kind: StageKind;
  title: string;
  order: number;
  opensAt: string | null;
  closesAt: string | null;
  state: StageState;
  description?: string | null;
}

export interface Season {
  id: string;
  slug: string;
  title: string;
  year: number;
  stages: SeasonStage[];
}

export interface RuntimeConfig {
  appUrl: string;
  telegramBotUsername: string;
  vapidPublicKey: string;
  demo: boolean;
}

export type QuestionType = "SHORT_TEXT" | "LONG_TEXT" | "SINGLE_CHOICE" | "MULTI_CHOICE" | "URL";
export type QuestionFormat = "DIGITS" | "GROUP" | "PHONE" | "VK" | "TELEGRAM";
export type AnswerValue = string | string[];

export interface CandidateQuestion {
  id: string;
  section: string;
  type: QuestionType;
  label: string;
  help: string | null;
  required: boolean;
  options: string[];
  maxLength: number | null;
  minLength: number | null;
  format: QuestionFormat | null;
}

export interface CandidateSection {
  title: string;
  description: string | null;
  homework: boolean;
}

export interface CandidateApplication {
  seasonTitle: string;
  stage: { state: StageState; opensAt: string | null; closesAt: string | null };
  questions: CandidateQuestion[];
  sections: CandidateSection[];
  application: {
    id: string | null;
    status: "DRAFT" | "SUBMITTED";
    submittedAt: string | null;
    profile: { lastName: string; firstName: string; middleName: string; studentId: string };
    answers: Record<string, AnswerValue>;
  };
  editable: boolean;
}

export interface AssessmentDay {
  building: string | null;
  room: string | null;
  startsAt: string | null;
  note: string | null;
  title: string;
  reserve: boolean;
}

export interface CandidateSlot extends AssessmentDay {
  id: string;
  current: boolean;
  full: boolean;
  closed: boolean;
}

export interface CandidateAssessment {
  title: string;
  description: string | null;
  state: StageState;
  opensAt: string | null;
  closesAt: string | null;
  invite: {
    answer: "GOING" | "RESERVE" | "CANT" | null;
    reserveQueued: boolean;
    reserveOffered: boolean;
    invitedDay: string;
    faculty: string | null;
    session: AssessmentDay;
    reserve: AssessmentDay | null;
    day: AssessmentDay | null;
    canChange: boolean;
    changeClosesAt: string | null;
    slots: CandidateSlot[];
    reserveSlots: CandidateSlot[];
  } | null;
}

export interface CandidateInterview {
  state: StageState;
  allowed: boolean;
  eligibilityMessage: string | null;
  final: "PASSED" | "REJECTED" | null;
  booking: {
    slotId: string;
    startsAt: string;
    endsAt: string;
    location: string;
    room: string | null;
    canChange: boolean;
    changeDeadline: string;
  } | null;
  reschedulesUsed: number;
  bookingCancelled: boolean;
  slots: { id: string; startsAt: string; endsAt: string; location: string; room: string | null }[];
}

export interface ChatMessage {
  id: string;
  author: "CANDIDATE" | "STAFF" | "BOT";
  authorName?: string | null;
  text: string;
  via: "SITE" | "TELEGRAM";
  createdAt: string;
}

export interface InboxItem {
  id: string;
  category: "SELECTION" | "MESSAGES" | "REVIEW" | "SYSTEM";
  title: string;
  body: string | null;
  url: string | null;
  read: boolean;
  createdAt: string;
}

export interface PreferenceRow {
  category: "SELECTION" | "MESSAGES" | "REVIEW" | "SYSTEM";
  label: string;
  description: string;
  channels: { TELEGRAM: boolean; PUSH: boolean };
}

export interface ParticipationQuestions {
  consent: string;
  attending: string;
  passportName: string;
  passportNumber: string;
  passportDate: string;
  passportIssuer: string;
  citizenship: string;
  studentId: string;
  diet: string;
  conditions: string;
  medication: string;
  healthNotes: string;
  minor: string;
  scan: string;
}

export interface ParticipationForm {
  questions: ParticipationQuestions;
  submitted: boolean;
  attending: boolean | null;
  scanReceived: boolean;
  name: string;
  faculty: string | null;
  studentId: string | null;
}

export type DailyKind = "MEMORY" | "PIXEL" | "QUIZ";

export interface DailyStatus {
  date: string;
  kind: DailyKind;
  seed: number;
  solved: boolean;
  streak: number;
  best: number;
}

export interface Best {
  score: number;
  moves: number | null;
  durationMs: number;
}

export interface Standing {
  game: import("./lib/games/rules").GameKind;
  best: Best | null;
  rank: number | null;
  players: number;
  plays: number;
}

export interface BoardRow {
  rank: number;
  name: string;
  avatar: string | null;
  score: number;
  moves: number | null;
  durationMs: number;
  isMe: boolean;
  fullName: string | null;
}

export interface GameBoardData {
  game?: import("./lib/games/rules").GameKind;
  rows: BoardRow[];
  players: number;
  me?: { rank: number; players: number } | null;
}

export interface OverallRow {
  rank: number;
  name: string;
  avatar: string | null;
  points: number;
  played: number;
  isMe: boolean;
  fullName: string | null;
  breakdown?: { game: string; rank: number; points: number }[];
}

export interface OverallRating {
  rows: OverallRow[];
  players: number;
  me: { rank: number; points: number; players: number } | null;
}

export interface TestData {
  done: { score: number; total: number; completedAt?: string; fromBot?: boolean } | null;
  questions: { id: string; text: string; options: string[] }[];
}

export interface OnboardingKnown {
  lastName: string;
  firstName: string;
  middleName: string;
  course: string;
  faculty: string;
  studentId: string;
  phone: string;
  done: boolean;
  needsCredentials: boolean;
  login: string;
  email: string;
}

export interface ProfileData {
  nickname: string | null;
  avatar: string | null;
  displayName: string;
  nicknameChangedAt?: string | null;
}

export interface ArrivalPoll {
  title: string;
  body: string | null;
  options: string[];
  answered: boolean;
}

export interface ActionResult {
  ok: boolean;
  message?: string;
  [extra: string]: unknown;
}
