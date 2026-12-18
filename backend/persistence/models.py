from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, MetaData, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "autocare"
ACTIVE_CASE = "state NOT IN ('CLOSED', 'CANCELLED')"
OCCUPIED = "status IN ('BOOKED', 'IN_SERVICE')"
STATES = (
    "'RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION',"
    "'REOPENED','ESCALATED','CLOSED','CANCELLED'"
)


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class Identified:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class Contact(Identified, Base):
    __tablename__ = "contact_link"
    kipps_contact_id: Mapped[str] = mapped_column(Text, unique=True)
    projection_generation: Mapped[int] = mapped_column(BigInteger, server_default="0")
    projected_generation: Mapped[int] = mapped_column(BigInteger, server_default="0")


class Vehicle(Identified, Base):
    __tablename__ = "vehicle"
    __table_args__ = (UniqueConstraint("id", "contact_id", name="vehicle_owner"),)
    contact_id: Mapped[UUID] = mapped_column(ForeignKey("contact_link.id"), index=True)
    display_label: Mapped[str] = mapped_column(Text)


class Complaint(Identified, Base):
    __tablename__ = "complaint"
    __table_args__ = (
        ForeignKeyConstraint(["vehicle_id", "contact_id"], ["vehicle.id", "vehicle.contact_id"]),
        ForeignKeyConstraint(["prior_complaint_id", "contact_id"], ["complaint.id", "complaint.contact_id"]),
        UniqueConstraint("id", "contact_id", name="complaint_owner"),
        CheckConstraint(f"state IN ({STATES})", name="complaint_state"),
        CheckConstraint("category IN ('mechanical','electrical','service_quality','other')", name="complaint_category"),
        Index("one_active_case", "contact_id", unique=True, postgresql_where=text(ACTIVE_CASE)),
        Index("complaint_contact_state", "contact_id", "state"),
        Index("complaint_vehicle_owner", "vehicle_id", "contact_id"),
    )
    contact_id: Mapped[UUID] = mapped_column(ForeignKey("contact_link.id"))
    vehicle_id: Mapped[UUID]
    prior_complaint_id: Mapped[UUID | None] = mapped_column(index=True)
    description: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(35))
    category: Mapped[str | None] = mapped_column(Text)
    safety_flag: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    state: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(BigInteger, server_default="1")
    workflow_revision: Mapped[int] = mapped_column(BigInteger, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Receipt(Identified, Base):
    __tablename__ = "command_receipt"
    __table_args__ = (UniqueConstraint("principal_scope", "key", name="receipt_scope_key"),)
    principal_scope: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int] = mapped_column(Integer)
    response_body: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CaseEvent(Identified, Base):
    __tablename__ = "case_event"
    __table_args__ = (
        UniqueConstraint("complaint_id", "version", name="case_event_version"),
        CheckConstraint(f"from_state IN ({STATES}) AND to_state IN ({STATES}) OR "
                        f"from_state IS NULL AND to_state IN ({STATES})", name="case_event_states"),
    )
    complaint_id: Mapped[UUID] = mapped_column(ForeignKey("complaint.id"))
    receipt_id: Mapped[UUID] = mapped_column(ForeignKey("command_receipt.id"), index=True)
    version: Mapped[int] = mapped_column(BigInteger)
    from_state: Mapped[str | None] = mapped_column(Text)
    to_state: Mapped[str] = mapped_column(Text)
    event: Mapped[str] = mapped_column(Text)
    actor_ref: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Slot(Identified, Base):
    __tablename__ = "slot"
    __table_args__ = (
        UniqueConstraint("service_resource", "starts_at", name="slot_resource_start"),
        CheckConstraint("ends_at = starts_at + interval '30 minutes' AND "
                        "mod(extract(epoch from starts_at), 1800) = 0", name="slot_fixed_interval"),
        Index("slot_start", "starts_at"),
    )
    service_resource: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Appointment(Identified, Base):
    __tablename__ = "appointment"
    __table_args__ = (
        CheckConstraint("status IN ('BOOKED','IN_SERVICE','COMPLETED','SUPERSEDED','CANCELLED')",
                        name="appointment_status"),
        Index("one_occupied_slot", "slot_id", unique=True, postgresql_where=text(OCCUPIED)),
        Index("one_active_appointment", "complaint_id", unique=True, postgresql_where=text(OCCUPIED)),
    )
    complaint_id: Mapped[UUID] = mapped_column(ForeignKey("complaint.id"), index=True)
    slot_id: Mapped[UUID] = mapped_column(ForeignKey("slot.id"), index=True)
    status: Mapped[str] = mapped_column(Text)
    replaces_id: Mapped[UUID | None] = mapped_column(ForeignKey("appointment.id"), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Handoff(Identified, Base):
    __tablename__ = "handoff"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING','ACKNOWLEDGED','RELEASED')", name="handoff_status"),
        CheckConstraint("native_status IN ('UNVERIFIED','ASSIGNED','HANDED_BACK')", name="native_status"),
        CheckConstraint(f"prior_state IN ({STATES})", name="handoff_prior_state"),
        Index("one_unreleased_handoff", "complaint_id", unique=True,
              postgresql_where=text("status <> 'RELEASED'")),
        Index("handoff_pending", "status", "created_at", postgresql_where=text("status = 'PENDING'")),
    )
    complaint_id: Mapped[UUID] = mapped_column(ForeignKey("complaint.id"), index=True)
    prior_state: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    context_summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="PENDING")
    advisor_ref: Mapped[str | None] = mapped_column(Text)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disposition: Mapped[str | None] = mapped_column(Text)
    native_status: Mapped[str] = mapped_column(Text, server_default="UNVERIFIED")
    external_ref: Mapped[str | None] = mapped_column(Text)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OutboxJob(Identified, Base):
    __tablename__ = "outbox_job"
    __table_args__ = (
        CheckConstraint("(kind IN ('REMIND','CONFIRM') AND appointment_id IS NOT NULL) "
                        "OR (kind = 'CRM_SYNC' AND projection_generation IS NOT NULL)", name="job_scope"),
        CheckConstraint("status IN ('READY','RETRY','CLAIMED','DISPATCHING','ACCEPTED','DELIVERED',"
                        "'FAILED','UNKNOWN','CANCELLED')", name="job_status"),
        Index("once_per_workflow", "complaint_id", "workflow_revision", "kind", unique=True,
              postgresql_where=text("kind IN ('REMIND','CONFIRM')")),
        UniqueConstraint("complaint_id", "projection_generation", name="once_per_projection"),
        Index("job_due", "due_at", postgresql_where=text("status IN ('READY','RETRY')")),
        Index("job_lease", "lease_until", postgresql_where=text("status = 'CLAIMED'")),
    )
    complaint_id: Mapped[UUID] = mapped_column(ForeignKey("complaint.id"))
    appointment_id: Mapped[UUID | None] = mapped_column(ForeignKey("appointment.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    workflow_revision: Mapped[int] = mapped_column(BigInteger)
    projection_generation: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text, server_default="READY")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    lease_token: Mapped[UUID | None]
    lease_owner: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_ref: Mapped[str | None] = mapped_column(Text)
    last_error_code: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class ActionProposal(Identified, Base):
    __tablename__ = "action_proposal"
    __table_args__ = (
        UniqueConstraint("contact_id", "confirmation_ref", name="proposal_confirmation_once"),
        Index("proposal_contact_expiry", "contact_id", "expires_at"),
    )
    contact_id: Mapped[UUID] = mapped_column(ForeignKey("contact_link.id"))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    action: Mapped[str] = mapped_column(Text)
    arguments: Mapped[dict] = mapped_column(JSONB)
    expected_version: Mapped[int | None] = mapped_column(BigInteger)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_receipt_id: Mapped[UUID | None] = mapped_column(ForeignKey("command_receipt.id"), unique=True)
    confirmation_ref: Mapped[str | None] = mapped_column(Text)
