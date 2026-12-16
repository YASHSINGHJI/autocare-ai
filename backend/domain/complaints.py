import hashlib
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from backend.api.schemas import (
    BookAppointment, CancelComplaint, Case, ClassifyComplaint, Command, CreateComplaint,
    EscalateComplaint, RescheduleAppointment, Resolution,
)
from backend.domain.errors import Problem
from backend.domain.rules import classify
from backend.persistence.case_lock import lock_command
from backend.persistence.models import (
    ACTIVE_CASE, OCCUPIED, Appointment, CaseEvent, Complaint, Contact, Handoff,
    OutboxJob, Receipt, Slot, Vehicle,
)


def owned_vehicle(db: Session, contact_id: UUID, vehicle_id: UUID) -> Vehicle:
    vehicle = db.scalar(select(Vehicle).where(Vehicle.id == vehicle_id, Vehicle.contact_id == contact_id))
    if vehicle is None:
        raise Problem(404, "not_found", "Vehicle not found.")
    return vehicle


def owned_case(db: Session, contact_id: UUID, case_id: UUID, *, lock: bool = False) -> Complaint:
    query = select(Complaint).where(Complaint.id == case_id, Complaint.contact_id == contact_id)
    case = db.scalar(query.with_for_update() if lock else query)
    if case is None:
        raise Problem(404, "not_found", "Complaint not found.")
    return case


def case_view(db: Session, case: Complaint) -> Case:
    appointment_id = None
    if case.state in {"BOOKED", "IN_SERVICE"}:
        appointment_id = db.scalar(
            select(Appointment.id).where(Appointment.complaint_id == case.id, text(OCCUPIED))
        )
    if case.state in {"AWAITING_CONFIRMATION", "CLOSED"}:
        appointment_id = db.scalar(
            select(Appointment.id).where(Appointment.complaint_id == case.id, Appointment.status == "COMPLETED")
            .order_by(Appointment.completed_at.desc().nulls_last(), Appointment.id).limit(1)
        )
    return case_response(case, appointment_id)


def case_response(case: Complaint, appointment_id: UUID | None) -> Case:
    return Case(id=case.id, state=case.state, version=case.version,
                workflow_revision=case.workflow_revision, language=case.language,
                appointment_id=appointment_id)


def available_slots(db: Session, contact_id: UUID, case_id: UUID, day: date, zone: ZoneInfo):
    case = owned_case(db, contact_id, case_id)
    if case.state not in {"CLASSIFIED", "BOOKED"}:
        return []
    start = datetime.combine(day, time.min, zone)
    end = datetime.combine(day + timedelta(days=1), time.min, zone)
    occupancy = select(Appointment.id).where(Appointment.slot_id == Slot.id, text(OCCUPIED))
    return db.scalars(select(Slot).where(
        Slot.starts_at >= start,
        Slot.starts_at < end,
        Slot.starts_at > datetime.now(UTC),
        ~occupancy.exists(),
    ).order_by(Slot.starts_at, Slot.id)).all()


def _appointment(db: Session, case: Complaint, appointment_id: UUID, status: str) -> Appointment:
    appointment = db.scalar(select(Appointment).where(
        Appointment.complaint_id == case.id, Appointment.id == appointment_id,
    ).with_for_update())
    if appointment is None:
        raise Problem(404, "not_found", "Appointment not found.")
    if appointment.status != status or case_view(db, case).appointment_id != appointment.id:
        raise Problem(409, "invalid_transition", "This is not the current appointment for that action.")
    return appointment


def _book(
    db: Session, case: Complaint, slot_id: UUID, now: datetime, previous: Appointment | None = None,
) -> None:
    slot_ids = {slot_id, previous.slot_id} if previous else {slot_id}
    slots = db.scalars(select(Slot).where(Slot.id.in_(slot_ids)).order_by(Slot.id).with_for_update())
    slot = next((item for item in list(slots) if item.id == slot_id), None)
    if slot is None:
        raise Problem(404, "not_found", "Slot not found.")
    now = max(now, datetime.now(UTC))
    occupied = db.scalar(select(Appointment.id).where(Appointment.slot_id == slot.id, text(OCCUPIED)))
    if occupied or slot.starts_at <= now:
        raise Problem(409, "slot_taken", "Slot is no longer available.")
    if previous is not None:
        previous.status = "SUPERSEDED"
        db.flush()
        cancel_obsolete_jobs(db, case.id, now)
    appointment = Appointment(
        id=uuid4(), complaint_id=case.id, slot_id=slot.id, status="BOOKED",
        replaces_id=previous.id if previous else None,
    )
    db.add(appointment)
    db.flush()
    case.state = "BOOKED"
    case.workflow_revision += 1
    db.add(OutboxJob(
        complaint_id=case.id, appointment_id=appointment.id, kind="REMIND",
        workflow_revision=case.workflow_revision, due_at=max(now, slot.starts_at - timedelta(days=1)),
    ))


