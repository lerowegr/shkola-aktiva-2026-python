from typing import Optional
import datetime
import enum

from sqlalchemy import Boolean, Column, Enum, ForeignKeyConstraint, Index, Integer, LargeBinary, PrimaryKeyConstraint, String, Table, Text, text as sa_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Applicationstatus(str, enum.Enum):
    DRAFT = 'DRAFT'
    SUBMITTED = 'SUBMITTED'


class Assessmentanswer(str, enum.Enum):
    GOING = 'GOING'
    RESERVE = 'RESERVE'
    CANT = 'CANT'


class Decisionoutcome(str, enum.Enum):
    PASSED = 'PASSED'
    REJECTED = 'REJECTED'
    RESERVE = 'RESERVE'


class Deliverystatus(str, enum.Enum):
    PENDING = 'PENDING'
    SENT = 'SENT'
    FAILED = 'FAILED'
    SKIPPED = 'SKIPPED'


class Gamekind(str, enum.Enum):
    MEMORY = 'MEMORY'
    SLIDE = 'SLIDE'
    CATCH = 'CATCH'
    TETRIS = 'TETRIS'
    PIXEL = 'PIXEL'
    SNAKE = 'SNAKE'
    QUIZ = 'QUIZ'
    MERGE = 'MERGE'


class Messageauthor(str, enum.Enum):
    CANDIDATE = 'CANDIDATE'
    STAFF = 'STAFF'
    BOT = 'BOT'


class Messagevia(str, enum.Enum):
    SITE = 'SITE'
    TELEGRAM = 'TELEGRAM'


class Notificationcategory(str, enum.Enum):
    SELECTION = 'SELECTION'
    MESSAGES = 'MESSAGES'
    REVIEW = 'REVIEW'
    SYSTEM = 'SYSTEM'


class Notificationchannel(str, enum.Enum):
    INAPP = 'INAPP'
    TELEGRAM = 'TELEGRAM'
    PUSH = 'PUSH'


class Questionformat(str, enum.Enum):
    DIGITS = 'DIGITS'
    GROUP = 'GROUP'
    PHONE = 'PHONE'
    VK = 'VK'
    TELEGRAM = 'TELEGRAM'


class Questiontype(str, enum.Enum):
    SHORT_TEXT = 'SHORT_TEXT'
    LONG_TEXT = 'LONG_TEXT'
    SINGLE_CHOICE = 'SINGLE_CHOICE'
    MULTI_CHOICE = 'MULTI_CHOICE'
    URL = 'URL'


class Stagekind(str, enum.Enum):
    APPLICATION = 'APPLICATION'
    HOMEWORK = 'HOMEWORK'
    ASSESSMENT = 'ASSESSMENT'
    INTERVIEW = 'INTERVIEW'
    RESULTS = 'RESULTS'


class Stagemode(str, enum.Enum):
    AUTO = 'AUTO'
    OPEN = 'OPEN'
    CLOSED = 'CLOSED'


class Userstatus(str, enum.Enum):
    ACTIVE = 'ACTIVE'
    BLOCKED = 'BLOCKED'


class EmailLoginCodes(Base):
    __tablename__ = 'email_login_codes'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='email_login_codes_pkey'),
        Index('email_login_codes_email_createdAt_idx', 'email', 'createdAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    codeHash: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('0'))
    expiresAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    consumedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))


class LoginAttempts(Base):
    __tablename__ = 'login_attempts'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='login_attempts_pkey'),
        Index('login_attempts_email_createdAt_idx', 'email', 'createdAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    ip: Mapped[Optional[str]] = mapped_column(Text)


class Roles(Base):
    __tablename__ = 'roles'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='roles_pkey'),
        Index('roles_name_key', 'name', unique=True),
        Index('roles_slug_key', 'slug', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    isSystem: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('0'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    color: Mapped[Optional[str]] = mapped_column(Text)
    permissions: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text()))

    user_roles: Mapped[list['UserRoles']] = relationship('UserRoles', back_populates='roles')


class Seasons(Base):
    __tablename__ = 'seasons'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='seasons_pkey'),
        Index('seasons_slug_key', 'slug', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    isCurrent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)

    applications: Mapped[list['Applications']] = relationship('Applications', back_populates='seasons')
    assessment_sessions: Mapped[list['AssessmentSessions']] = relationship('AssessmentSessions', back_populates='seasons')
    assessment_tasks: Mapped[list['AssessmentTasks']] = relationship('AssessmentTasks', back_populates='seasons')
    criteria: Mapped[list['Criteria']] = relationship('Criteria', back_populates='seasons')
    form_questions: Mapped[list['FormQuestions']] = relationship('FormQuestions', back_populates='seasons')
    form_sections: Mapped[list['FormSections']] = relationship('FormSections', back_populates='seasons')
    interview_questions: Mapped[list['InterviewQuestions']] = relationship('InterviewQuestions', back_populates='seasons')
    interview_slots: Mapped[list['InterviewSlots']] = relationship('InterviewSlots', back_populates='seasons')
    markers: Mapped[list['Markers']] = relationship('Markers', back_populates='seasons')
    message_threads: Mapped[list['MessageThreads']] = relationship('MessageThreads', back_populates='seasons')
    quiz_attempts: Mapped[list['QuizAttempts']] = relationship('QuizAttempts', back_populates='seasons')
    quiz_questions: Mapped[list['QuizQuestions']] = relationship('QuizQuestions', back_populates='seasons')
    site_contents: Mapped[list['SiteContents']] = relationship('SiteContents', back_populates='seasons')
    site_images: Mapped[list['SiteImages']] = relationship('SiteImages', back_populates='seasons')
    stages: Mapped[list['Stages']] = relationship('Stages', back_populates='seasons')
    assessment_groups: Mapped[list['AssessmentGroups']] = relationship('AssessmentGroups', back_populates='seasons')


