from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from complydrive.utils.time import utc_now


class Base(DeclarativeBase):
    pass


class School(Base):
    __tablename__ = "schools"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    plan: Mapped[str] = mapped_column(String(64), default="starter")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    api_key_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    town: Mapped[str] = mapped_column(String(128), default="")
    whatsapp: Mapped[str] = mapped_column(String(32), default="")
    momo_number: Mapped[str] = mapped_column(String(32), default="")
    listed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    drivers: Mapped[list[Driver]] = relationship(back_populates="school")
    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="school")


class Driver(Base):
    __tablename__ = "drivers"
    __table_args__ = (UniqueConstraint("school_id", "driver_id", name="uq_school_driver"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), index=True)
    driver_id: Mapped[str] = mapped_column(String(64), index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(64))
    branch_id: Mapped[str] = mapped_column(String(64), default="")
    licence_class: Mapped[str] = mapped_column(String(32))
    licence_expiry: Mapped[date] = mapped_column(Date)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    risk_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_band: Mapped[str | None] = mapped_column(String(16), nullable=True)

    school: Mapped[School] = relationship(back_populates="drivers")


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("school_id", "vehicle_id", name="uq_school_vehicle"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64), index=True)
    plate_number: Mapped[str] = mapped_column(String(64))
    vehicle_type: Mapped[str] = mapped_column(String(64))
    branch_id: Mapped[str] = mapped_column(String(64), default="")
    roadworthy_expiry: Mapped[date] = mapped_column(Date)
    insurance_expiry: Mapped[date] = mapped_column(Date)

    school: Mapped[School] = relationship(back_populates="vehicles")


class RenewalEvent(Base):
    __tablename__ = "renewal_events"
    __table_args__ = (UniqueConstraint("school_id", "renewal_id", name="uq_school_renewal"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    renewal_id: Mapped[str] = mapped_column(String(64), index=True)
    driver_id: Mapped[str] = mapped_column(String(64), index=True)
    doc_type: Mapped[str] = mapped_column(String(32))
    renewed_on: Mapped[date] = mapped_column(Date)
    expiry_at_renewal: Mapped[date] = mapped_column(Date)
    days_before_expiry: Mapped[int] = mapped_column(Integer)
    was_late: Mapped[bool] = mapped_column(Boolean)
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_key: Mapped[str] = mapped_column(String(128), unique=True)
    source_name: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[str] = mapped_column(String(512))
    title: Mapped[str] = mapped_column(String(512))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), default="general")
    status: Mapped[str] = mapped_column(String(32), default="pending_review")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # fixture | sample | official | news. Only official + live fetch can be cited.
    authority: Mapped[str] = mapped_column(String(32), default="fixture")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    quality_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    fetch_status: Mapped[str] = mapped_column(String(32), default="fixture")
    quality_notes: Mapped[str] = mapped_column(Text, default="")
    stale_after_days: Mapped[int] = mapped_column(Integer, default=180)
    claim_types: Mapped[str] = mapped_column(String(128), default="")


class SourceFetch(Base):
    """One attempt to read an allowlisted page. Failures stay here and are not cited."""

    __tablename__ = "source_fetches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String(128))
    requested_url: Mapped[str] = mapped_column(String(512))
    final_url: Mapped[str] = mapped_column(String(512), default="")
    http_status: Mapped[int] = mapped_column(Integer, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    quality_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class OfficialClaim(Base):
    """A quote copied from an approved official extract. Never model-written."""

    __tablename__ = "official_claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_key: Mapped[str] = mapped_column(String(128), index=True)
    claim_type: Mapped[str] = mapped_column(String(32))
    quote: Mapped[str] = mapped_column(Text)
    amount_text: Mapped[str] = mapped_column(String(64), default="")
    source_url: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(32), default="approved")


