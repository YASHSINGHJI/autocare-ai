import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import local_database_url, service_timezone
from backend.main import create_app
from backend.persistence.database import make_engine
from backend.persistence.models import Appointment, CaseEvent, Complaint, Contact, Handoff, OutboxJob, Slot, Vehicle

pytestmark = pytest.mark.skipif(
    os.getenv("AUTOCARE_RUN_POSTGRES_TESTS") != "1",
    reason="Set AUTOCARE_RUN_POSTGRES_TESTS=1 on the disposable local database.",
)


@pytest.fixture
def postgres():
    engine = make_engine(local_database_url())
    try:
        yield engine
    finally:
        engine.dispose()


def client_and_vehicles(engine, count):
    bindings = {}
    vehicles = []
    with Session(engine) as db, db.begin():
        for _ in range(count):
            contact_id, vehicle_id, token = uuid4(), uuid4(), uuid4().hex
            db.add(Contact(id=contact_id, kipps_contact_id=f"test-{contact_id}"))
            db.flush()
            db.add(Vehicle(id=vehicle_id, contact_id=contact_id, display_label="Synthetic test vehicle"))
            bindings[token] = contact_id
            vehicles.append((str(vehicle_id), {"Authorization": f"Bearer {token}"}))
    return TestClient(create_app(lambda request, token: bindings.get(token))), vehicles


def command(client, path, auth, key, body):
    return client.post(path, headers={**auth, "Idempotency-Key": key}, json=body)


def create(client, vehicle, auth, key="create"):
    return command(client, "/v1/complaints", auth, key, {
        "vehicle_id": vehicle, "description": "Synthetic engine noise", "language": "en",
    })


def classify(client, case_id, auth, *, safety=False):
    return command(client, f"/v1/complaints/{case_id}/classify", auth, "classify", {
        "category": "mechanical", "safety_flag": safety, "assessment": "clear", "expected_version": 1,
    })


def test_creation_replay_ownership_and_safety_handoff(postgres):
    client, [(vehicle, auth), (foreign, other_auth)] = client_and_vehicles(postgres, 2)
    with client:
        assert client.get("/health").json() == {"status": "ok", "database": "ok"}
        assert create(client, foreign, auth).status_code == 404
        created = create(client, vehicle, auth)
        assert created.status_code == 201
        case_id = created.json()["id"]
        assert create(client, vehicle, auth).json() == created.json()
        assert client.get(f"/v1/complaints/{case_id}", headers=other_auth).status_code == 404
        assert create(client, vehicle, auth, "different-key").json()["code"] == "active_case_exists"
        changed = command(client, "/v1/complaints", auth, "create", {
            "vehicle_id": vehicle, "description": "Different observation", "language": "en",
        })
        assert changed.status_code == 409 and changed.json()["code"] == "key_reused"
        escalated = classify(client, case_id, auth, safety=True)
        assert escalated.status_code == 200 and escalated.json()["state"] == "ESCALATED"
        assert classify(client, case_id, auth, safety=True).json() == escalated.json()
    with Session(postgres) as db:
        handoff = db.scalar(select(Handoff).where(Handoff.complaint_id == UUID(case_id)))
        assert (handoff.reason, handoff.status, handoff.prior_state) == ("safety", "PENDING", "RECEIVED")
        assert db.scalar(select(func.count()).select_from(CaseEvent).where(
            CaseEvent.complaint_id == UUID(case_id)
        )) == 2


def test_concurrent_booking_commits_one_appointment_and_one_reminder(postgres):
    client, vehicles = client_and_vehicles(postgres, 2)
    slot_id = uuid4()
    starts_at = (datetime.now(UTC) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    day = starts_at.astimezone(service_timezone()).date().isoformat()
    with Session(postgres) as db, db.begin():
        db.add(Slot(id=slot_id, service_resource=f"test-{slot_id}", starts_at=starts_at,
                    ends_at=starts_at + timedelta(minutes=30)))

    with client:
        contenders = []
        for vehicle, auth in vehicles:
            created = create(client, vehicle, auth)
            assert created.status_code == 201
            case_id = created.json()["id"]
            stale = command(client, f"/v1/complaints/{case_id}/classify", auth, "classify", {
                "category": "mechanical", "safety_flag": False, "assessment": "clear", "expected_version": 2,
            })
            assert stale.status_code == 409 and stale.json()["code"] == "stale_version"
            assert classify(client, case_id, auth).json()["state"] == "CLASSIFIED"
            available = client.get("/v1/slots", headers=auth, params={"complaint_id": case_id, "date": day})
            assert available.status_code == 200
            assert str(slot_id) in {slot["id"] for slot in available.json()}
            contenders.append((case_id, auth))

        gate = Barrier(2)
        payload = {"slot_id": str(slot_id), "expected_version": 2}

        def book(contender):
            case_id, auth = contender
            gate.wait(timeout=5)
            return command(client, f"/v1/complaints/{case_id}/book", auth, "book", payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(book, contenders))
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner = next(i for i, response in enumerate(responses) if response.status_code == 200)
        loser = 1 - winner
        assert responses[loser].json()["code"] == "slot_taken"
        case_id, auth = contenders[winner]
        booked = responses[winner].json()
        assert (booked["state"], booked["version"], booked["workflow_revision"]) == ("BOOKED", 3, 1)
        assert command(client, f"/v1/complaints/{case_id}/book", auth, "book", payload).json() == booked

    with Session(postgres) as db:
        appointments = db.scalars(select(Appointment).where(Appointment.slot_id == slot_id)).all()
        assert [str(appointment.id) for appointment in appointments] == [booked["appointment_id"]]
        assert db.scalar(select(func.count()).select_from(OutboxJob).where(
            OutboxJob.appointment_id == appointments[0].id, OutboxJob.kind == "REMIND"
        )) == 1
        losing_case = db.get(Complaint, UUID(contenders[loser][0]))
        assert (losing_case.state, losing_case.version, losing_case.workflow_revision) == ("CLASSIFIED", 2, 0)
        assert db.scalar(select(func.count()).select_from(CaseEvent).where(
            CaseEvent.complaint_id == losing_case.id
        )) == 2
