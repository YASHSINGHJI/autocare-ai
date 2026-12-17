"""Exercise the CRM worker and Kipps projection adapter together on a disposable DB."""
import os
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest


@pytest.mark.skipif(os.getenv("AUTOCARE_RUN_POSTGRES_TESTS") != "1", reason="requires disposable PostgreSQL")
def test_applied_patch_survives_lost_readback():
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from backend.config import local_database_url
    from backend.persistence.database import make_engine
    from backend.persistence.models import Complaint, Contact, OutboxJob
    from backend.test_postgres import client_and_vehicles, create
    from backend.worker.crm_sync import Projection, run_once
    from integrations.kipps.projection import ContactsProjection

    engine = make_engine(local_database_url())
    try:
        client, [(vehicle, auth)] = client_and_vehicles(engine, 1)
        with client:
            response = create(client, vehicle, auth)
            assert response.status_code == 201
            case_id = UUID(response.json()["id"])

        ref = str(uuid4())
        with Session(engine) as db, db.begin():
            case = db.get(Complaint, case_id)
            db.get(Contact, case.contact_id).kipps_contact_id = ref
            summary = case.summary
            job_id = db.scalars(select(OutboxJob.id).where(
                OutboxJob.complaint_id == case_id, OutboxJob.kind == "CRM_SYNC"
            )).one()

        fields = {"unrelated": "keep"}
        provider = Mock()
        def update(contact_ref, payload):
            assert contact_ref == ref
            fields.update(payload["custom_fields"])

        def read(contact_ref):
            assert contact_ref == ref
            if provider.get_contact.call_count == 3:
                raise TimeoutError("first post-write readback unavailable")
            return {"id": ref, "custom_fields": fields.copy()}

        provider.get_contact.side_effect = read
        provider.update_contact.side_effect = update
        adapter = ContactsProjection(provider, Projection, ("case", "stage", "summary", "generation"))
        assert run_once(engine, adapter, complaint_id=case_id) == job_id
        assert run_once(engine, adapter, complaint_id=case_id) is None
        with Session(engine) as db, db.begin():
            job = db.get(OutboxJob, job_id)
            assert (job.status, job.attempts, job.last_error_code) == ("RETRY", 1, "crm_readback_failed")
            assert job.due_at > datetime.now(UTC)
            job.due_at = datetime.now(UTC)

        assert run_once(engine, adapter, complaint_id=case_id) == job_id
        assert run_once(engine, adapter, complaint_id=case_id) is None
        with Session(engine) as db:
            job = db.get(OutboxJob, job_id)
            assert (job.status, job.attempts) == ("DELIVERED", 2)
            assert db.get(Contact, db.get(Complaint, case_id).contact_id).projected_generation == 1
        assert fields == {"unrelated": "keep", "case": str(case_id), "stage": "RECEIVED",
                          "summary": summary, "generation": "1"}
        provider.update_contact.assert_called_once()
    finally:
        engine.dispose()