class Settings(Base):
    __tablename__ = 'settings'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='settings_pkey'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, server_default=sa_text("'default'::text"))
    data: Mapped[object] = mapped_column(JSONB, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)


class TelegramLoginCodes(Base):
    __tablename__ = 'telegram_login_codes'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='telegram_login_codes_pkey'),
        Index('telegram_login_codes_code_key', 'code', unique=True),
        Index('telegram_login_codes_expiresAt_idx', 'expiresAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    expiresAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    telegramId: Mapped[Optional[str]] = mapped_column(Text)
    userId: Mapped[Optional[str]] = mapped_column(Text)
    consumedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))


class Users(Base):
    __tablename__ = 'users'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='users_pkey'),
        Index('users_email_key', 'email', unique=True),
        Index('users_login_key', 'login', unique=True),
        Index('users_nicknameNorm_key', 'nicknameNorm', unique=True),
        Index('users_seq_key', 'seq', unique=True),
        Index('users_status_idx', 'status'),
        Index('users_telegramId_key', 'telegramId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[Userstatus] = mapped_column(Enum(Userstatus, values_callable=lambda cls: [member.value for member in cls], name='UserStatus'), nullable=False, server_default=sa_text('\'ACTIVE\'::"UserStatus"'))
    isOwner: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("nextval('users_seq_seq'::regclass)"))
    mustChangePassword: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    email: Mapped[Optional[str]] = mapped_column(Text)
    emailVerifiedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    telegramId: Mapped[Optional[str]] = mapped_column(Text)
    telegramUsername: Mapped[Optional[str]] = mapped_column(Text)
    firstName: Mapped[Optional[str]] = mapped_column(Text)
    lastName: Mapped[Optional[str]] = mapped_column(Text)
    passwordHash: Mapped[Optional[str]] = mapped_column(Text)
    passwordSetAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    nickname: Mapped[Optional[str]] = mapped_column(Text)
    nicknameNorm: Mapped[Optional[str]] = mapped_column(Text)
    nicknameChangedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    avatarKey: Mapped[Optional[str]] = mapped_column(Text)
    onboardedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    course: Mapped[Optional[str]] = mapped_column(Text)
    faculty: Mapped[Optional[str]] = mapped_column(Text)
    middleName: Mapped[Optional[str]] = mapped_column(Text)
    phone: Mapped[Optional[str]] = mapped_column(Text)
    studentId: Mapped[Optional[str]] = mapped_column(Text)
    login: Mapped[Optional[str]] = mapped_column(Text)
    tempPasswordHash: Mapped[Optional[str]] = mapped_column(Text)
    tempPasswordExpiresAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    applications: Mapped[list['Applications']] = relationship('Applications', back_populates='users')
    audit_logs: Mapped[list['AuditLogs']] = relationship('AuditLogs', back_populates='users')
    daily_solutions: Mapped[list['DailySolutions']] = relationship('DailySolutions', back_populates='users')
    game_results: Mapped[list['GameResults']] = relationship('GameResults', back_populates='users')
    message_threads: Mapped[list['MessageThreads']] = relationship('MessageThreads', back_populates='users')
    notification_preferences: Mapped[list['NotificationPreferences']] = relationship('NotificationPreferences', back_populates='users')
    notifications: Mapped[list['Notifications']] = relationship('Notifications', back_populates='users')
    push_subscriptions: Mapped[list['PushSubscriptions']] = relationship('PushSubscriptions', back_populates='users')
    quiz_attempts: Mapped[list['QuizAttempts']] = relationship('QuizAttempts', back_populates='users')
    sessions: Mapped[list['Sessions']] = relationship('Sessions', back_populates='users')
    staff_invites_createdById: Mapped[list['StaffInvites']] = relationship('StaffInvites', foreign_keys='[StaffInvites.createdById]', back_populates='users')
    staff_invites_userId: Mapped[list['StaffInvites']] = relationship('StaffInvites', foreign_keys='[StaffInvites.userId]', back_populates='users_')
    telegram_link_codes: Mapped[list['TelegramLinkCodes']] = relationship('TelegramLinkCodes', back_populates='users')
    uploads: Mapped[list['Uploads']] = relationship('Uploads', back_populates='users')
    user_roles: Mapped[list['UserRoles']] = relationship('UserRoles', back_populates='users')
    assessment_groups: Mapped[list['AssessmentGroups']] = relationship('AssessmentGroups', secondary='assessment_experts', back_populates='users')
    assessment_task_notes: Mapped[list['AssessmentTaskNotes']] = relationship('AssessmentTaskNotes', back_populates='users')
    final_decision_comments: Mapped[list['FinalDecisionComments']] = relationship('FinalDecisionComments', back_populates='users')
    interview_notes: Mapped[list['InterviewNotes']] = relationship('InterviewNotes', back_populates='users')
    messages: Mapped[list['Messages']] = relationship('Messages', back_populates='users')
    notification_deliveries: Mapped[list['NotificationDeliveries']] = relationship('NotificationDeliveries', back_populates='users')
    reviews: Mapped[list['Reviews']] = relationship('Reviews', back_populates='users')
    slot_interviewers: Mapped[list['SlotInterviewers']] = relationship('SlotInterviewers', back_populates='users')
    stage_decisions: Mapped[list['StageDecisions']] = relationship('StageDecisions', back_populates='users')
    assessment_group_notes: Mapped[list['AssessmentGroupNotes']] = relationship('AssessmentGroupNotes', back_populates='users')


