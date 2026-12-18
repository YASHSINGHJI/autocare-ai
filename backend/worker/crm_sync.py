"""Publish the current complaint projection through an existing-contact adapter."""

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib import import_module
import logging
import random
from time import sleep
from typing import Protocol
from uuid import UUID

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from backend.config import database_url
from backend.persistence.database import make_engine
from backend.persistence.models import ACTIVE_CASE, Complaint, Contact, OutboxJob

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5
POLL_SECONDS = 2


@dataclass(frozen=True)
class Projection:
    case_id: UUID
    stage: str
    summary: str
    generation: int


class ProjectionAdapter(Protocol):
    """Use bounded provider calls. Only update a verified existing contact."""

    def read(self, contact_ref: str) -> Projection | None:
        """Return None only for an existing contact with no projection."""

    def write(self, contact_ref: str, projection: Projection) -> None:
        """Patch the projection fields on the mapped contact."""


def _publish(adapter: ProjectionAdapter, contact_ref: str, desired: Projection) -> str | None:
    try:
        current = adapter.read(contact_ref)
    except Exception:
        return "crm_read_failed"
    if current == desired:
        return None
    if current is not None and current.generation > desired.generation:
        return "crm_newer_remote_generation"

    try:
        adapter.write(contact_ref, desired)
    except Exception:
        # The provider may have applied the patch before reporting a failure.
        pass
    try:
        return None if adapter.read(contact_ref) == desired else "crm_readback_mismatch"
    except Exception:
        return "crm_readback_failed"


def _process(db: Session, job: OutboxJob, contact: Contact, adapter: ProjectionAdapter) -> None:
    generation = contact.projection_generation
    if job.projection_generation < generation:
        job.status = "CANCELLED"
        job.last_error_code = "crm_obsolete_generation"
        return

    case = db.scalar(select(Complaint).where(Complaint.contact_id == contact.id).order_by(
        text(f"({ACTIVE_CASE}) DESC"), Complaint.updated_at.desc(), Complaint.id.desc(),
    ).limit(1))
    job.attempts += 1
    error = "crm_invalid_generation"
    if job.projection_generation == generation:
        projection = Projection(case.id, case.state, case.summary, generation)
        error = _publish(adapter, contact.kipps_contact_id, projection)

    job.last_error_code = error
    if error is None:
        contact.projected_generation = generation
        job.status = "DELIVERED"
    elif job.attempts >= MAX_ATTEMPTS:
        job.status = "FAILED"
    else:
        job.status = "RETRY"
        delay = 30 * 2 ** (job.attempts - 1) + random.uniform(0, 10)
        job.due_at = datetime.now(UTC) + timedelta(seconds=delay)


def run_once(
    engine: Engine, adapter: ProjectionAdapter, *, complaint_id: UUID | None = None,
) -> UUID | None:
    """Process one due CRM job and commit its verified result."""
    now = datetime.now(UTC)
    ready = OutboxJob.status.in_(("READY", "RETRY")) & (OutboxJob.due_at <= now)
    candidate = (
        select(OutboxJob.id, Contact.id)
        .join(Complaint, Complaint.id == OutboxJob.complaint_id)
        .join(Contact, Contact.id == Complaint.contact_id)
        .where(OutboxJob.kind == "CRM_SYNC", ready)
        .order_by(OutboxJob.due_at, OutboxJob.id)
        .limit(1)
        .with_for_update(of=Contact, skip_locked=True)
    )
    if complaint_id is not None:
        candidate = candidate.where(OutboxJob.complaint_id == complaint_id)

    # Case commands also lock Contact before changing its generation. Keep that
    # lock until readback so concurrent workers or commands cannot overtake a patch.
    with Session(engine) as db, db.begin():
        selected = db.execute(candidate).one_or_none()
        if selected is None:
            return None
        job_id, contact_id = selected
        job = db.scalar(select(OutboxJob).where(OutboxJob.id == job_id, ready).with_for_update())
        if job is None:
            return None
        contact = db.get(Contact, contact_id)
        _process(db, job, contact, adapter)
        status, error = job.status, job.last_error_code

    logger.info("crm_sync_result", extra={"job_id": str(job_id), "outcome": status, "error_code": error})
    return job_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Process due CRM_SYNC outbox jobs.")
    parser.add_argument("--adapter", required=True, metavar="MODULE:FACTORY")
    parser.add_argument("--complaint-id", type=UUID)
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
        "%(asctime)s %(levelname)s %(message)s job_id=%(job_id)s outcome=%(outcome)s error=%(error_code)s",
        defaults={"job_id": "-", "outcome": "-", "error_code": "-"},
    ))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    adapter = getattr(import_module(module), name)()
    engine = make_engine(url)
    try:
        while True:
            if run_once(engine, adapter, complaint_id=args.complaint_id) is None:
                if args.drain:
                    break
                sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
