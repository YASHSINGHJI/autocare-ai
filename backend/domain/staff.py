import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, text, true
from sqlalchemy.orm import Session

from backend.api.schemas import (
    AppointmentContext, CancelComplaint, Case, CheckIn, CompleteService, EscalateComplaint,
    PendingHandoff, ReconcileHandoff, ResumeComplaint, Versioned,
)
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
        reason = None
        if isinstance(command, CheckIn):
            event = _update_appointment(db, case, command, now)
        elif isinstance(command, EscalateComplaint):
            complaints.escalate_case(db, case, command, now)
            event, reason = "escalate", command.reason
        elif isinstance(command, CancelComplaint):
            handoff = _assigned_handoff(db, case, advisor_ref) if case.state == "ESCALATED" else None
            complaints.cancel_case(db, case, handoff.prior_state if handoff else case.state, now)
            if handoff:
                handoff.status = "RELEASED"
                handoff.disposition = command.reason
            event, reason = "cancel", command.reason
        elif isinstance(command, ReconcileHandoff):
            handoff = _assigned_handoff(db, case, advisor_ref)
            handoff.native_status = command.observed_status
            handoff.external_ref = command.external_ref
            handoff.reconciled_at = now
            event = "reconcile_handoff"
        elif isinstance(command, ResumeComplaint):
            _resume(db, case, _assigned_handoff(db, case, advisor_ref), command, now)
            event = "resume"
        else:
            _acknowledge(db, case, advisor_ref, now)
            event = "acknowledge"
        case.version += 1
        return complaints.record_change(db, contact, case, scope, key, digest, 200, event, old_state, now, reason)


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


def _assigned_handoff(db: Session, case: Complaint, advisor_ref: str) -> Handoff:
    if case.state != "ESCALATED":
        raise Problem(409, "invalid_transition", "This complaint has no active handoff.")
    handoff = db.scalar(select(Handoff).where(
        Handoff.complaint_id == case.id, Handoff.status == "ACKNOWLEDGED",
    ).with_for_update())
    if handoff is None or handoff.advisor_ref != advisor_ref:
        raise Problem(403, "insufficient_role", "Only the assigned advisor can update this handoff.")
    return handoff


def _resume(db: Session, case: Complaint, handoff: Handoff, command: ResumeComplaint, now: datetime) -> None:
    if not command.safety_cleared or not command.native_handback_confirmed or handoff.native_status != "HANDED_BACK":
        raise Problem(409, "invalid_transition", "Recorded handback and safety clearance are required.")
    state = handoff.prior_state
    status = {"BOOKED": "BOOKED", "IN_SERVICE": "IN_SERVICE", "AWAITING_CONFIRMATION": "COMPLETED"}.get(state)
    appointment = None
    due_at = now
    if status is not None:
        appointment = db.scalar(select(Appointment).where(
            Appointment.complaint_id == case.id, Appointment.status == status,
        ).order_by(Appointment.completed_at.desc().nulls_last(), Appointment.id).limit(1).with_for_update())
        if appointment is None:
            raise Problem(409, "invalid_transition", "The saved appointment is unavailable.")
        if state == "BOOKED":
            slot = db.get(Slot, appointment.slot_id, with_for_update=True)
            now = datetime.now(UTC)
            if slot.starts_at <= now:
                appointment.status = "CANCELLED"
                state = "REOPENED"
            else:
                due_at = max(now, slot.starts_at - timedelta(days=1))
    handoff.status = "RELEASED"
    handoff.disposition = command.disposition
    case.state = state
    case.safety_flag = False
    case.workflow_revision += 1
    complaints.cancel_obsolete_jobs(db, case.id, now)
    kind = {"BOOKED": "REMIND", "AWAITING_CONFIRMATION": "CONFIRM"}.get(state)
    if kind is not None:
        submitted = db.scalar(select(OutboxJob.id).where(
            OutboxJob.appointment_id == appointment.id, OutboxJob.kind == kind,
            OutboxJob.status.in_(["DISPATCHING", "ACCEPTED", "DELIVERED", "UNKNOWN"]),
        ).limit(1))
        if submitted is None:
            db.add(OutboxJob(
                complaint_id=case.id, appointment_id=appointment.id, kind=kind,
                workflow_revision=case.workflow_revision, due_at=due_at,
            ))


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