class Applications(Base):
    __tablename__ = 'applications'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='applications_seasonId_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='applications_userId_fkey'),
        PrimaryKeyConstraint('id', name='applications_pkey'),
        Index('applications_seasonId_status_idx', 'seasonId', 'status'),
        Index('applications_seasonId_userId_key', 'seasonId', 'userId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[Applicationstatus] = mapped_column(Enum(Applicationstatus, values_callable=lambda cls: [member.value for member in cls], name='ApplicationStatus'), nullable=False, server_default=sa_text('\'DRAFT\'::"ApplicationStatus"'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    interviewReschedulesUsed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('0'))
    lastName: Mapped[Optional[str]] = mapped_column(Text)
    firstName: Mapped[Optional[str]] = mapped_column(Text)
    middleName: Mapped[Optional[str]] = mapped_column(Text)
    studentId: Mapped[Optional[str]] = mapped_column(Text)
    submittedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='applications')
    users: Mapped['Users'] = relationship('Users', back_populates='applications')
    answers: Mapped[list['Answers']] = relationship('Answers', back_populates='applications')
    assessment_invites: Mapped[list['AssessmentInvites']] = relationship('AssessmentInvites', back_populates='applications')
    assessment_task_notes: Mapped[list['AssessmentTaskNotes']] = relationship('AssessmentTaskNotes', back_populates='applications')
    final_decision_comments: Mapped[list['FinalDecisionComments']] = relationship('FinalDecisionComments', back_populates='applications')
    interview_bookings: Mapped[list['InterviewBookings']] = relationship('InterviewBookings', back_populates='applications')
    interview_notes: Mapped[list['InterviewNotes']] = relationship('InterviewNotes', back_populates='applications')
    reviews: Mapped[list['Reviews']] = relationship('Reviews', back_populates='applications')
    stage_decisions: Mapped[list['StageDecisions']] = relationship('StageDecisions', back_populates='applications')
    submissions: Mapped[list['Submissions']] = relationship('Submissions', back_populates='applications')
    assessment_members: Mapped[list['AssessmentMembers']] = relationship('AssessmentMembers', back_populates='applications')


class AssessmentSessions(Base):
    __tablename__ = 'assessment_sessions'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_sessions_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_sessions_pkey'),
        Index('assessment_sessions_seasonId_startsAt_idx', 'seasonId', 'startsAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    startsAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    reserve: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('50'))
    building: Mapped[Optional[str]] = mapped_column(Text)
    room: Mapped[Optional[str]] = mapped_column(Text)
    note: Mapped[Optional[str]] = mapped_column(Text)
    faculties: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text()), server_default=sa_text('ARRAY[]::text[]'))
    invited: Mapped[Optional[object]] = mapped_column(JSONB)
    invitedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='assessment_sessions')
    assessment_groups: Mapped[list['AssessmentGroups']] = relationship('AssessmentGroups', back_populates='assessment_sessions')
    assessment_invites: Mapped[list['AssessmentInvites']] = relationship('AssessmentInvites', back_populates='assessment_sessions')


class AssessmentTasks(Base):
    __tablename__ = 'assessment_tasks'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_tasks_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_tasks_pkey'),
        Index('assessment_tasks_seasonId_order_idx', 'seasonId', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('true'))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='assessment_tasks')
    assessment_task_notes: Mapped[list['AssessmentTaskNotes']] = relationship('AssessmentTaskNotes', back_populates='assessment_tasks')


