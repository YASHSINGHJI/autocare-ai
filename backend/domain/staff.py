import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text, true
from sqlalchemy.orm import Session

from backend.api.schemas import AppointmentContext, Case, CheckIn, CompleteService, PendingHandoff, Versioned
from backend.domain import complaints
from backend.domain.errors import Problem
from backend.persistence.case_lock import lock_command
from backend.persistence.models import Appointment, Complaint, Contact, Handoff, OutboxJob, Slot


def get_case(db: Session, case_id: UUID) -> Complaint:
    case = db.get(Complaint, case_id)
    if case is None:
        raise Problem(404, "not_found", "Complaint not found.")
    return case


def pending_handoffs(db: Session) -> list[PendingHandoff]:
    appointment = (
        select(Appointment.id, Appointment.status, Slot.starts_at, Slot.ends_at)
        .join(Slot, Slot.id == Appointment.slot_id)
        .where(
            Appointment.complaint_id == Complaint.id,
            (
                ((Handoff.prior_state == "BOOKED") & (Appointment.status == "BOOKED"))
                | ((Handoff.prior_state == "IN_SERVICE") & (Appointment.status == "IN_SERVICE"))
                | (Handoff.prior_state.in_(["AWAITING_CONFIRMATION", "REOPENED"])
                   & (Appointment.status == "COMPLETED"))
            ),
        )
        .order_by(Appointment.completed_at.desc().nulls_last(), Appointment.id)
        .limit(1)
        .lateral()
    )
    rows = db.execute(
        select(Complaint, Handoff, *appointment.c)
        .select_from(Handoff)
        .join(Complaint, Complaint.id == Handoff.complaint_id)
        .outerjoin(appointment, true())
        .where(Handoff.status == "PENDING", Complaint.state == "ESCALATED")
        .order_by(Handoff.created_at, Handoff.id)
    )
    return [
        PendingHandoff(
            case=complaints.case_response(case, appointment_id),
            language=case.language,
            reason=handoff.reason,
            summary=handoff.context_summary,
            appointment=AppointmentContext(id=appointment_id, status=status, starts_at=starts_at,
                                           ends_at=ends_at) if appointment_id else None,
        )
        for case, handoff, appointment_id, status, starts_at, ends_at in rows
    ]


def execute(db: Session, advisor_ref: str, key: str, path: str, command: Versioned, case_id: UUID) -> Case:
    scope = f"advisor:{advisor_ref}"
    digest = complaints.request_hash(path, command)
    with db.begin():
        # Staff may use the same command key on different customers; serialize that receipt across cases.
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:scope_key, 0))"),
                   {"scope_key": json.dumps([scope, key])})
        owner = db.scalar(select(Complaint.contact_id).where(Complaint.id == case_id))
        if owner is None:
            raise Problem(404, "not_found", "Complaint not found.")
        lock_command(db, case_id)
        contact = db.get(Contact, owner, with_for_update=True)
        case = complaints.owned_case(db, owner, case_id, lock=True)
        replay = complaints.replay_receipt(db, scope, key, digest)
        if replay is not None:
            return replay[0]
        if case.version != command.expected_version:
            raise Problem(409, "stale_version", "Refresh the complaint before trying again.")
        now = datetime.now(UTC)
        old_state = case.state
        if isinstance(command, CheckIn):
            event = _update_appointment(db, case, command, now)
        else:
            _acknowledge(db, case, advisor_ref, now)
            event = "acknowledge"
        case.version += 1
        return complaints.record_change(db, contact, case, scope, key, digest, 200, event, old_state, now)


def _update_appointment(db: Session, case: Complaint, command: CheckIn, now: datetime) -> str:
    expected = "IN_SERVICE" if isinstance(command, CompleteService) else "BOOKED"
    if case.state != expected:
        raise Problem(409, "invalid_transition", f"This command requires a complaint in {expected}.")
    appointment = db.scalar(select(Appointment).where(
        Appointment.complaint_id == case.id, Appointment.id == command.appointment_id,
    ).with_for_update())
    if appointment is None:
        raise Problem(404, "not_found", "Appointment not found.")
    if appointment.status != expected:
        raise Problem(409, "invalid_transition", "This is not the current appointment for that action.")

    case.workflow_revision += 1
    complaints.cancel_obsolete_jobs(db, case.id, now)
    if isinstance(command, CompleteService):
        appointment.status = "COMPLETED"
        appointment.completed_at = now
        case.state = "AWAITING_CONFIRMATION"
        case.summary = command.summary
        db.add(OutboxJob(
            complaint_id=case.id, appointment_id=appointment.id, kind="CONFIRM",
            workflow_revision=case.workflow_revision, due_at=now,
        ))
        return "complete_service"

    appointment.status = "IN_SERVICE"
    case.state = "IN_SERVICE"
    return "check_in"


def _acknowledge(db: Session, case: Complaint, advisor_ref: str, now: datetime) -> None:
    if case.state != "ESCALATED":
        raise Problem(409, "invalid_transition", "Only escalated cases can be acknowledged.")
    handoff = db.scalar(select(Handoff).where(
        Handoff.complaint_id == case.id, Handoff.status == "PENDING",
    ).with_for_update())
    if handoff is None:
        raise Problem(409, "invalid_transition", "This case has no pending handoff.")
    handoff.status = "ACKNOWLEDGED"
    handoff.advisor_ref = advisor_ref
    handoff.acknowledged_at = now