class DecisionSnapshot(Base):
    """Features known on a decision morning, labeled only after a later renewal."""

    __tablename__ = "decision_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "school_id",
            "entity_type",
            "entity_id",
            "doc_type",
            "decided_on",
            name="uq_decision_snapshot",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    doc_type: Mapped[str] = mapped_column(String(32))
    decided_on: Mapped[date] = mapped_column(Date)
    days_until_expiry: Mapped[int] = mapped_column(Integer)
    prior_late_count: Mapped[int] = mapped_column(Integer, default=0)
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)
    policy: Mapped[str] = mapped_column(String(64), default="baseline_reminder_rule")
    outcome_was_late: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    outcome_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class OpsRun(Base):
    """One Prefect job for a school, or for the platform when school_id is empty."""

    __tablename__ = "ops_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True, default="")
    flow_name: Mapped[str] = mapped_column(String(64), index=True)
    ran_on: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(Text, default="")
    finished_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ComplianceCensus(Base):
    """Document counts on a calendar day, kept so a later report can see 90 days ago."""

    __tablename__ = "compliance_census"
    __table_args__ = (UniqueConstraint("school_id", "observed_on", name="uq_compliance_census"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    observed_on: Mapped[date] = mapped_column(Date)
    overdue_count: Mapped[int] = mapped_column(Integer, default=0)
    due_soon_count: Mapped[int] = mapped_column(Integer, default=0)
    ok_count: Mapped[int] = mapped_column(Integer, default=0)


class Reminder(Base):
    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    doc_type: Mapped[str] = mapped_column(String(32))
    channel: Mapped[str] = mapped_column(String(32), default="email+whatsapp+sms")
    offset_days: Mapped[int] = mapped_column(Integer)
    scheduled_for: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class OutboundMessage(Base):
    """Email, WhatsApp, or SMS prepared for the school to send."""

    __tablename__ = "outbound_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    recipient: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="ready")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class LessonAssignment(Base):
    __tablename__ = "lesson_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64))
    driver_id: Mapped[str] = mapped_column(String(64))
    student_name: Mapped[str] = mapped_column(String(255))
    scheduled_for: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default="scheduled")
    warning: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class RenewalClass(Base):
    __tablename__ = "renewal_classes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    held_on: Mapped[date] = mapped_column(Date)
    capacity: Mapped[int] = mapped_column(Integer, default=20)
    fee_ghs: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class RenewalBooking(Base):
    __tablename__ = "renewal_bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("renewal_classes.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(64), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(32), default="booked")
    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    momo_reference: Mapped[str] = mapped_column(String(64), default="")
    certificate_code: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class EnforcementNotice(Base):
    """A pasted Traffitech or roadside notice. Open notices keep the car in the yard."""

    __tablename__ = "enforcement_notices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64), default="")
    plate: Mapped[str] = mapped_column(String(64), default="")
    raw_text: Mapped[str] = mapped_column(Text)
    received_on: Mapped[date] = mapped_column(Date)
    pay_by: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Branch(Base):
    """One yard of a school. Cars and instructors have a home branch."""

    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("school_id", "branch_id", name="uq_school_branch"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    branch_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class RoadOffence(Base):
    """One offence attributed to a driver. The amount is whatever the notice printed."""

    __tablename__ = "road_offences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    branch_id: Mapped[str] = mapped_column(String(64), default="")
    driver_id: Mapped[str] = mapped_column(String(64), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64), default="")
    plate: Mapped[str] = mapped_column(String(64), default="")
    kind: Mapped[str] = mapped_column(String(32))
    occurred_on: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), default="traffitech")
    ticket_number: Mapped[str] = mapped_column(String(64), default="")
    amount_text: Mapped[str] = mapped_column(String(64), default="")
    raw_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class RefresherNeed(Base):
    """The company's open decision: what training this driver should repeat."""

    __tablename__ = "refresher_needs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    driver_id: Mapped[str] = mapped_column(String(64), index=True)
    topic: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default="")
    offence_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class InspectionTick(Base):
    __tablename__ = "inspection_ticks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64))
    item: Mapped[str] = mapped_column(String(64))
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(Text, default="")
    checked_on: Mapped[date] = mapped_column(Date)
    event_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class SyncEvent(Base):
    """An offline action uploaded once. The same event id is ignored the second time."""

    __tablename__ = "sync_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    device_id: Mapped[str] = mapped_column(String(64), default="")
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="applied")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class ClearanceEvidence(Base):
    """A photo of a renewed document. Saving it moves the expiry and can clear a hold."""

    __tablename__ = "clearance_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    doc_type: Mapped[str] = mapped_column(String(32))
    new_expiry: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")
    filename: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PracticeAttempt(Base):
    """One graded highway-practice answer. The topic model stays shut until there are enough."""

    __tablename__ = "practice_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True, default="public")
    learner_name: Mapped[str] = mapped_column(String(255), default="")
    topic: Mapped[str] = mapped_column(String(64), index=True)
    correct: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), unique=True)
    plan: Mapped[str] = mapped_column(String(64), default="starter")
    amount_ghs: Mapped[float] = mapped_column(Float, default=150.0)
    status: Mapped[str] = mapped_column(String(32), default="trialing")
    provider: Mapped[str] = mapped_column(String(64), default="paystack_stub")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    school_id: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(128), default="system")
    action: Mapped[str] = mapped_column(String(128))
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    memberships: Mapped[list[Membership]] = relationship(back_populates="user")
    sessions: Mapped[list[AuthSession]] = relationship(back_populates="user")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "school_id", name="uq_user_school"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"), index=True)
    role: Mapped[str] = mapped_column(String(32), default="staff")  # org_admin | staff
    modules: Mapped[str] = mapped_column(Text, default="")  # comma-separated module keys
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user: Mapped[User] = relationship(back_populates="memberships")
    school: Mapped[School] = relationship()


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    school_id: Mapped[str | None] = mapped_column(ForeignKey("schools.id"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(32), default="staff")
    modules: Mapped[str] = mapped_column(Text, default="")
    invited_by: Mapped[str] = mapped_column(String(255), default="system")
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    user: Mapped[User] = relationship(back_populates="sessions")