class AuditLogs(Base):
    __tablename__ = 'audit_logs'
    __table_args__ = (
        ForeignKeyConstraint(['actorId'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='audit_logs_actorId_fkey'),
        PrimaryKeyConstraint('id', name='audit_logs_pkey'),
        Index('audit_logs_action_createdAt_idx', 'action', 'createdAt'),
        Index('audit_logs_actorId_createdAt_idx', 'actorId', 'createdAt'),
        Index('audit_logs_entityType_entityId_idx', 'entityType', 'entityId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    actorId: Mapped[Optional[str]] = mapped_column(Text)
    entityType: Mapped[Optional[str]] = mapped_column(Text)
    entityId: Mapped[Optional[str]] = mapped_column(Text)
    meta: Mapped[Optional[object]] = mapped_column(JSONB)
    ip: Mapped[Optional[str]] = mapped_column(Text)
    userAgent: Mapped[Optional[str]] = mapped_column(Text)

    users: Mapped[Optional['Users']] = relationship('Users', back_populates='audit_logs')


class Criteria(Base):
    __tablename__ = 'criteria'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='criteria_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='criteria_pkey'),
        Index('criteria_seasonId_stageKind_order_idx', 'seasonId', 'stageKind', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    maxScore: Mapped[int] = mapped_column(Integer, nullable=False)
    levels: Mapped[object] = mapped_column(JSONB, nullable=False)
    badge: Mapped[Optional[str]] = mapped_column(Text)
    description: Mapped[Optional[str]] = mapped_column(Text)
    indicators: Mapped[Optional[str]] = mapped_column(Text)
    examples: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='criteria')
    review_scores: Mapped[list['ReviewScores']] = relationship('ReviewScores', back_populates='criteria')


class DailySolutions(Base):
    __tablename__ = 'daily_solutions'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='daily_solutions_userId_fkey'),
        PrimaryKeyConstraint('id', name='daily_solutions_pkey'),
        Index('daily_solutions_date_idx', 'date'),
        Index('daily_solutions_userId_date_key', 'userId', 'date', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    date: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    timeMs: Mapped[int] = mapped_column(Integer, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))

    users: Mapped['Users'] = relationship('Users', back_populates='daily_solutions')


class FormQuestions(Base):
    __tablename__ = 'form_questions'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='form_questions_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='form_questions_pkey'),
        Index('form_questions_seasonId_stageKind_order_idx', 'seasonId', 'stageKind', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    section: Mapped[str] = mapped_column(Text, nullable=False)
    type: Mapped[Questiontype] = mapped_column(Enum(Questiontype, values_callable=lambda cls: [member.value for member in cls], name='QuestionType'), nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('true'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    help: Mapped[Optional[str]] = mapped_column(Text)
    options: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text()))
    maxLength: Mapped[Optional[int]] = mapped_column(Integer)
    format: Mapped[Optional[Questionformat]] = mapped_column(Enum(Questionformat, values_callable=lambda cls: [member.value for member in cls], name='QuestionFormat'))
    minLength: Mapped[Optional[int]] = mapped_column(Integer)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='form_questions')
    answers: Mapped[list['Answers']] = relationship('Answers', back_populates='form_questions')


class FormSections(Base):
    __tablename__ = 'form_sections'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='form_sections_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='form_sections_pkey'),
        Index('form_sections_seasonId_stageKind_order_idx', 'seasonId', 'stageKind', 'order'),
        Index('form_sections_seasonId_stageKind_title_key', 'seasonId', 'stageKind', 'title', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    homework: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    description: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='form_sections')


class GameResults(Base):
    __tablename__ = 'game_results'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='game_results_userId_fkey'),
        PrimaryKeyConstraint('id', name='game_results_pkey'),
        Index('game_results_game_userId_idx', 'game', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    game: Mapped[Gamekind] = mapped_column(Enum(Gamekind, values_callable=lambda cls: [member.value for member in cls], name='GameKind'), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    durationMs: Mapped[int] = mapped_column(Integer, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    moves: Mapped[Optional[int]] = mapped_column(Integer)

    users: Mapped['Users'] = relationship('Users', back_populates='game_results')


class InterviewQuestions(Base):
    __tablename__ = 'interview_questions'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_questions_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='interview_questions_pkey'),
        Index('interview_questions_seasonId_order_idx', 'seasonId', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    block: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column('text', Text, nullable=False)
    intro: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='interview_questions')
    interview_notes: Mapped[list['InterviewNotes']] = relationship('InterviewNotes', back_populates='interview_questions')


class InterviewSlots(Base):
    __tablename__ = 'interview_slots'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_slots_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='interview_slots_pkey'),
        Index('interview_slots_seasonId_startsAt_idx', 'seasonId', 'startsAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    startsAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    endsAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    location: Mapped[str] = mapped_column(Text, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('1'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    createdById: Mapped[Optional[str]] = mapped_column(Text)
    room: Mapped[Optional[str]] = mapped_column(Text)
    archivedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='interview_slots')
    interview_bookings: Mapped[list['InterviewBookings']] = relationship('InterviewBookings', back_populates='interview_slots')
    slot_interviewers: Mapped[list['SlotInterviewers']] = relationship('SlotInterviewers', back_populates='interview_slots')


class Markers(Base):
    __tablename__ = 'markers'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='markers_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='markers_pkey'),
        Index('markers_seasonId_stageKind_order_idx', 'seasonId', 'stageKind', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    example: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='markers')
    review_markers: Mapped[list['ReviewMarkers']] = relationship('ReviewMarkers', back_populates='markers')


class MessageThreads(Base):
    __tablename__ = 'message_threads'
    __table_args__ = (
        ForeignKeyConstraint(['candidateId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='message_threads_candidateId_fkey'),
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='message_threads_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='message_threads_pkey'),
        Index('message_threads_seasonId_candidateId_key', 'seasonId', 'candidateId', unique=True),
        Index('message_threads_seasonId_lastMessageAt_idx', 'seasonId', 'lastMessageAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    candidateId: Mapped[str] = mapped_column(Text, nullable=False)
    lastMessageAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    staffReadAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    candidateReadAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    users: Mapped['Users'] = relationship('Users', back_populates='message_threads')
    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='message_threads')
    messages: Mapped[list['Messages']] = relationship('Messages', back_populates='message_threads')


class NotificationPreferences(Base):
    __tablename__ = 'notification_preferences'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='notification_preferences_userId_fkey'),
        PrimaryKeyConstraint('id', name='notification_preferences_pkey'),
        Index('notification_preferences_userId_channel_category_key', 'userId', 'channel', 'category', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[Notificationchannel] = mapped_column(Enum(Notificationchannel, values_callable=lambda cls: [member.value for member in cls], name='NotificationChannel'), nullable=False)
    category: Mapped[Notificationcategory] = mapped_column(Enum(Notificationcategory, values_callable=lambda cls: [member.value for member in cls], name='NotificationCategory'), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('true'))

    users: Mapped['Users'] = relationship('Users', back_populates='notification_preferences')


class Notifications(Base):
    __tablename__ = 'notifications'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='notifications_userId_fkey'),
        PrimaryKeyConstraint('id', name='notifications_pkey'),
        Index('notifications_userId_key_key', 'userId', 'key', unique=True),
        Index('notifications_userId_readAt_createdAt_idx', 'userId', 'readAt', 'createdAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Notificationcategory] = mapped_column(Enum(Notificationcategory, values_callable=lambda cls: [member.value for member in cls], name='NotificationCategory'), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    arrivalOptions: Mapped[list[str]] = mapped_column(ARRAY(Text()), nullable=False, server_default=sa_text('ARRAY[]::text[]'))
    body: Mapped[Optional[str]] = mapped_column(Text)
    url: Mapped[Optional[str]] = mapped_column(Text)
    key: Mapped[Optional[str]] = mapped_column(Text)
    readAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    arrivalAnswer: Mapped[Optional[bool]] = mapped_column(Boolean)
    arrivalChoice: Mapped[Optional[int]] = mapped_column(Integer)

    users: Mapped['Users'] = relationship('Users', back_populates='notifications')
    notification_deliveries: Mapped[list['NotificationDeliveries']] = relationship('NotificationDeliveries', back_populates='notifications')


class PushSubscriptions(Base):
    __tablename__ = 'push_subscriptions'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='push_subscriptions_userId_fkey'),
        PrimaryKeyConstraint('id', name='push_subscriptions_pkey'),
        Index('push_subscriptions_endpoint_key', 'endpoint', unique=True),
        Index('push_subscriptions_userId_idx', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    userAgent: Mapped[Optional[str]] = mapped_column(Text)

    users: Mapped['Users'] = relationship('Users', back_populates='push_subscriptions')


class QuizAttempts(Base):
    __tablename__ = 'quiz_attempts'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='quiz_attempts_seasonId_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='quiz_attempts_userId_fkey'),
        PrimaryKeyConstraint('id', name='quiz_attempts_pkey'),
        Index('quiz_attempts_seasonId_telegramId_key', 'seasonId', 'telegramId', unique=True),
        Index('quiz_attempts_seasonId_userId_key', 'seasonId', 'userId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    durationMs: Mapped[int] = mapped_column(Integer, nullable=False)
    answers: Mapped[object] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=sa_text("'SITE'::text"))
    completedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    userId: Mapped[Optional[str]] = mapped_column(Text)
    telegramId: Mapped[Optional[str]] = mapped_column(Text)
    profile: Mapped[Optional[object]] = mapped_column(JSONB)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='quiz_attempts')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='quiz_attempts')


class QuizQuestions(Base):
    __tablename__ = 'quiz_questions'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='quiz_questions_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='quiz_questions_pkey'),
        Index('quiz_questions_seasonId_order_idx', 'seasonId', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column('text', Text, nullable=False)
    correct: Mapped[int] = mapped_column(Integer, nullable=False)
    isActive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('true'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    options: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text()))

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='quiz_questions')


class Sessions(Base):
    __tablename__ = 'sessions'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='sessions_userId_fkey'),
        PrimaryKeyConstraint('id', name='sessions_pkey'),
        Index('sessions_sessionToken_key', 'sessionToken', unique=True),
        Index('sessions_userId_idx', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    sessionToken: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    expires: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))

    users: Mapped['Users'] = relationship('Users', back_populates='sessions')