def _resolve(db: Session, case: Complaint, command: Resolution, now: datetime) -> tuple[str, str | None]:
    if case.state != "AWAITING_CONFIRMATION":
        raise Problem(409, "invalid_transition", "This complaint is not awaiting confirmation.")
    _appointment(db, case, command.appointment_id, "COMPLETED")
    cancel_obsolete_jobs(db, case.id, now)
    case.workflow_revision += 1
    if command.outcome == "resolved":
        case.state = "CLOSED"
        return "confirm", None
    reason = "unresolved_post_service"
    case.state = "ESCALATED"
    case.workflow_revision += 1
    case.version += 1
    db.add(Handoff(complaint_id=case.id, prior_state="REOPENED", reason=reason, context_summary=case.summary))
    return "escalate", reason


def cancel_case(db: Session, case: Complaint, source_state: str, now: datetime) -> None:
    if source_state not in {"RECEIVED", "CLASSIFIED", "BOOKED", "REOPENED"}:
        raise Problem(409, "invalid_transition", "This complaint cannot be withdrawn in its current state.")
    if source_state == "BOOKED":
        appointment = db.scalar(select(Appointment).where(
            Appointment.complaint_id == case.id, Appointment.status == "BOOKED",
        ).with_for_update())
        if appointment is None:
            raise Problem(409, "invalid_transition", "The booked appointment is unavailable.")
        db.get(Slot, appointment.slot_id, with_for_update=True)
        appointment.status = "CANCELLED"
    case.state = "CANCELLED"
    case.workflow_revision += 1
    cancel_obsolete_jobs(db, case.id, now)


def escalate_case(db: Session, case: Complaint, command: EscalateComplaint, now: datetime) -> None:
    if case.state in {"ESCALATED", "CLOSED", "CANCELLED"}:
        raise Problem(409, "invalid_transition", "This complaint cannot be escalated in its current state.")
    db.add(Handoff(complaint_id=case.id, prior_state=case.state, reason=command.reason,
                   context_summary=command.context_summary))
    case.state = "ESCALATED"
    if command.reason == "safety":
        case.safety_flag = True
    case.workflow_revision += 1
    cancel_obsolete_jobs(db, case.id, now)


def execute(
    db: Session, contact_id: UUID, key: str, path: str,
    command: CreateComplaint | ClassifyComplaint | BookAppointment | Resolution | CancelComplaint | EscalateComplaint,
    case_id: UUID | None = None,
) -> tuple[Case, int]:
    with db.begin():
        return execute_in_transaction(db, contact_id, key, path, command, case_id)


