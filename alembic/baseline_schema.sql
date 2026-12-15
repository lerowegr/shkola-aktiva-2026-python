--
-- PostgreSQL database dump
--


-- Dumped from database version 16.14 (Homebrew)
-- Dumped by pg_dump version 16.14 (Homebrew)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: ApplicationStatus; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."ApplicationStatus" AS ENUM (
    'DRAFT',
    'SUBMITTED'
);


--
-- Name: AssessmentAnswer; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."AssessmentAnswer" AS ENUM (
    'GOING',
    'RESERVE',
    'CANT'
);


--
-- Name: DecisionOutcome; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."DecisionOutcome" AS ENUM (
    'PASSED',
    'REJECTED',
    'RESERVE'
);


--
-- Name: DeliveryStatus; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."DeliveryStatus" AS ENUM (
    'PENDING',
    'SENT',
    'FAILED',
    'SKIPPED'
);


--
-- Name: GameKind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."GameKind" AS ENUM (
    'MEMORY',
    'SLIDE',
    'CATCH',
    'TETRIS',
    'PIXEL',
    'SNAKE',
    'QUIZ',
    'MERGE'
);


--
-- Name: MessageAuthor; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."MessageAuthor" AS ENUM (
    'CANDIDATE',
    'STAFF',
    'BOT'
);


--
-- Name: MessageVia; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."MessageVia" AS ENUM (
    'SITE',
    'TELEGRAM'
);


--
-- Name: NotificationCategory; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."NotificationCategory" AS ENUM (
    'SELECTION',
    'MESSAGES',
    'REVIEW',
    'SYSTEM'
);


--
-- Name: NotificationChannel; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."NotificationChannel" AS ENUM (
    'INAPP',
    'TELEGRAM',
    'PUSH'
);


--
-- Name: QuestionFormat; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."QuestionFormat" AS ENUM (
    'DIGITS',
    'GROUP',
    'PHONE',
    'VK',
    'TELEGRAM'
);


--
-- Name: QuestionType; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."QuestionType" AS ENUM (
    'SHORT_TEXT',
    'LONG_TEXT',
    'SINGLE_CHOICE',
    'MULTI_CHOICE',
    'URL'
);


--
-- Name: StageKind; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."StageKind" AS ENUM (
    'APPLICATION',
    'HOMEWORK',
    'ASSESSMENT',
    'INTERVIEW',
    'RESULTS'
);


--
-- Name: StageMode; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."StageMode" AS ENUM (
    'AUTO',
    'OPEN',
    'CLOSED'
);


