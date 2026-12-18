from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from backend.persistence.models import Complaint, Contact, OutboxJob, Vehicle
from backend.test_postgres import postgres, pytestmark


@pytest.mark.parametrize("scenario", [
    "success", "ambiguous", "mismatch", "stale", "newer_remote", "already_applied", "read_failure",
])
def test_crm_sync(postgres, scenario):
    from backend.worker.crm_sync import Projection, run_once

    contact_id, vehicle_id, case_id, job_id = [uuid4() for _ in range(4)]
    now = datetime.now(UTC)
    with Session(postgres) as db, db.begin():
        db.add(Contact(id=contact_id, kipps_contact_id='test-' + str(contact_id),
                       projection_generation=2 if scenario == 'stale' else 1))
        db.flush()
        db.add(Vehicle(id=vehicle_id, contact_id=contact_id, display_label='Synthetic'))
        db.flush()
        db.add(Complaint(id=case_id, contact_id=contact_id, vehicle_id=vehicle_id,
                         state='RECEIVED', description='Synthetic', summary='Synthetic', language='en'))
        db.flush()
        db.add(OutboxJob(id=job_id, complaint_id=case_id, kind='CRM_SYNC', workflow_revision=0,
                         projection_generation=1, due_at=now - timedelta(seconds=1)))

    expected = Projection(case_id, 'RECEIVED', 'Synthetic', 1)

    class Adapter:
        current = Projection(case_id, 'CLASSIFIED', 'Newer', 2) if scenario == 'newer_remote' else None
        writes = 0
        read_fails = scenario == "read_failure"

        def read(self, contact_ref):
            assert contact_ref == 'test-' + str(contact_id)
            if self.read_fails:
                raise TimeoutError
            return self.current

        def write(self, contact_ref, projection):
            assert contact_ref == 'test-' + str(contact_id)
            assert projection == expected
            assert run_once(postgres, self, complaint_id=case_id) is None
            self.writes += 1
            if scenario != 'mismatch':
                self.current = projection
            if scenario == 'ambiguous':
                raise TimeoutError

    adapter = Adapter()
    if scenario == "already_applied":
        adapter.current = expected
    assert run_once(postgres, adapter, complaint_id=case_id) == job_id
    assert run_once(postgres, adapter, complaint_id=case_id) is None
    with Session(postgres) as db, db.begin():
        job = db.get(OutboxJob, job_id)
        status = {
            "success": "DELIVERED", "ambiguous": "DELIVERED", "already_applied": "DELIVERED",
            "stale": "CANCELLED",
        }.get(scenario, "RETRY")
        assert job.status == status
        assert db.get(Contact, contact_id).projected_generation == int(status == 'DELIVERED')
        if scenario == "read_failure":
            assert job.last_error_code == "crm_read_failed"
            assert job.due_at > now
            job.due_at = now
    assert adapter.writes == int(scenario in {"success", "ambiguous", "mismatch"})
    if scenario == "read_failure":
        adapter.read_fails = False
        assert run_once(postgres, adapter, complaint_id=case_id) == job_id
        with Session(postgres) as db:
            job = db.get(OutboxJob, job_id)
            assert (job.status, job.attempts) == ("DELIVERED", 2)
            assert db.get(Contact, contact_id).projected_generation == 1
        assert adapter.writes == 1