class SiteContents(Base):
    __tablename__ = 'site_contents'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='site_contents_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='site_contents_pkey'),
        Index('site_contents_seasonId_key', 'seasonId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[object] = mapped_column(JSONB, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    updatedById: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='site_contents')


class SiteImages(Base):
    __tablename__ = 'site_images'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='site_images_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='site_images_pkey'),
        Index('site_images_seasonId_idx', 'seasonId'),
        Index('site_images_storageKey_key', 'storageKey', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    storageKey: Mapped[str] = mapped_column(Text, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    createdById: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='site_images')


class StaffInvites(Base):
    __tablename__ = 'staff_invites'
    __table_args__ = (
        ForeignKeyConstraint(['createdById'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='staff_invites_createdById_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='staff_invites_userId_fkey'),
        PrimaryKeyConstraint('id', name='staff_invites_pkey'),
        Index('staff_invites_tokenHash_key', 'tokenHash', unique=True),
        Index('staff_invites_userId_idx', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    tokenHash: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    expiresAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    createdById: Mapped[Optional[str]] = mapped_column(Text)
    usedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    users: Mapped[Optional['Users']] = relationship('Users', foreign_keys=[createdById], back_populates='staff_invites_createdById')
    users_: Mapped['Users'] = relationship('Users', foreign_keys=[userId], back_populates='staff_invites_userId')


class Stages(Base):
    __tablename__ = 'stages'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='stages_seasonId_fkey'),
        PrimaryKeyConstraint('id', name='stages_pkey'),
        Index('stages_seasonId_kind_key', 'seasonId', 'kind', unique=True),
        Index('stages_seasonId_order_idx', 'seasonId', 'order'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    order: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[Stagemode] = mapped_column(Enum(Stagemode, values_callable=lambda cls: [member.value for member in cls], name='StageMode'), nullable=False, server_default=sa_text('\'AUTO\'::"StageMode"'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    opensAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    closesAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    description: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='stages')


class TelegramLinkCodes(Base):
    __tablename__ = 'telegram_link_codes'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='telegram_link_codes_userId_fkey'),
        PrimaryKeyConstraint('id', name='telegram_link_codes_pkey'),
        Index('telegram_link_codes_code_key', 'code', unique=True),
        Index('telegram_link_codes_expiresAt_idx', 'expiresAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    expiresAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    consumedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    users: Mapped['Users'] = relationship('Users', back_populates='telegram_link_codes')


class Uploads(Base):
    __tablename__ = 'uploads'
    __table_args__ = (
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='uploads_userId_fkey'),
        PrimaryKeyConstraint('id', name='uploads_pkey'),
        Index('uploads_storageKey_key', 'storageKey', unique=True),
        Index('uploads_userId_idx', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str] = mapped_column(Text, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    storageKey: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))

    users: Mapped['Users'] = relationship('Users', back_populates='uploads')
    submissions: Mapped[list['Submissions']] = relationship('Submissions', back_populates='uploads')


class UserRoles(Base):
    __tablename__ = 'user_roles'
    __table_args__ = (
        ForeignKeyConstraint(['roleId'], ['roles.id'], ondelete='CASCADE', onupdate='CASCADE', name='user_roles_roleId_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='user_roles_userId_fkey'),
        PrimaryKeyConstraint('id', name='user_roles_pkey'),
        Index('user_roles_roleId_idx', 'roleId'),
        Index('user_roles_userId_roleId_key', 'userId', 'roleId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    roleId: Mapped[str] = mapped_column(Text, nullable=False)
    assignedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    assignedById: Mapped[Optional[str]] = mapped_column(Text)

    roles: Mapped['Roles'] = relationship('Roles', back_populates='user_roles')
    users: Mapped['Users'] = relationship('Users', back_populates='user_roles')


class Answers(Base):
    __tablename__ = 'answers'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='answers_applicationId_fkey'),
        ForeignKeyConstraint(['questionId'], ['form_questions.id'], ondelete='CASCADE', onupdate='CASCADE', name='answers_questionId_fkey'),
        PrimaryKeyConstraint('id', name='answers_pkey'),
        Index('answers_applicationId_questionId_key', 'applicationId', 'questionId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    questionId: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[object] = mapped_column(JSONB, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)

    applications: Mapped['Applications'] = relationship('Applications', back_populates='answers')
    form_questions: Mapped['FormQuestions'] = relationship('FormQuestions', back_populates='answers')


class AssessmentGroups(Base):
    __tablename__ = 'assessment_groups'
    __table_args__ = (
        ForeignKeyConstraint(['seasonId'], ['seasons.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_groups_seasonId_fkey'),
        ForeignKeyConstraint(['sessionId'], ['assessment_sessions.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_groups_sessionId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_groups_pkey'),
        Index('assessment_groups_seasonId_idx', 'seasonId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    seasonId: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    building: Mapped[Optional[str]] = mapped_column(Text)
    room: Mapped[Optional[str]] = mapped_column(Text)
    startsAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    note: Mapped[Optional[str]] = mapped_column(Text)
    notified: Mapped[Optional[object]] = mapped_column(JSONB)
    notifiedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    sessionId: Mapped[Optional[str]] = mapped_column(Text)
    faculty: Mapped[Optional[str]] = mapped_column(Text)

    seasons: Mapped['Seasons'] = relationship('Seasons', back_populates='assessment_groups')
    assessment_sessions: Mapped[Optional['AssessmentSessions']] = relationship('AssessmentSessions', back_populates='assessment_groups')
    users: Mapped[list['Users']] = relationship('Users', secondary='assessment_experts', back_populates='assessment_groups')
    assessment_group_notes: Mapped[list['AssessmentGroupNotes']] = relationship('AssessmentGroupNotes', back_populates='assessment_groups')
    assessment_members: Mapped[list['AssessmentMembers']] = relationship('AssessmentMembers', back_populates='assessment_groups')


class AssessmentInvites(Base):
    __tablename__ = 'assessment_invites'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_invites_applicationId_fkey'),
        ForeignKeyConstraint(['sessionId'], ['assessment_sessions.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_invites_sessionId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_invites_pkey'),
        Index('assessment_invites_applicationId_key', 'applicationId', unique=True),
        Index('assessment_invites_sessionId_idx', 'sessionId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    sessionId: Mapped[str] = mapped_column(Text, nullable=False)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    invitedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    attended: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    reserveQueued: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    reserveOffered: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text('false'))
    answer: Mapped[Optional[Assessmentanswer]] = mapped_column(Enum(Assessmentanswer, values_callable=lambda cls: [member.value for member in cls], name='AssessmentAnswer'))
    answeredAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    remindedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    invitedDay: Mapped[Optional[str]] = mapped_column(Text)
    invitedFaculty: Mapped[Optional[str]] = mapped_column(Text)

    applications: Mapped['Applications'] = relationship('Applications', back_populates='assessment_invites')
    assessment_sessions: Mapped['AssessmentSessions'] = relationship('AssessmentSessions', back_populates='assessment_invites')


class AssessmentTaskNotes(Base):
    __tablename__ = 'assessment_task_notes'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_task_notes_applicationId_fkey'),
        ForeignKeyConstraint(['authorId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_task_notes_authorId_fkey'),
        ForeignKeyConstraint(['taskId'], ['assessment_tasks.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_task_notes_taskId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_task_notes_pkey'),
        Index('assessment_task_notes_applicationId_idx', 'applicationId'),
        Index('assessment_task_notes_taskId_applicationId_authorId_key', 'taskId', 'applicationId', 'authorId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    taskId: Mapped[str] = mapped_column(Text, nullable=False)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    authorId: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column('text', Text, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)

    applications: Mapped['Applications'] = relationship('Applications', back_populates='assessment_task_notes')
    users: Mapped['Users'] = relationship('Users', back_populates='assessment_task_notes')
    assessment_tasks: Mapped['AssessmentTasks'] = relationship('AssessmentTasks', back_populates='assessment_task_notes')


class FinalDecisionComments(Base):
    __tablename__ = 'final_decision_comments'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='final_decision_comments_applicationId_fkey'),
        ForeignKeyConstraint(['authorId'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='final_decision_comments_authorId_fkey'),
        PrimaryKeyConstraint('id', name='final_decision_comments_pkey'),
        Index('final_decision_comments_applicationId_createdAt_idx', 'applicationId', 'createdAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(String(1200), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    authorId: Mapped[Optional[str]] = mapped_column(Text)

    applications: Mapped['Applications'] = relationship('Applications', back_populates='final_decision_comments')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='final_decision_comments')


class InterviewBookings(Base):
    __tablename__ = 'interview_bookings'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_bookings_applicationId_fkey'),
        ForeignKeyConstraint(['slotId'], ['interview_slots.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_bookings_slotId_fkey'),
        PrimaryKeyConstraint('id', name='interview_bookings_pkey'),
        Index('interview_bookings_applicationId_cancelledAt_idx', 'applicationId', 'cancelledAt'),
        Index('interview_bookings_slotId_cancelledAt_idx', 'slotId', 'cancelledAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    slotId: Mapped[str] = mapped_column(Text, nullable=False)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    cancelledAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    applications: Mapped['Applications'] = relationship('Applications', back_populates='interview_bookings')
    interview_slots: Mapped['InterviewSlots'] = relationship('InterviewSlots', back_populates='interview_bookings')


class InterviewNotes(Base):
    __tablename__ = 'interview_notes'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_notes_applicationId_fkey'),
        ForeignKeyConstraint(['authorId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_notes_authorId_fkey'),
        ForeignKeyConstraint(['questionId'], ['interview_questions.id'], ondelete='CASCADE', onupdate='CASCADE', name='interview_notes_questionId_fkey'),
        PrimaryKeyConstraint('id', name='interview_notes_pkey'),
        Index('interview_notes_applicationId_questionId_authorId_key', 'applicationId', 'questionId', 'authorId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    questionId: Mapped[str] = mapped_column(Text, nullable=False)
    authorId: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)

    applications: Mapped['Applications'] = relationship('Applications', back_populates='interview_notes')
    users: Mapped['Users'] = relationship('Users', back_populates='interview_notes')
    interview_questions: Mapped['InterviewQuestions'] = relationship('InterviewQuestions', back_populates='interview_notes')


class Messages(Base):
    __tablename__ = 'messages'
    __table_args__ = (
        ForeignKeyConstraint(['authorId'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='messages_authorId_fkey'),
        ForeignKeyConstraint(['threadId'], ['message_threads.id'], ondelete='CASCADE', onupdate='CASCADE', name='messages_threadId_fkey'),
        PrimaryKeyConstraint('id', name='messages_pkey'),
        Index('messages_threadId_createdAt_idx', 'threadId', 'createdAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    threadId: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[Messageauthor] = mapped_column(Enum(Messageauthor, values_callable=lambda cls: [member.value for member in cls], name='MessageAuthor'), nullable=False)
    text: Mapped[str] = mapped_column('text', Text, nullable=False)
    via: Mapped[Messagevia] = mapped_column(Enum(Messagevia, values_callable=lambda cls: [member.value for member in cls], name='MessageVia'), nullable=False, server_default=sa_text('\'SITE\'::"MessageVia"'))
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    authorId: Mapped[Optional[str]] = mapped_column(Text)

    users: Mapped[Optional['Users']] = relationship('Users', back_populates='messages')
    message_threads: Mapped['MessageThreads'] = relationship('MessageThreads', back_populates='messages')


class NotificationDeliveries(Base):
    __tablename__ = 'notification_deliveries'
    __table_args__ = (
        ForeignKeyConstraint(['notificationId'], ['notifications.id'], ondelete='CASCADE', onupdate='CASCADE', name='notification_deliveries_notificationId_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='notification_deliveries_userId_fkey'),
        PrimaryKeyConstraint('id', name='notification_deliveries_pkey'),
        Index('notification_deliveries_notificationId_channel_key', 'notificationId', 'channel', unique=True),
        Index('notification_deliveries_status_scheduledAt_idx', 'status', 'scheduledAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    notificationId: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[Notificationchannel] = mapped_column(Enum(Notificationchannel, values_callable=lambda cls: [member.value for member in cls], name='NotificationChannel'), nullable=False)
    status: Mapped[Deliverystatus] = mapped_column(Enum(Deliverystatus, values_callable=lambda cls: [member.value for member in cls], name='DeliveryStatus'), nullable=False, server_default=sa_text('\'PENDING\'::"DeliveryStatus"'))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text('0'))
    scheduledAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    createdAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    sentAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    error: Mapped[Optional[str]] = mapped_column(Text)

    notifications: Mapped['Notifications'] = relationship('Notifications', back_populates='notification_deliveries')
    users: Mapped['Users'] = relationship('Users', back_populates='notification_deliveries')


class Participation(Base):
    __tablename__ = 'participation'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='participation_applicationId_fkey'),
        PrimaryKeyConstraint('applicationId', name='participation_pkey'),
        Index('participation_submittedAt_idx', 'submittedAt'),
    )

    applicationId: Mapped[str] = mapped_column(Text, primary_key=True)
    invitedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    questions: Mapped[object] = mapped_column(JSONB, nullable=False)
    submittedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))
    attending: Mapped[Optional[bool]] = mapped_column(Boolean)
    answers: Mapped[Optional[object]] = mapped_column(JSONB)
    consentScan: Mapped[Optional[bytes]] = mapped_column(LargeBinary)
    scanMime: Mapped[Optional[str]] = mapped_column(Text)


class Reviews(Base):
    __tablename__ = 'reviews'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='reviews_applicationId_fkey'),
        ForeignKeyConstraint(['reviewerId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='reviews_reviewerId_fkey'),
        PrimaryKeyConstraint('id', name='reviews_pkey'),
        Index('reviews_applicationId_stageKind_reviewerId_key', 'applicationId', 'stageKind', 'reviewerId', unique=True),
        Index('reviews_reviewerId_stageKind_idx', 'reviewerId', 'stageKind'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    reviewerId: Mapped[str] = mapped_column(Text, nullable=False)
    assignedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text)
    assignedById: Mapped[Optional[str]] = mapped_column(Text)
    updatedById: Mapped[Optional[str]] = mapped_column(Text)
    releasedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    applications: Mapped['Applications'] = relationship('Applications', back_populates='reviews')
    users: Mapped['Users'] = relationship('Users', back_populates='reviews')
    review_markers: Mapped[list['ReviewMarkers']] = relationship('ReviewMarkers', back_populates='reviews')
    review_scores: Mapped[list['ReviewScores']] = relationship('ReviewScores', back_populates='reviews')


class SlotInterviewers(Base):
    __tablename__ = 'slot_interviewers'
    __table_args__ = (
        ForeignKeyConstraint(['slotId'], ['interview_slots.id'], ondelete='CASCADE', onupdate='CASCADE', name='slot_interviewers_slotId_fkey'),
        ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='slot_interviewers_userId_fkey'),
        PrimaryKeyConstraint('id', name='slot_interviewers_pkey'),
        Index('slot_interviewers_slotId_userId_key', 'slotId', 'userId', unique=True),
        Index('slot_interviewers_userId_idx', 'userId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    slotId: Mapped[str] = mapped_column(Text, nullable=False)
    userId: Mapped[str] = mapped_column(Text, nullable=False)

    interview_slots: Mapped['InterviewSlots'] = relationship('InterviewSlots', back_populates='slot_interviewers')
    users: Mapped['Users'] = relationship('Users', back_populates='slot_interviewers')


class StageDecisions(Base):
    __tablename__ = 'stage_decisions'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='stage_decisions_applicationId_fkey'),
        ForeignKeyConstraint(['decidedById'], ['users.id'], ondelete='SET NULL', onupdate='CASCADE', name='stage_decisions_decidedById_fkey'),
        PrimaryKeyConstraint('id', name='stage_decisions_pkey'),
        Index('stage_decisions_applicationId_stageKind_key', 'applicationId', 'stageKind', unique=True),
        Index('stage_decisions_stageKind_publishedAt_idx', 'stageKind', 'publishedAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    outcome: Mapped[Decisionoutcome] = mapped_column(Enum(Decisionoutcome, values_callable=lambda cls: [member.value for member in cls], name='DecisionOutcome'), nullable=False)
    decidedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    decidedById: Mapped[Optional[str]] = mapped_column(Text)
    publishedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    applications: Mapped['Applications'] = relationship('Applications', back_populates='stage_decisions')
    users: Mapped[Optional['Users']] = relationship('Users', back_populates='stage_decisions')


class Submissions(Base):
    __tablename__ = 'submissions'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='submissions_applicationId_fkey'),
        ForeignKeyConstraint(['uploadId'], ['uploads.id'], ondelete='SET NULL', onupdate='CASCADE', name='submissions_uploadId_fkey'),
        PrimaryKeyConstraint('id', name='submissions_pkey'),
        Index('submissions_applicationId_stageKind_replacedAt_idx', 'applicationId', 'stageKind', 'replacedAt'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    stageKind: Mapped[Stagekind] = mapped_column(Enum(Stagekind, values_callable=lambda cls: [member.value for member in cls], name='StageKind'), nullable=False)
    via: Mapped[Messagevia] = mapped_column(Enum(Messagevia, values_callable=lambda cls: [member.value for member in cls], name='MessageVia'), nullable=False, server_default=sa_text('\'SITE\'::"MessageVia"'))
    submittedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))
    uploadId: Mapped[Optional[str]] = mapped_column(Text)
    text: Mapped[Optional[str]] = mapped_column('text', Text)
    replacedAt: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP(precision=3))

    applications: Mapped['Applications'] = relationship('Applications', back_populates='submissions')
    uploads: Mapped[Optional['Uploads']] = relationship('Uploads', back_populates='submissions')


t_assessment_experts = Table(
    'assessment_experts', Base.metadata,
    Column('groupId', Text, primary_key=True),
    Column('userId', Text, primary_key=True),
    ForeignKeyConstraint(['groupId'], ['assessment_groups.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_experts_groupId_fkey'),
    ForeignKeyConstraint(['userId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_experts_userId_fkey'),
    PrimaryKeyConstraint('groupId', 'userId', name='assessment_experts_pkey'),
)


class AssessmentGroupNotes(Base):
    __tablename__ = 'assessment_group_notes'
    __table_args__ = (
        ForeignKeyConstraint(['authorId'], ['users.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_group_notes_authorId_fkey'),
        ForeignKeyConstraint(['groupId'], ['assessment_groups.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_group_notes_groupId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_group_notes_pkey'),
        Index('assessment_group_notes_groupId_authorId_key', 'groupId', 'authorId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    groupId: Mapped[str] = mapped_column(Text, nullable=False)
    authorId: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column('text', Text, nullable=False)
    updatedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False)

    users: Mapped['Users'] = relationship('Users', back_populates='assessment_group_notes')
    assessment_groups: Mapped['AssessmentGroups'] = relationship('AssessmentGroups', back_populates='assessment_group_notes')


class AssessmentMembers(Base):
    __tablename__ = 'assessment_members'
    __table_args__ = (
        ForeignKeyConstraint(['applicationId'], ['applications.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_members_applicationId_fkey'),
        ForeignKeyConstraint(['groupId'], ['assessment_groups.id'], ondelete='CASCADE', onupdate='CASCADE', name='assessment_members_groupId_fkey'),
        PrimaryKeyConstraint('id', name='assessment_members_pkey'),
        Index('assessment_members_applicationId_key', 'applicationId', unique=True),
        Index('assessment_members_groupId_idx', 'groupId'),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    groupId: Mapped[str] = mapped_column(Text, nullable=False)
    applicationId: Mapped[str] = mapped_column(Text, nullable=False)
    addedAt: Mapped[datetime.datetime] = mapped_column(TIMESTAMP(precision=3), nullable=False, server_default=sa_text('CURRENT_TIMESTAMP'))

    applications: Mapped['Applications'] = relationship('Applications', back_populates='assessment_members')
    assessment_groups: Mapped['AssessmentGroups'] = relationship('AssessmentGroups', back_populates='assessment_members')


class ReviewMarkers(Base):
    __tablename__ = 'review_markers'
    __table_args__ = (
        ForeignKeyConstraint(['markerId'], ['markers.id'], ondelete='CASCADE', onupdate='CASCADE', name='review_markers_markerId_fkey'),
        ForeignKeyConstraint(['reviewId'], ['reviews.id'], ondelete='CASCADE', onupdate='CASCADE', name='review_markers_reviewId_fkey'),
        PrimaryKeyConstraint('id', name='review_markers_pkey'),
        Index('review_markers_reviewId_markerId_key', 'reviewId', 'markerId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    reviewId: Mapped[str] = mapped_column(Text, nullable=False)
    markerId: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)

    markers: Mapped['Markers'] = relationship('Markers', back_populates='review_markers')
    reviews: Mapped['Reviews'] = relationship('Reviews', back_populates='review_markers')


class ReviewScores(Base):
    __tablename__ = 'review_scores'
    __table_args__ = (
        ForeignKeyConstraint(['criterionId'], ['criteria.id'], ondelete='CASCADE', onupdate='CASCADE', name='review_scores_criterionId_fkey'),
        ForeignKeyConstraint(['reviewId'], ['reviews.id'], ondelete='CASCADE', onupdate='CASCADE', name='review_scores_reviewId_fkey'),
        PrimaryKeyConstraint('id', name='review_scores_pkey'),
        Index('review_scores_reviewId_criterionId_key', 'reviewId', 'criterionId', unique=True),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    reviewId: Mapped[str] = mapped_column(Text, nullable=False)
    criterionId: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text)

    criteria: Mapped['Criteria'] = relationship('Criteria', back_populates='review_scores')
    reviews: Mapped['Reviews'] = relationship('Reviews', back_populates='review_scores')
