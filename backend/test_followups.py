from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.persistence.models import Appointment, Complaint, Contact, Handoff, OutboxJob, Slot, Vehicle
from backend.test_postgres import postgres, pytestmark


@pytest.mark.parametrize("kind, outcome, expected", [
    ("REMIND", "accepted", "ACCEPTED"),
    ("CONFIRM", "accepted", "ACCEPTED"),
    ("REMIND", "timeout", "UNKNOWN"),
    ("REMIND", "opt_out", "CANCELLED"),
    ("REMIND", "changed_revision", "CANCELLED"),
    ("REMIND", "expired_dispatch", "UNKNOWN"),
])
def test_followup_worker(postgres, kind, outcome, expected):
    from backend.worker.followups import Consent, DispatchResult, run_once

    now = datetime.now(UTC)
    ids = [uuid4() for _ in range(6)]
    contact_id, vehicle_id, case_id, slot_id, appointment_id, job_id = ids
    start = (now + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    case_state, appointment_status = (
        ("BOOKED", "BOOKED") if kind == "REMIND" else ("AWAITING_CONFIRMATION", "COMPLETED")
    )
    with Session(postgres) as db, db.begin():
        db.add(Contact(id=contact_id, kipps_contact_id=str(contact_id)))
        db.flush()
        db.add(Vehicle(id=vehicle_id, contact_id=contact_id, display_label="Synthetic"))
        db.flush()
        db.add(Complaint(id=case_id, contact_id=contact_id, vehicle_id=vehicle_id, state=case_state,
                         description="Synthetic", summary="Synthetic", language="en"))
        db.add(Slot(id=slot_id, service_resource=str(slot_id), starts_at=start,
                    ends_at=start + timedelta(minutes=30)))
        db.flush()
        db.add(Appointment(id=appointment_id, complaint_id=case_id, slot_id=slot_id,
                           status=appointment_status, completed_at=now if kind == "CONFIRM" else None))
        db.flush()
        db.add(OutboxJob(id=job_id, appointment_id=appointment_id, complaint_id=case_id,
                         kind=kind, workflow_revision=0, due_at=now - timedelta(days=2),
                         **({"status": "DISPATCHING", "attempts": 1, "lease_token": uuid4(),
                             "lease_until": now - timedelta(minutes=1)} if outcome == "expired_dispatch" else {})))

    calls = []

    def lookup(external_contact):
        assert external_contact == str(contact_id)
        if outcome == "changed_revision":
            from backend.persistence.case_lock import lock_command

            with Session(postgres) as db, db.begin():
                lock_command(db, case_id)
                db.get(Complaint, case_id).workflow_revision += 1
        return Consent(allowed=outcome != "opt_out", destination="+12025550199", language="en")

    def send(request):
        with Session(postgres) as db:
            assert db.get(OutboxJob, job_id).status == "DISPATCHING"
        assert (request.kind, request.appointment_id) == (kind, appointment_id)
        calls.append(request)
        if outcome == "timeout":
            raise TimeoutError
        return DispatchResult(status="ACCEPTED", provider_ref="synthetic-call")

    processed = run_once(postgres, "synthetic-worker", lookup, send)
    if outcome == "expired_dispatch":
        assert processed != job_id
    else:
        assert processed == job_id
    with Session(postgres) as db:
        job = db.get(OutboxJob, job_id)
        assert (job.status, job.attempts) == (expected, 0 if expected == "CANCELLED" else 1)
        assert job.provider_ref == ("synthetic-call" if outcome == "accepted" else None)
        assert job.lease_token is None
        handoff = db.scalar(select(Handoff).where(Handoff.complaint_id == case_id))
        if expected == "UNKNOWN":
            assert (handoff.status, handoff.reason, handoff.prior_state) == ("PENDING", "operational", case_state)
            assert db.get(Complaint, case_id).state == "ESCALATED"
        else:
            assert handoff is None
    assert len(calls) == (1 if outcome in {"accepted", "timeout"} else 0)