def execute_in_transaction(
    db: Session, contact_id: UUID, key: str, path: str,
    command: CreateComplaint | ClassifyComplaint | BookAppointment | Resolution | CancelComplaint | EscalateComplaint,
    case_id: UUID | None = None, *, before_apply: Callable[[], None] | None = None,
) -> tuple[Case, int]:
    scope = f"contact:{contact_id}"
    digest = request_hash(path, command)

    if case_id is not None:
        lock_command(db, case_id)
    contact = db.get(Contact, contact_id, with_for_update=True)
    if contact is None:
        raise Problem(403, "unbound_principal", "Contact binding unavailable.")

    case = owned_case(db, contact_id, case_id, lock=True) if case_id else None
    if isinstance(command, CreateComplaint):
        owned_vehicle(db, contact_id, command.vehicle_id)
        if command.prior_complaint_id:
            owned_case(db, contact_id, command.prior_complaint_id)

    replay = replay_receipt(db, scope, key, digest)
    if replay is not None:
        return replay

    if before_apply is not None:
        before_apply()

    now = datetime.now(UTC)
    old_state = case.state if case else None
    reason = None
    status = 200
    if isinstance(command, CreateComplaint):
        active_id = db.scalar(select(Complaint.id).where(Complaint.contact_id == contact_id, text(ACTIVE_CASE)))
        if active_id:
            raise Problem(409, "active_case_exists", f"Active complaint: {active_id}")
        case = Complaint(
            contact_id=contact_id, vehicle_id=command.vehicle_id,
            prior_complaint_id=command.prior_complaint_id, description=command.description,
            summary=command.description, language=command.language, state="RECEIVED",
            version=1, workflow_revision=0,
        )
        db.add(case)
        event, status = "save", 201
    else:
        if case.version != command.expected_version:
            raise Problem(409, "stale_version", "Refresh the complaint before trying again.")
        if isinstance(command, ClassifyComplaint):
            if case.state not in {"RECEIVED", "REOPENED"}:
                raise Problem(409, "invalid_transition", "This complaint cannot be classified.")
            case.category = command.category
            case.safety_flag = command.safety_flag
            assessment = command.assessment
            if case.language.lower().split("-")[0] not in {"en", "hi"}:
                assessment = "uncertain"
            case.state, reason = classify(assessment, case.safety_flag)
            event = "classify"
            if reason:
                event = "escalate"
                case.workflow_revision += 1
                cancel_obsolete_jobs(db, case.id, now)
                db.add(Handoff(complaint_id=case.id, prior_state=old_state,
                               reason=reason, context_summary=case.summary))
        elif isinstance(command, CancelComplaint):
            cancel_case(db, case, case.state, now)
            event, reason = "cancel", command.reason
        elif isinstance(command, EscalateComplaint):
            escalate_case(db, case, command, now)
            event, reason = "escalate", command.reason
        elif isinstance(command, Resolution):
            event, reason = _resolve(db, case, command, now)
        elif isinstance(command, RescheduleAppointment):
            if case.state != "BOOKED":
                raise Problem(409, "invalid_transition", "Only booked complaints can be rescheduled.")
            previous = _appointment(db, case, command.appointment_id, "BOOKED")
            _book(db, case, command.slot_id, now, previous)
            event = "reschedule"
        else:
            if case.state != "CLASSIFIED":
                raise Problem(409, "invalid_transition", "Classify the complaint before booking.")
            event = "book"
            _book(db, case, command.slot_id, now)
        case.version += 1

    result = record_change(db, contact, case, scope, key, digest, status, event, old_state, now, reason)
    return result, status


def request_hash(path: str, command: Command) -> str:
    payload = json.dumps(["POST", path, command.model_dump(mode="json")], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def replay_receipt(db: Session, scope: str, key: str, digest: str) -> tuple[Case, int] | None:
    receipt = db.scalar(select(Receipt).where(Receipt.principal_scope == scope, Receipt.key == key))
    if receipt is not None:
        if receipt.request_hash != digest:
            raise Problem(409, "key_reused", "This key was used for a different request.")
        return Case.model_validate(receipt.response_body), receipt.response_status
    return None


def cancel_obsolete_jobs(db: Session, case_id: UUID, now: datetime) -> None:
    db.execute(update(OutboxJob).where(
        OutboxJob.complaint_id == case_id,
        OutboxJob.status.in_(["READY", "RETRY", "CLAIMED"]),
    ).values(status="CANCELLED", updated_at=now, lease_token=None, lease_owner=None, lease_until=None))


def record_change(
    db: Session, contact: Contact, case: Complaint, scope: str, key: str, digest: str,
    status: int, event: str, old_state: str | None, now: datetime, reason: str | None = None,
) -> Case:
    contact.projection_generation += 1
    db.flush()
    result = case_view(db, case)
    receipt = Receipt(
        id=uuid4(), principal_scope=scope, key=key, request_hash=digest,
        response_status=status, response_body=result.model_dump(mode="json"),
    )
    db.add(receipt)
    db.add(OutboxJob(
        complaint_id=case.id, kind="CRM_SYNC", workflow_revision=case.workflow_revision,
        projection_generation=contact.projection_generation, due_at=now,
    ))
    db.flush()
    if event == "escalate" and old_state == "AWAITING_CONFIRMATION" and reason == "unresolved_post_service":
        db.add(CaseEvent(
            complaint_id=case.id, receipt_id=receipt.id, version=case.version - 1,
            from_state=old_state, to_state="REOPENED", event="reopen", actor_ref=scope, reason=reason,
        ))
        old_state = "REOPENED"
    db.add(CaseEvent(
        complaint_id=case.id, receipt_id=receipt.id, version=case.version, from_state=old_state,
        to_state=case.state, event=event, actor_ref=scope, reason=reason,
    ))
    return result
