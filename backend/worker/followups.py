import argparse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib import import_module
import logging
from time import sleep
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.api.schemas import EscalateComplaint
from backend.config import database_url
from backend.domain import complaints
from backend.persistence.case_lock import dispatch_lock
from backend.persistence.database import make_engine
from backend.persistence.models import Appointment, Complaint, Contact, Handoff, OutboxJob, Slot

LEASE = timedelta(seconds=60)
RETRY_DELAY = timedelta(minutes=1)
POLL_SECONDS = 2
CASE_STATES = {"REMIND": "BOOKED", "CONFIRM": "AWAITING_CONFIRMATION"}
KINDS = tuple(CASE_STATES)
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


class FollowupAdapter(Protocol):
    """Bound external calls below the worker lease duration."""

    def lookup(self, contact_ref: str) -> Consent:
        """Fetch current consent, E.164 destination, and language for a contact."""

    def send(self, request: Followup) -> DispatchResult:
        """Trigger the configured reminder or confirmation workflow."""


def _release(job: OutboxJob, status: str, error: str | None = None) -> None:
    job.status = status
    job.last_error_code = error
    job.lease_token = job.lease_owner = job.lease_until = None
    if status == "RETRY":
        job.due_at = datetime.now(UTC) + RETRY_DELAY


def _claim(engine: Engine, worker: str) -> tuple[UUID, UUID, UUID, str] | None:
    now = datetime.now(UTC)
    with Session(engine) as db, db.begin():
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
    expected_status = "BOOKED" if job.kind == "REMIND" else "COMPLETED"
    if (handoff or case.workflow_revision != job.workflow_revision or case.state != CASE_STATES[job.kind]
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


def _lock_case(db: Session, case_id: UUID) -> tuple[Contact, Complaint]:
    contact_id = db.scalar(select(Complaint.contact_id).where(Complaint.id == case_id))
    contact = db.get(Contact, contact_id, with_for_update=True)
    case = db.get(Complaint, case_id, with_for_update=True)
    return contact, case


def _refer_failure(db: Session, job: OutboxJob, contact: Contact, case: Complaint) -> None:
    if case.workflow_revision != job.workflow_revision or case.state != CASE_STATES[job.kind]:
        return
    now = datetime.now(UTC)
    old_state = case.state
    command = EscalateComplaint(
        expected_version=case.version, reason="operational",
        context_summary="Follow-up call requires provider reconciliation or advisor contact.",
    )
    complaints.escalate_case(db, case, command, now)
    case.version += 1
    complaints.record_change(
        db, contact, case, "worker:followup", str(job.id),
        complaints.request_hash("/worker/followup-failure", command),
        200, "escalate", old_state, now, command.reason,
    )


def _recover_expired(engine: Engine) -> None:
    with Session(engine) as db:
        expired = db.execute(select(OutboxJob.id, OutboxJob.complaint_id).where(
            OutboxJob.kind.in_(KINDS), OutboxJob.status == "DISPATCHING",
            OutboxJob.lease_until <= datetime.now(UTC),
        ).order_by(OutboxJob.lease_until, OutboxJob.id).limit(20)).all()
    for job_id, case_id in expired:
        with dispatch_lock(engine, case_id) as connection:
            if connection is None:
                continue
            with Session(connection) as db, db.begin():
                contact, case = _lock_case(db, case_id)
                job = db.get(OutboxJob, job_id, with_for_update=True)
                if job.status != "DISPATCHING" or job.lease_until > datetime.now(UTC):
                    continue
                _release(job, "UNKNOWN", "dispatch_lease_expired")
                _refer_failure(db, job, contact, case)
            logger.warning("followup_dispatch_expired", extra={"job_id": str(job_id)})


def run_once(
    engine: Engine, worker: str, lookup: Callable[[str], Consent], send: Callable[[Followup], DispatchResult],
) -> UUID | None:
    """Drive one customer follow-up. The adapter must bound each external call below the lease duration."""
    _recover_expired(engine)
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
            contact, case = _lock_case(db, case_id)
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
            if status in {"UNKNOWN", "FAILED"}:
                _refer_failure(db, job, contact, case)
        logger.info("followup_dispatch_result", extra={"job_id": str(job_id), "outcome": status})
    return job_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Process due REMIND and CONFIRM outbox jobs.")
    parser.add_argument("--adapter", required=True, metavar="MODULE:FACTORY")
    parser.add_argument("--worker", default=f"followup-worker-{uuid4().hex[:8]}")
    parser.add_argument("--drain", action="store_true", help="Exit when no matching jobs are due.")
    args = parser.parse_args()
    module, separator, name = args.adapter.partition(":")
    if not (module and separator and name):
        parser.error("--adapter must be MODULE:FACTORY")
    url = database_url()
    if url is None:
        parser.error("DATABASE_URL must point to the existing PostgreSQL database")

    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s job_id=%(job_id)s outcome=%(outcome)s",
        defaults={"job_id": "-", "outcome": "-"},
    ))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    adapter: FollowupAdapter = getattr(import_module(module), name)()
    engine = make_engine(url)
    try:
        while True:
            if run_once(engine, args.worker, adapter.lookup, adapter.send) is None:
                if args.drain:
                    break
                sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