--
-- Name: UserStatus; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public."UserStatus" AS ENUM (
    'ACTIVE',
    'BLOCKED'
);


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: answers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.answers (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "questionId" text NOT NULL,
    value jsonb NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: applications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.applications (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "userId" text NOT NULL,
    status public."ApplicationStatus" DEFAULT 'DRAFT'::public."ApplicationStatus" NOT NULL,
    "lastName" text,
    "firstName" text,
    "middleName" text,
    "studentId" text,
    "submittedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    "interviewReschedulesUsed" integer DEFAULT 0 NOT NULL
);


--
-- Name: assessment_experts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_experts (
    "groupId" text NOT NULL,
    "userId" text NOT NULL
);


--
-- Name: assessment_group_notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_group_notes (
    id text NOT NULL,
    "groupId" text NOT NULL,
    "authorId" text NOT NULL,
    text text NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: assessment_groups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_groups (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    title text NOT NULL,
    building text,
    room text,
    "startsAt" timestamp(3) without time zone,
    note text,
    notified jsonb,
    "notifiedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    "sessionId" text,
    faculty text
);


--
-- Name: assessment_invites; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_invites (
    id text NOT NULL,
    "sessionId" text NOT NULL,
    "applicationId" text NOT NULL,
    "invitedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    answer public."AssessmentAnswer",
    "answeredAt" timestamp(3) without time zone,
    "remindedAt" timestamp(3) without time zone,
    attended boolean DEFAULT false NOT NULL,
    "reserveQueued" boolean DEFAULT false NOT NULL,
    "invitedDay" text,
    "invitedFaculty" text,
    "reserveOffered" boolean DEFAULT false NOT NULL
);


--
-- Name: assessment_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_members (
    id text NOT NULL,
    "groupId" text NOT NULL,
    "applicationId" text NOT NULL,
    "addedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: assessment_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_sessions (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    title text NOT NULL,
    building text,
    room text,
    "startsAt" timestamp(3) without time zone NOT NULL,
    note text,
    faculties text[] DEFAULT ARRAY[]::text[],
    reserve boolean DEFAULT false NOT NULL,
    invited jsonb,
    "invitedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    capacity integer DEFAULT 50 NOT NULL
);


--
-- Name: assessment_task_notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_task_notes (
    id text NOT NULL,
    "taskId" text NOT NULL,
    "applicationId" text NOT NULL,
    "authorId" text NOT NULL,
    text text NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: assessment_tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assessment_tasks (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    title text NOT NULL,
    "order" integer NOT NULL,
    active boolean DEFAULT true NOT NULL
);


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    id text NOT NULL,
    "actorId" text,
    action text NOT NULL,
    "entityType" text,
    "entityId" text,
    meta jsonb,
    ip text,
    "userAgent" text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: criteria; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.criteria (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "order" integer NOT NULL,
    title text NOT NULL,
    badge text,
    "maxScore" integer NOT NULL,
    levels jsonb NOT NULL,
    description text,
    indicators text,
    examples text
);


--
-- Name: daily_solutions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.daily_solutions (
    id text NOT NULL,
    "userId" text NOT NULL,
    date text NOT NULL,
    kind text NOT NULL,
    score integer NOT NULL,
    "timeMs" integer NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: email_login_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.email_login_codes (
    id text NOT NULL,
    email text NOT NULL,
    "codeHash" text NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    "expiresAt" timestamp(3) without time zone NOT NULL,
    "consumedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: final_decision_comments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.final_decision_comments (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "authorId" text,
    body character varying(1200) NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: form_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.form_questions (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "order" integer NOT NULL,
    section text NOT NULL,
    type public."QuestionType" NOT NULL,
    label text NOT NULL,
    help text,
    required boolean DEFAULT true NOT NULL,
    options text[],
    "maxLength" integer,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    format public."QuestionFormat",
    "minLength" integer
);


--
-- Name: form_sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.form_sections (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "order" integer NOT NULL,
    title text NOT NULL,
    description text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    homework boolean DEFAULT false NOT NULL
);


--
-- Name: game_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.game_results (
    id text NOT NULL,
    "userId" text NOT NULL,
    game public."GameKind" NOT NULL,
    score integer NOT NULL,
    moves integer,
    "durationMs" integer NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: interview_bookings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interview_bookings (
    id text NOT NULL,
    "slotId" text NOT NULL,
    "applicationId" text NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "cancelledAt" timestamp(3) without time zone
);


--
-- Name: interview_notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interview_notes (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "questionId" text NOT NULL,
    "authorId" text NOT NULL,
    note text NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: interview_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interview_questions (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "order" integer NOT NULL,
    block text NOT NULL,
    text text NOT NULL,
    intro boolean DEFAULT false NOT NULL
);


--
-- Name: interview_slots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interview_slots (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "startsAt" timestamp(3) without time zone NOT NULL,
    "endsAt" timestamp(3) without time zone NOT NULL,
    location text NOT NULL,
    capacity integer DEFAULT 1 NOT NULL,
    "createdById" text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    room text,
    "archivedAt" timestamp(3) without time zone
);


--
-- Name: login_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.login_attempts (
    id text NOT NULL,
    email text NOT NULL,
    ip text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: markers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.markers (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "order" integer NOT NULL,
    title text NOT NULL,
    example text
);


--
-- Name: message_threads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.message_threads (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "candidateId" text NOT NULL,
    "lastMessageAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "staffReadAt" timestamp(3) without time zone,
    "candidateReadAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.messages (
    id text NOT NULL,
    "threadId" text NOT NULL,
    author public."MessageAuthor" NOT NULL,
    "authorId" text,
    text text NOT NULL,
    via public."MessageVia" DEFAULT 'SITE'::public."MessageVia" NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: notification_deliveries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_deliveries (
    id text NOT NULL,
    "notificationId" text NOT NULL,
    "userId" text NOT NULL,
    channel public."NotificationChannel" NOT NULL,
    status public."DeliveryStatus" DEFAULT 'PENDING'::public."DeliveryStatus" NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    "scheduledAt" timestamp(3) without time zone NOT NULL,
    "sentAt" timestamp(3) without time zone,
    error text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: notification_preferences; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_preferences (
    id text NOT NULL,
    "userId" text NOT NULL,
    channel public."NotificationChannel" NOT NULL,
    category public."NotificationCategory" NOT NULL,
    enabled boolean DEFAULT true NOT NULL
);


--
-- Name: notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notifications (
    id text NOT NULL,
    "userId" text NOT NULL,
    category public."NotificationCategory" NOT NULL,
    title text NOT NULL,
    body text,
    url text,
    key text,
    "readAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "arrivalAnswer" boolean,
    "arrivalOptions" text[] DEFAULT ARRAY[]::text[] NOT NULL,
    "arrivalChoice" integer
);


--
-- Name: participation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.participation (
    "applicationId" text NOT NULL,
    "invitedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    questions jsonb NOT NULL,
    "submittedAt" timestamp(3) without time zone,
    attending boolean,
    answers jsonb,
    "consentScan" bytea,
    "scanMime" text
);


--
-- Name: push_subscriptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.push_subscriptions (
    id text NOT NULL,
    "userId" text NOT NULL,
    endpoint text NOT NULL,
    p256dh text NOT NULL,
    auth text NOT NULL,
    "userAgent" text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: quiz_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.quiz_attempts (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "userId" text,
    "telegramId" text,
    score integer NOT NULL,
    total integer NOT NULL,
    "durationMs" integer NOT NULL,
    answers jsonb NOT NULL,
    profile jsonb,
    source text DEFAULT 'SITE'::text NOT NULL,
    "completedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: quiz_questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.quiz_questions (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "order" integer NOT NULL,
    text text NOT NULL,
    options text[],
    correct integer NOT NULL,
    "isActive" boolean DEFAULT true NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: review_markers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_markers (
    id text NOT NULL,
    "reviewId" text NOT NULL,
    "markerId" text NOT NULL,
    note text NOT NULL
);


--
-- Name: review_scores; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_scores (
    id text NOT NULL,
    "reviewId" text NOT NULL,
    "criterionId" text NOT NULL,
    score integer NOT NULL,
    comment text
);


--
-- Name: reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.reviews (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "reviewerId" text NOT NULL,
    comment text,
    "assignedById" text,
    "assignedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedById" text,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    "releasedAt" timestamp(3) without time zone
);


--
-- Name: roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.roles (
    id text NOT NULL,
    name text NOT NULL,
    slug text NOT NULL,
    description text,
    color text,
    permissions text[],
    "isSystem" boolean DEFAULT false NOT NULL,
    priority integer DEFAULT 0 NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: seasons; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.seasons (
    id text NOT NULL,
    slug text NOT NULL,
    title text NOT NULL,
    year integer NOT NULL,
    "isCurrent" boolean DEFAULT false NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sessions (
    id text NOT NULL,
    "sessionToken" text NOT NULL,
    "userId" text NOT NULL,
    expires timestamp(3) without time zone NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.settings (
    id text DEFAULT 'default'::text NOT NULL,
    data jsonb NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL
);


--
-- Name: site_contents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_contents (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    data jsonb NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    "updatedById" text
);


--
-- Name: site_images; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_images (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    "storageKey" text NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    bytes integer NOT NULL,
    "createdById" text,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: slot_interviewers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.slot_interviewers (
    id text NOT NULL,
    "slotId" text NOT NULL,
    "userId" text NOT NULL
);


--
-- Name: staff_invites; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.staff_invites (
    id text NOT NULL,
    "tokenHash" text NOT NULL,
    "userId" text NOT NULL,
    "createdById" text,
    "expiresAt" timestamp(3) without time zone NOT NULL,
    "usedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: stage_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stage_decisions (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    outcome public."DecisionOutcome" NOT NULL,
    "decidedById" text,
    "decidedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "publishedAt" timestamp(3) without time zone
);


--
-- Name: stages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.stages (
    id text NOT NULL,
    "seasonId" text NOT NULL,
    kind public."StageKind" NOT NULL,
    title text NOT NULL,
    "order" integer NOT NULL,
    "opensAt" timestamp(3) without time zone,
    "closesAt" timestamp(3) without time zone,
    mode public."StageMode" DEFAULT 'AUTO'::public."StageMode" NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    description text
);


--
-- Name: submissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.submissions (
    id text NOT NULL,
    "applicationId" text NOT NULL,
    "stageKind" public."StageKind" NOT NULL,
    "uploadId" text,
    text text,
    via public."MessageVia" DEFAULT 'SITE'::public."MessageVia" NOT NULL,
    "submittedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "replacedAt" timestamp(3) without time zone
);


--
-- Name: telegram_link_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.telegram_link_codes (
    id text NOT NULL,
    code text NOT NULL,
    "userId" text NOT NULL,
    "expiresAt" timestamp(3) without time zone NOT NULL,
    "consumedAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: telegram_login_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.telegram_login_codes (
    id text NOT NULL,
    code text NOT NULL,
    "telegramId" text,
    "userId" text,
    "consumedAt" timestamp(3) without time zone,
    "expiresAt" timestamp(3) without time zone NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: uploads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uploads (
    id text NOT NULL,
    "userId" text NOT NULL,
    filename text NOT NULL,
    mime text NOT NULL,
    size integer NOT NULL,
    "storageKey" text NOT NULL,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: user_roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_roles (
    id text NOT NULL,
    "userId" text NOT NULL,
    "roleId" text NOT NULL,
    "assignedById" text,
    "assignedAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: users_seq_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_seq_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id text NOT NULL,
    email text,
    "emailVerifiedAt" timestamp(3) without time zone,
    "telegramId" text,
    "telegramUsername" text,
    "firstName" text,
    "lastName" text,
    status public."UserStatus" DEFAULT 'ACTIVE'::public."UserStatus" NOT NULL,
    "isOwner" boolean DEFAULT false NOT NULL,
    "passwordHash" text,
    "passwordSetAt" timestamp(3) without time zone,
    "createdAt" timestamp(3) without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    "updatedAt" timestamp(3) without time zone NOT NULL,
    nickname text,
    "nicknameNorm" text,
    "nicknameChangedAt" timestamp(3) without time zone,
    "avatarKey" text,
    seq integer DEFAULT nextval('public.users_seq_seq'::regclass) NOT NULL,
    "onboardedAt" timestamp(3) without time zone,
    course text,
    faculty text,
    "middleName" text,
    phone text,
    "studentId" text,
    login text,
    "tempPasswordHash" text,
    "tempPasswordExpiresAt" timestamp(3) without time zone,
    "mustChangePassword" boolean DEFAULT false NOT NULL
);


--
-- Name: answers answers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.answers
    ADD CONSTRAINT answers_pkey PRIMARY KEY (id);


--
-- Name: applications applications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_pkey PRIMARY KEY (id);


--
-- Name: assessment_experts assessment_experts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_experts
    ADD CONSTRAINT assessment_experts_pkey PRIMARY KEY ("groupId", "userId");


--
-- Name: assessment_group_notes assessment_group_notes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_group_notes
    ADD CONSTRAINT assessment_group_notes_pkey PRIMARY KEY (id);


--
-- Name: assessment_groups assessment_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_groups
    ADD CONSTRAINT assessment_groups_pkey PRIMARY KEY (id);


--
-- Name: assessment_invites assessment_invites_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_invites
    ADD CONSTRAINT assessment_invites_pkey PRIMARY KEY (id);


--
-- Name: assessment_members assessment_members_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_members
    ADD CONSTRAINT assessment_members_pkey PRIMARY KEY (id);


--
-- Name: assessment_sessions assessment_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_sessions
    ADD CONSTRAINT assessment_sessions_pkey PRIMARY KEY (id);


--
-- Name: assessment_task_notes assessment_task_notes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_task_notes
    ADD CONSTRAINT assessment_task_notes_pkey PRIMARY KEY (id);


--
-- Name: assessment_tasks assessment_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_tasks
    ADD CONSTRAINT assessment_tasks_pkey PRIMARY KEY (id);


--
-- Name: audit_logs audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);


--
-- Name: criteria criteria_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.criteria
    ADD CONSTRAINT criteria_pkey PRIMARY KEY (id);


--
-- Name: daily_solutions daily_solutions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.daily_solutions
    ADD CONSTRAINT daily_solutions_pkey PRIMARY KEY (id);


--
-- Name: email_login_codes email_login_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_login_codes
    ADD CONSTRAINT email_login_codes_pkey PRIMARY KEY (id);


--
-- Name: final_decision_comments final_decision_comments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.final_decision_comments
    ADD CONSTRAINT final_decision_comments_pkey PRIMARY KEY (id);


--
-- Name: form_questions form_questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.form_questions
    ADD CONSTRAINT form_questions_pkey PRIMARY KEY (id);


--
-- Name: form_sections form_sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.form_sections
    ADD CONSTRAINT form_sections_pkey PRIMARY KEY (id);


--
-- Name: game_results game_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_results
    ADD CONSTRAINT game_results_pkey PRIMARY KEY (id);


--
-- Name: interview_bookings interview_bookings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_bookings
    ADD CONSTRAINT interview_bookings_pkey PRIMARY KEY (id);


--
-- Name: interview_notes interview_notes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_notes
    ADD CONSTRAINT interview_notes_pkey PRIMARY KEY (id);


--
-- Name: interview_questions interview_questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_questions
    ADD CONSTRAINT interview_questions_pkey PRIMARY KEY (id);


--
-- Name: interview_slots interview_slots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_slots
    ADD CONSTRAINT interview_slots_pkey PRIMARY KEY (id);


--
-- Name: login_attempts login_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.login_attempts
    ADD CONSTRAINT login_attempts_pkey PRIMARY KEY (id);


--
-- Name: markers markers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.markers
    ADD CONSTRAINT markers_pkey PRIMARY KEY (id);


--
-- Name: message_threads message_threads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message_threads
    ADD CONSTRAINT message_threads_pkey PRIMARY KEY (id);


--
-- Name: messages messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_pkey PRIMARY KEY (id);


--
-- Name: notification_deliveries notification_deliveries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_deliveries
    ADD CONSTRAINT notification_deliveries_pkey PRIMARY KEY (id);


--
-- Name: notification_preferences notification_preferences_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_preferences
    ADD CONSTRAINT notification_preferences_pkey PRIMARY KEY (id);


--
-- Name: notifications notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);


--
-- Name: participation participation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.participation
    ADD CONSTRAINT participation_pkey PRIMARY KEY ("applicationId");


--
-- Name: push_subscriptions push_subscriptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.push_subscriptions
    ADD CONSTRAINT push_subscriptions_pkey PRIMARY KEY (id);


--
-- Name: quiz_attempts quiz_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quiz_attempts
    ADD CONSTRAINT quiz_attempts_pkey PRIMARY KEY (id);


--
-- Name: quiz_questions quiz_questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quiz_questions
    ADD CONSTRAINT quiz_questions_pkey PRIMARY KEY (id);


--
-- Name: review_markers review_markers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_markers
    ADD CONSTRAINT review_markers_pkey PRIMARY KEY (id);


--
-- Name: review_scores review_scores_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_scores
    ADD CONSTRAINT review_scores_pkey PRIMARY KEY (id);


--
-- Name: reviews reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reviews
    ADD CONSTRAINT reviews_pkey PRIMARY KEY (id);


--
-- Name: roles roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.roles
    ADD CONSTRAINT roles_pkey PRIMARY KEY (id);


--
-- Name: seasons seasons_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.seasons
    ADD CONSTRAINT seasons_pkey PRIMARY KEY (id);


--
-- Name: sessions sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT sessions_pkey PRIMARY KEY (id);


--
-- Name: settings settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.settings
    ADD CONSTRAINT settings_pkey PRIMARY KEY (id);


--
-- Name: site_contents site_contents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_contents
    ADD CONSTRAINT site_contents_pkey PRIMARY KEY (id);


--
-- Name: site_images site_images_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_images
    ADD CONSTRAINT site_images_pkey PRIMARY KEY (id);


--
-- Name: slot_interviewers slot_interviewers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slot_interviewers
    ADD CONSTRAINT slot_interviewers_pkey PRIMARY KEY (id);


--
-- Name: staff_invites staff_invites_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.staff_invites
    ADD CONSTRAINT staff_invites_pkey PRIMARY KEY (id);


--
-- Name: stage_decisions stage_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stage_decisions
    ADD CONSTRAINT stage_decisions_pkey PRIMARY KEY (id);


--
-- Name: stages stages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stages
    ADD CONSTRAINT stages_pkey PRIMARY KEY (id);


--
-- Name: submissions submissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.submissions
    ADD CONSTRAINT submissions_pkey PRIMARY KEY (id);


--
-- Name: telegram_link_codes telegram_link_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.telegram_link_codes
    ADD CONSTRAINT telegram_link_codes_pkey PRIMARY KEY (id);


--
-- Name: telegram_login_codes telegram_login_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.telegram_login_codes
    ADD CONSTRAINT telegram_login_codes_pkey PRIMARY KEY (id);


--
-- Name: uploads uploads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploads
    ADD CONSTRAINT uploads_pkey PRIMARY KEY (id);


--
-- Name: user_roles user_roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_roles
    ADD CONSTRAINT user_roles_pkey PRIMARY KEY (id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: answers_applicationId_questionId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "answers_applicationId_questionId_key" ON public.answers USING btree ("applicationId", "questionId");


--
-- Name: applications_seasonId_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "applications_seasonId_status_idx" ON public.applications USING btree ("seasonId", status);


--
-- Name: applications_seasonId_userId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "applications_seasonId_userId_key" ON public.applications USING btree ("seasonId", "userId");


--
-- Name: assessment_group_notes_groupId_authorId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "assessment_group_notes_groupId_authorId_key" ON public.assessment_group_notes USING btree ("groupId", "authorId");


--
-- Name: assessment_groups_seasonId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_groups_seasonId_idx" ON public.assessment_groups USING btree ("seasonId");


--
-- Name: assessment_invites_applicationId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "assessment_invites_applicationId_key" ON public.assessment_invites USING btree ("applicationId");


--
-- Name: assessment_invites_sessionId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_invites_sessionId_idx" ON public.assessment_invites USING btree ("sessionId");


--
-- Name: assessment_members_applicationId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "assessment_members_applicationId_key" ON public.assessment_members USING btree ("applicationId");


--
-- Name: assessment_members_groupId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_members_groupId_idx" ON public.assessment_members USING btree ("groupId");


--
-- Name: assessment_sessions_seasonId_startsAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_sessions_seasonId_startsAt_idx" ON public.assessment_sessions USING btree ("seasonId", "startsAt");


--
-- Name: assessment_task_notes_applicationId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_task_notes_applicationId_idx" ON public.assessment_task_notes USING btree ("applicationId");


--
-- Name: assessment_task_notes_taskId_applicationId_authorId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "assessment_task_notes_taskId_applicationId_authorId_key" ON public.assessment_task_notes USING btree ("taskId", "applicationId", "authorId");


--
-- Name: assessment_tasks_seasonId_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "assessment_tasks_seasonId_order_idx" ON public.assessment_tasks USING btree ("seasonId", "order");


--
-- Name: audit_logs_action_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "audit_logs_action_createdAt_idx" ON public.audit_logs USING btree (action, "createdAt");


--
-- Name: audit_logs_actorId_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "audit_logs_actorId_createdAt_idx" ON public.audit_logs USING btree ("actorId", "createdAt");


--
-- Name: audit_logs_entityType_entityId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "audit_logs_entityType_entityId_idx" ON public.audit_logs USING btree ("entityType", "entityId");


--
-- Name: criteria_seasonId_stageKind_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "criteria_seasonId_stageKind_order_idx" ON public.criteria USING btree ("seasonId", "stageKind", "order");


--
-- Name: daily_solutions_date_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX daily_solutions_date_idx ON public.daily_solutions USING btree (date);


--
-- Name: daily_solutions_userId_date_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "daily_solutions_userId_date_key" ON public.daily_solutions USING btree ("userId", date);


--
-- Name: email_login_codes_email_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "email_login_codes_email_createdAt_idx" ON public.email_login_codes USING btree (email, "createdAt");


--
-- Name: final_decision_comments_applicationId_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "final_decision_comments_applicationId_createdAt_idx" ON public.final_decision_comments USING btree ("applicationId", "createdAt");


--
-- Name: form_questions_seasonId_stageKind_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "form_questions_seasonId_stageKind_order_idx" ON public.form_questions USING btree ("seasonId", "stageKind", "order");


--
-- Name: form_sections_seasonId_stageKind_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "form_sections_seasonId_stageKind_order_idx" ON public.form_sections USING btree ("seasonId", "stageKind", "order");


--
-- Name: form_sections_seasonId_stageKind_title_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "form_sections_seasonId_stageKind_title_key" ON public.form_sections USING btree ("seasonId", "stageKind", title);


--
-- Name: game_results_game_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "game_results_game_userId_idx" ON public.game_results USING btree (game, "userId");


--
-- Name: interview_bookings_applicationId_cancelledAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "interview_bookings_applicationId_cancelledAt_idx" ON public.interview_bookings USING btree ("applicationId", "cancelledAt");


--
-- Name: interview_bookings_slotId_cancelledAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "interview_bookings_slotId_cancelledAt_idx" ON public.interview_bookings USING btree ("slotId", "cancelledAt");


--
-- Name: interview_notes_applicationId_questionId_authorId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "interview_notes_applicationId_questionId_authorId_key" ON public.interview_notes USING btree ("applicationId", "questionId", "authorId");


--
-- Name: interview_questions_seasonId_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "interview_questions_seasonId_order_idx" ON public.interview_questions USING btree ("seasonId", "order");


--
-- Name: interview_slots_seasonId_startsAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "interview_slots_seasonId_startsAt_idx" ON public.interview_slots USING btree ("seasonId", "startsAt");


--
-- Name: login_attempts_email_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "login_attempts_email_createdAt_idx" ON public.login_attempts USING btree (email, "createdAt");


--
-- Name: markers_seasonId_stageKind_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "markers_seasonId_stageKind_order_idx" ON public.markers USING btree ("seasonId", "stageKind", "order");


--
-- Name: message_threads_seasonId_candidateId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "message_threads_seasonId_candidateId_key" ON public.message_threads USING btree ("seasonId", "candidateId");


--
-- Name: message_threads_seasonId_lastMessageAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "message_threads_seasonId_lastMessageAt_idx" ON public.message_threads USING btree ("seasonId", "lastMessageAt");


--
-- Name: messages_threadId_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "messages_threadId_createdAt_idx" ON public.messages USING btree ("threadId", "createdAt");


--
-- Name: notification_deliveries_notificationId_channel_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "notification_deliveries_notificationId_channel_key" ON public.notification_deliveries USING btree ("notificationId", channel);


--
-- Name: notification_deliveries_status_scheduledAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "notification_deliveries_status_scheduledAt_idx" ON public.notification_deliveries USING btree (status, "scheduledAt");


--
-- Name: notification_preferences_userId_channel_category_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "notification_preferences_userId_channel_category_key" ON public.notification_preferences USING btree ("userId", channel, category);


--
-- Name: notifications_userId_key_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "notifications_userId_key_key" ON public.notifications USING btree ("userId", key);


--
-- Name: notifications_userId_readAt_createdAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "notifications_userId_readAt_createdAt_idx" ON public.notifications USING btree ("userId", "readAt", "createdAt");


--
-- Name: participation_submittedAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "participation_submittedAt_idx" ON public.participation USING btree ("submittedAt");


--
-- Name: push_subscriptions_endpoint_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX push_subscriptions_endpoint_key ON public.push_subscriptions USING btree (endpoint);


--
-- Name: push_subscriptions_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "push_subscriptions_userId_idx" ON public.push_subscriptions USING btree ("userId");


--
-- Name: quiz_attempts_seasonId_telegramId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "quiz_attempts_seasonId_telegramId_key" ON public.quiz_attempts USING btree ("seasonId", "telegramId");


--
-- Name: quiz_attempts_seasonId_userId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "quiz_attempts_seasonId_userId_key" ON public.quiz_attempts USING btree ("seasonId", "userId");


--
-- Name: quiz_questions_seasonId_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "quiz_questions_seasonId_order_idx" ON public.quiz_questions USING btree ("seasonId", "order");


--
-- Name: review_markers_reviewId_markerId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "review_markers_reviewId_markerId_key" ON public.review_markers USING btree ("reviewId", "markerId");


--
-- Name: review_scores_reviewId_criterionId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "review_scores_reviewId_criterionId_key" ON public.review_scores USING btree ("reviewId", "criterionId");


--
-- Name: reviews_applicationId_stageKind_reviewerId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "reviews_applicationId_stageKind_reviewerId_key" ON public.reviews USING btree ("applicationId", "stageKind", "reviewerId");


--
-- Name: reviews_reviewerId_stageKind_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "reviews_reviewerId_stageKind_idx" ON public.reviews USING btree ("reviewerId", "stageKind");


--
-- Name: roles_name_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX roles_name_key ON public.roles USING btree (name);


--
-- Name: roles_slug_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX roles_slug_key ON public.roles USING btree (slug);


--
-- Name: seasons_slug_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX seasons_slug_key ON public.seasons USING btree (slug);


--
-- Name: sessions_sessionToken_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "sessions_sessionToken_key" ON public.sessions USING btree ("sessionToken");


--
-- Name: sessions_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "sessions_userId_idx" ON public.sessions USING btree ("userId");


--
-- Name: site_contents_seasonId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "site_contents_seasonId_key" ON public.site_contents USING btree ("seasonId");


--
-- Name: site_images_seasonId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "site_images_seasonId_idx" ON public.site_images USING btree ("seasonId");


--
-- Name: site_images_storageKey_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "site_images_storageKey_key" ON public.site_images USING btree ("storageKey");


--
-- Name: slot_interviewers_slotId_userId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "slot_interviewers_slotId_userId_key" ON public.slot_interviewers USING btree ("slotId", "userId");


--
-- Name: slot_interviewers_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "slot_interviewers_userId_idx" ON public.slot_interviewers USING btree ("userId");


--
-- Name: staff_invites_tokenHash_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "staff_invites_tokenHash_key" ON public.staff_invites USING btree ("tokenHash");


--
-- Name: staff_invites_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "staff_invites_userId_idx" ON public.staff_invites USING btree ("userId");


--
-- Name: stage_decisions_applicationId_stageKind_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "stage_decisions_applicationId_stageKind_key" ON public.stage_decisions USING btree ("applicationId", "stageKind");


--
-- Name: stage_decisions_stageKind_publishedAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "stage_decisions_stageKind_publishedAt_idx" ON public.stage_decisions USING btree ("stageKind", "publishedAt");


--
-- Name: stages_seasonId_kind_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "stages_seasonId_kind_key" ON public.stages USING btree ("seasonId", kind);


--
-- Name: stages_seasonId_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "stages_seasonId_order_idx" ON public.stages USING btree ("seasonId", "order");


--
-- Name: submissions_applicationId_stageKind_replacedAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "submissions_applicationId_stageKind_replacedAt_idx" ON public.submissions USING btree ("applicationId", "stageKind", "replacedAt");


--
-- Name: telegram_link_codes_code_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX telegram_link_codes_code_key ON public.telegram_link_codes USING btree (code);


--
-- Name: telegram_link_codes_expiresAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "telegram_link_codes_expiresAt_idx" ON public.telegram_link_codes USING btree ("expiresAt");


--
-- Name: telegram_login_codes_code_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX telegram_login_codes_code_key ON public.telegram_login_codes USING btree (code);


--
-- Name: telegram_login_codes_expiresAt_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "telegram_login_codes_expiresAt_idx" ON public.telegram_login_codes USING btree ("expiresAt");


--
-- Name: uploads_storageKey_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "uploads_storageKey_key" ON public.uploads USING btree ("storageKey");


--
-- Name: uploads_userId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "uploads_userId_idx" ON public.uploads USING btree ("userId");


--
-- Name: user_roles_roleId_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "user_roles_roleId_idx" ON public.user_roles USING btree ("roleId");


--
-- Name: user_roles_userId_roleId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "user_roles_userId_roleId_key" ON public.user_roles USING btree ("userId", "roleId");


--
-- Name: users_email_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX users_email_key ON public.users USING btree (email);


--
-- Name: users_login_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX users_login_key ON public.users USING btree (login);


--
-- Name: users_nicknameNorm_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "users_nicknameNorm_key" ON public.users USING btree ("nicknameNorm");


--
-- Name: users_seq_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX users_seq_key ON public.users USING btree (seq);


--
-- Name: users_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX users_status_idx ON public.users USING btree (status);


--
-- Name: users_telegramId_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "users_telegramId_key" ON public.users USING btree ("telegramId");


--
-- Name: answers answers_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.answers
    ADD CONSTRAINT "answers_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: answers answers_questionId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.answers
    ADD CONSTRAINT "answers_questionId_fkey" FOREIGN KEY ("questionId") REFERENCES public.form_questions(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: applications applications_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT "applications_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: applications applications_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.applications
    ADD CONSTRAINT "applications_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_experts assessment_experts_groupId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_experts
    ADD CONSTRAINT "assessment_experts_groupId_fkey" FOREIGN KEY ("groupId") REFERENCES public.assessment_groups(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_experts assessment_experts_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_experts
    ADD CONSTRAINT "assessment_experts_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_group_notes assessment_group_notes_authorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_group_notes
    ADD CONSTRAINT "assessment_group_notes_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_group_notes assessment_group_notes_groupId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_group_notes
    ADD CONSTRAINT "assessment_group_notes_groupId_fkey" FOREIGN KEY ("groupId") REFERENCES public.assessment_groups(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_groups assessment_groups_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_groups
    ADD CONSTRAINT "assessment_groups_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_groups assessment_groups_sessionId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_groups
    ADD CONSTRAINT "assessment_groups_sessionId_fkey" FOREIGN KEY ("sessionId") REFERENCES public.assessment_sessions(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_invites assessment_invites_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_invites
    ADD CONSTRAINT "assessment_invites_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_invites assessment_invites_sessionId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_invites
    ADD CONSTRAINT "assessment_invites_sessionId_fkey" FOREIGN KEY ("sessionId") REFERENCES public.assessment_sessions(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_members assessment_members_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_members
    ADD CONSTRAINT "assessment_members_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_members assessment_members_groupId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_members
    ADD CONSTRAINT "assessment_members_groupId_fkey" FOREIGN KEY ("groupId") REFERENCES public.assessment_groups(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_sessions assessment_sessions_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_sessions
    ADD CONSTRAINT "assessment_sessions_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_task_notes assessment_task_notes_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_task_notes
    ADD CONSTRAINT "assessment_task_notes_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_task_notes assessment_task_notes_authorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_task_notes
    ADD CONSTRAINT "assessment_task_notes_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_task_notes assessment_task_notes_taskId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_task_notes
    ADD CONSTRAINT "assessment_task_notes_taskId_fkey" FOREIGN KEY ("taskId") REFERENCES public.assessment_tasks(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assessment_tasks assessment_tasks_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assessment_tasks
    ADD CONSTRAINT "assessment_tasks_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: audit_logs audit_logs_actorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT "audit_logs_actorId_fkey" FOREIGN KEY ("actorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: criteria criteria_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.criteria
    ADD CONSTRAINT "criteria_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: daily_solutions daily_solutions_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.daily_solutions
    ADD CONSTRAINT "daily_solutions_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: final_decision_comments final_decision_comments_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.final_decision_comments
    ADD CONSTRAINT "final_decision_comments_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: final_decision_comments final_decision_comments_authorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.final_decision_comments
    ADD CONSTRAINT "final_decision_comments_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: form_questions form_questions_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.form_questions
    ADD CONSTRAINT "form_questions_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: form_sections form_sections_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.form_sections
    ADD CONSTRAINT "form_sections_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: game_results game_results_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.game_results
    ADD CONSTRAINT "game_results_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_bookings interview_bookings_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_bookings
    ADD CONSTRAINT "interview_bookings_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_bookings interview_bookings_slotId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_bookings
    ADD CONSTRAINT "interview_bookings_slotId_fkey" FOREIGN KEY ("slotId") REFERENCES public.interview_slots(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_notes interview_notes_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_notes
    ADD CONSTRAINT "interview_notes_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_notes interview_notes_authorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_notes
    ADD CONSTRAINT "interview_notes_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_notes interview_notes_questionId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_notes
    ADD CONSTRAINT "interview_notes_questionId_fkey" FOREIGN KEY ("questionId") REFERENCES public.interview_questions(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_questions interview_questions_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_questions
    ADD CONSTRAINT "interview_questions_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: interview_slots interview_slots_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interview_slots
    ADD CONSTRAINT "interview_slots_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: markers markers_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.markers
    ADD CONSTRAINT "markers_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: message_threads message_threads_candidateId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message_threads
    ADD CONSTRAINT "message_threads_candidateId_fkey" FOREIGN KEY ("candidateId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: message_threads message_threads_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message_threads
    ADD CONSTRAINT "message_threads_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: messages messages_authorId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT "messages_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: messages messages_threadId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT "messages_threadId_fkey" FOREIGN KEY ("threadId") REFERENCES public.message_threads(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: notification_deliveries notification_deliveries_notificationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_deliveries
    ADD CONSTRAINT "notification_deliveries_notificationId_fkey" FOREIGN KEY ("notificationId") REFERENCES public.notifications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: notification_deliveries notification_deliveries_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_deliveries
    ADD CONSTRAINT "notification_deliveries_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: notification_preferences notification_preferences_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_preferences
    ADD CONSTRAINT "notification_preferences_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: notifications notifications_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT "notifications_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: participation participation_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.participation
    ADD CONSTRAINT "participation_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: push_subscriptions push_subscriptions_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.push_subscriptions
    ADD CONSTRAINT "push_subscriptions_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: quiz_attempts quiz_attempts_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quiz_attempts
    ADD CONSTRAINT "quiz_attempts_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: quiz_attempts quiz_attempts_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quiz_attempts
    ADD CONSTRAINT "quiz_attempts_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: quiz_questions quiz_questions_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quiz_questions
    ADD CONSTRAINT "quiz_questions_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: review_markers review_markers_markerId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_markers
    ADD CONSTRAINT "review_markers_markerId_fkey" FOREIGN KEY ("markerId") REFERENCES public.markers(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: review_markers review_markers_reviewId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_markers
    ADD CONSTRAINT "review_markers_reviewId_fkey" FOREIGN KEY ("reviewId") REFERENCES public.reviews(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: review_scores review_scores_criterionId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_scores
    ADD CONSTRAINT "review_scores_criterionId_fkey" FOREIGN KEY ("criterionId") REFERENCES public.criteria(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: review_scores review_scores_reviewId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_scores
    ADD CONSTRAINT "review_scores_reviewId_fkey" FOREIGN KEY ("reviewId") REFERENCES public.reviews(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: reviews reviews_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reviews
    ADD CONSTRAINT "reviews_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: reviews reviews_reviewerId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reviews
    ADD CONSTRAINT "reviews_reviewerId_fkey" FOREIGN KEY ("reviewerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: sessions sessions_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT "sessions_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: site_contents site_contents_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_contents
    ADD CONSTRAINT "site_contents_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: site_images site_images_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_images
    ADD CONSTRAINT "site_images_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: slot_interviewers slot_interviewers_slotId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slot_interviewers
    ADD CONSTRAINT "slot_interviewers_slotId_fkey" FOREIGN KEY ("slotId") REFERENCES public.interview_slots(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: slot_interviewers slot_interviewers_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slot_interviewers
    ADD CONSTRAINT "slot_interviewers_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: staff_invites staff_invites_createdById_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.staff_invites
    ADD CONSTRAINT "staff_invites_createdById_fkey" FOREIGN KEY ("createdById") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: staff_invites staff_invites_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.staff_invites
    ADD CONSTRAINT "staff_invites_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: stage_decisions stage_decisions_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stage_decisions
    ADD CONSTRAINT "stage_decisions_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: stage_decisions stage_decisions_decidedById_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stage_decisions
    ADD CONSTRAINT "stage_decisions_decidedById_fkey" FOREIGN KEY ("decidedById") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: stages stages_seasonId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.stages
    ADD CONSTRAINT "stages_seasonId_fkey" FOREIGN KEY ("seasonId") REFERENCES public.seasons(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: submissions submissions_applicationId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.submissions
    ADD CONSTRAINT "submissions_applicationId_fkey" FOREIGN KEY ("applicationId") REFERENCES public.applications(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: submissions submissions_uploadId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.submissions
    ADD CONSTRAINT "submissions_uploadId_fkey" FOREIGN KEY ("uploadId") REFERENCES public.uploads(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: telegram_link_codes telegram_link_codes_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.telegram_link_codes
    ADD CONSTRAINT "telegram_link_codes_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: uploads uploads_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploads
    ADD CONSTRAINT "uploads_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: user_roles user_roles_roleId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_roles
    ADD CONSTRAINT "user_roles_roleId_fkey" FOREIGN KEY ("roleId") REFERENCES public.roles(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: user_roles user_roles_userId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_roles
    ADD CONSTRAINT "user_roles_userId_fkey" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--
