"""Exercise the follow-up worker and Kipps follow-up adapter on disposable PostgreSQL."""
from datetime import UTC, datetime, timedelta
import os
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest


@pytest.mark.skipif(os.getenv("AUTOCARE_RUN_POSTGRES_TESTS") != "1", reason="requires disposable PostgreSQL")
@pytest.mark.parametrize("kind, trigger_response, expected_status, expected_escalated", [
    ("REMIND", (202, b'{"execution_id":"kipps-exec-1"}'), "ACCEPTED", False),
    ("CONFIRM", (200, b'{"id":"kipps-exec-2"}'), "ACCEPTED", False),
    ("REMIND", (500, b"upstream error"), "UNKNOWN", True),
])
def test_followup_worker_with_kipps_adapter(kind, trigger_response, expected_status, expected_escalated):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from backend.config import local_database_url
    from backend.persistence.database import make_engine
    from backend.persistence.models import Appointment, Complaint, Contact, Handoff, OutboxJob, Slot, Vehicle
    from backend.worker.followups import Consent, DispatchResult, run_once
    from integrations.kipps.followups import KippsFollowupAdapter

    engine = make_engine(local_database_url())
    try:
        now = datetime.now(UTC)
        contact_id, vehicle_id, case_id, slot_id, appointment_id, job_id = [uuid4() for _ in range(6)]
        kipps_ref = str(uuid4())
        start = (now + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        case_state, appointment_status = (
            ("BOOKED", "BOOKED") if kind == "REMIND" else ("AWAITING_CONFIRMATION", "COMPLETED")
        )
        with Session(engine) as db, db.begin():
            db.add(Contact(id=contact_id, kipps_contact_id=kipps_ref))
            db.flush()
            db.add(Vehicle(id=vehicle_id, contact_id=contact_id, display_label="Synthetic"))
            db.flush()
            db.add(Complaint(
                id=case_id, contact_id=contact_id, vehicle_id=vehicle_id, state=case_state,
                description="Synthetic", summary="Synthetic", language="en",
            ))
            db.add(Slot(
                id=slot_id, service_resource=str(slot_id), starts_at=start, ends_at=start + timedelta(minutes=30),
            ))
            db.flush()
            db.add(Appointment(
                id=appointment_id, complaint_id=case_id, slot_id=slot_id,
                status=appointment_status, completed_at=now if kind == "CONFIRM" else None,
            ))
            db.flush()
            db.add(OutboxJob(
                id=job_id, appointment_id=appointment_id, complaint_id=case_id,
                kind=kind, workflow_revision=0, due_at=now - timedelta(minutes=5),
            ))

        client = Mock()
        client.get_contact.return_value = {
            "id": kipps_ref,
            "phone_number": "+919876543210",
            "custom_fields": {"whatsapp_consent": "true", "preferred_language": "en"},
        }
        adapter = KippsFollowupAdapter(
            client,
            {
                "REMIND": "https://backend.kipps.ai/campaign/webhook/c1/remind/inbound/",
                "CONFIRM": "https://backend.kipps.ai/campaign/webhook/c1/confirm/inbound/",
            },
            consent_type=Consent,
            result_type=DispatchResult,
            api_key="synthetic-key",
        )

        with patch.object(adapter, "_post_trigger", return_value=trigger_response) as post_mock:
            assert run_once(engine, "synthetic-followup-worker", adapter.lookup, adapter.send) == job_id
            post_mock.assert_called_once()

        with Session(engine) as db:
            job = db.get(OutboxJob, job_id)
            assert job.status == expected_status
            assert job.attempts == 1
            handoff = db.scalar(select(Handoff).where(Handoff.complaint_id == case_id))
            if expected_escalated:
                assert handoff is not None and handoff.status == "PENDING"
                assert db.get(Complaint, case_id).state == "ESCALATED"
            else:
                assert handoff is None
    finally:
        engine.dispose()
