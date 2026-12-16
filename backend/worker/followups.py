from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.persistence.case_lock import dispatch_lock
from backend.persistence.models import Appointment, Complaint, Contact, Handoff, OutboxJob, Slot

LEASE = timedelta(seconds=60)
RETRY_DELAY = timedelta(minutes=1)
KINDS = ("REMIND", "CONFIRM")
MAX_ATTEMPTS = 3
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Consent:
    allowed: bool | None
    destination: str | None = None
    language: str | None = None


@dataclass(frozen=True)
class Followup:
    job_id: UUID
    complaint_id: UUID
    appointment_id: UUID
    kind: str
    destination: str
    language: str
    starts_at: datetime


@dataclass(frozen=True)
class DispatchResult:
    # RETRY is reserved for definitive evidence that the call was not submitted.
    status: Literal["ACCEPTED", "FAILED", "RETRY", "UNKNOWN"]
    provider_ref: str | None = None


def _release(job: OutboxJob, status: str, error: str | None = None) -> None:
    job.status = status
    job.last_error_code = error
    job.lease_token = job.lease_owner = job.lease_until = None
    if status == "RETRY":
        job.due_at = datetime.now(UTC) + RETRY_DELAY


def _claim(engine: Engine, worker: str) -> tuple[UUID, UUID, UUID, str] | None:
    now = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        expired = db.scalars(select(OutboxJob).where(
            OutboxJob.kind.in_(KINDS), OutboxJob.status == "DISPATCHING", OutboxJob.lease_until <= now,
        ).order_by(OutboxJob.lease_until, OutboxJob.id).limit(20).with_for_update(skip_locked=True)).all()
        for item in expired:
            _release(item, "UNKNOWN", "dispatch_lease_expired")
            logger.warning("followup_dispatch_expired", extra={"job_id": str(item.id)})
        job = db.scalar(select(OutboxJob).where(
            OutboxJob.kind.in_(KINDS), OutboxJob.due_at <= now,
            OutboxJob.status.in_(("READY", "RETRY"))
            | ((OutboxJob.status == "CLAIMED") & (OutboxJob.lease_until <= now)),
        ).order_by(OutboxJob.due_at, OutboxJob.id).limit(1).with_for_update(skip_locked=True))
        if job is None:
            return None
        job.status = "CLAIMED"
        job.lease_token = uuid4()
        job.lease_owner = worker
        job.lease_until = now + LEASE
        contact_ref = db.scalar(select(Contact.kipps_contact_id).join(
            Complaint, Complaint.contact_id == Contact.id,
        ).where(Complaint.id == job.complaint_id))
        return job.id, job.complaint_id, job.lease_token, contact_ref


def _prepare(db: Session, job_id: UUID, token: UUID, consent: Consent) -> Followup | None:
    job = db.get(OutboxJob, job_id, with_for_update=True)
    now = datetime.now(UTC)
    if job.status != "CLAIMED" or job.lease_token != token or job.lease_until <= now:
        return None
    case = db.get(Complaint, job.complaint_id)
    appointment = db.scalar(select(Appointment).where(
        Appointment.id == job.appointment_id, Appointment.complaint_id == case.id,
    ))
    handoff = db.scalar(select(Handoff.id).where(Handoff.complaint_id == case.id, Handoff.status != "RELEASED"))
    expected_case, expected_status = (
        ("BOOKED", "BOOKED") if job.kind == "REMIND" else ("AWAITING_CONFIRMATION", "COMPLETED")
    )
    if (handoff or case.workflow_revision != job.workflow_revision or case.state != expected_case
            or appointment is None or appointment.status != expected_status):
        _release(job, "CANCELLED", "obsolete_workflow")
        return None
    current_id = db.scalar(select(Appointment.id).where(
        Appointment.complaint_id == case.id, Appointment.status == expected_status,
    ).order_by(Appointment.completed_at.desc().nulls_last(), Appointment.id).limit(1))
    slot = db.get(Slot, appointment.slot_id)
    if current_id != appointment.id or (job.kind == "REMIND" and slot.starts_at <= now):
        _release(job, "CANCELLED", "obsolete_appointment")
        return None
    if consent.allowed is False:
        _release(job, "CANCELLED", "opted_out")
        return None
    if consent.allowed is not True or not consent.destination or not consent.language:
        _release(job, "RETRY", "contact_unavailable")
        return None
    job.status = "DISPATCHING"
    job.lease_until = now + LEASE
    job.attempts += 1
    return Followup(job.id, case.id, appointment.id, job.kind,
                    consent.destination, consent.language, slot.starts_at)


def run_once(
    engine: Engine, worker: str, lookup: Callable[[str], Consent], send: Callable[[Followup], DispatchResult],
) -> UUID | None:
    """Drive one customer follow-up. The adapter must bound each external call below the lease duration."""
    claim = _claim(engine, worker)
    if claim is None:
        return None
    job_id, case_id, token, contact_ref = claim
    try:
        consent = lookup(contact_ref)
    except Exception:
        consent = Consent(allowed=None)
    with dispatch_lock(engine, case_id) as connection:
        if connection is None:
            with Session(engine) as db, db.begin():
                job = db.get(OutboxJob, job_id, with_for_update=True)
                if job.status == "CLAIMED" and job.lease_token == token:
                    _release(job, "RETRY", "case_busy")
            return job_id
        with Session(connection) as db, db.begin():
            request = _prepare(db, job_id, token, consent)
        if request is None:
            return job_id
        try:
            result = send(request)
        except Exception:
            result = DispatchResult("UNKNOWN")
        with Session(connection) as db, db.begin():
            job = db.get(OutboxJob, job_id, with_for_update=True)
            if job.status != "DISPATCHING" or job.lease_token != token:
                return job_id
            status = result.status
            if status == "ACCEPTED" and result.provider_ref:
                job.provider_ref = result.provider_ref
            elif status == "RETRY" and job.attempts >= MAX_ATTEMPTS:
                status = "FAILED"
            elif status not in {"FAILED", "RETRY"}:
                status = "UNKNOWN"
            _release(job, status, None if status == "ACCEPTED" else f"dispatch_{status.lower()}")
        logger.info("followup_dispatch_result", extra={"job_id": str(job_id), "outcome": status})
    return job_id
