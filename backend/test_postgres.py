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

def test_staff_service_and_handoff(postgres, monkeypatch):
    from backend import local

    customer_token, second_token, staff_token = (uuid4().hex for _ in range(3))
    monkeypatch.setenv("AUTOCARE_LOCAL_TOKEN", customer_token)
    monkeypatch.setenv("AUTOCARE_LOCAL_SECOND_TOKEN", second_token)
    monkeypatch.setenv("AUTOCARE_LOCAL_STAFF_TOKEN", staff_token)
    customer, second, staff = [
        {"Authorization": f"Bearer {token}"} for token in (customer_token, second_token, staff_token)
    ]
    contacts = (uuid4(), uuid4())
    vehicles = (uuid4(), uuid4())
    monkeypatch.setattr(local, "CONTACTS", contacts)
    slot_id = uuid4()
    now = datetime.now(UTC)
    starts = (now + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    with Session(postgres) as db, db.begin():
        for contact, vehicle in zip(contacts, vehicles, strict=True):
            db.add(Contact(id=contact, kipps_contact_id=f"test-{contact}"))
            db.flush()
            db.add(Vehicle(id=vehicle, contact_id=contact, display_label="Synthetic staff test vehicle"))
        db.add(Slot(id=slot_id, service_resource=f"test-{slot_id}", starts_at=starts,
                    ends_at=starts + timedelta(minutes=30)))

    with TestClient(local.create_local_app(), client=("127.0.0.1", 50000)) as client:
        queue = "/v1/handoffs?status=PENDING"
        assert client.get(queue).status_code == 401
        assert client.get(queue, headers=customer).status_code == 403
        assert create(client, str(vehicles[0]), staff).status_code == 403
        case_id = create(client, str(vehicles[0]), customer).json()["id"]
        path = f"/v1/complaints/{case_id}"
        assert client.get(path, headers=staff).json()["state"] == "RECEIVED"
        assert client.get(path, headers=second).status_code == 404
        assert classify(client, case_id, customer).status_code == 200
        booked = command(client, path + "/book", customer, "book", {
            "slot_id": str(slot_id), "expected_version": 2,
        }).json()
        appointment = booked["appointment_id"]
        body = {"appointment_id": appointment, "expected_version": 3}
        assert command(client, path + "/check-in", customer, "in", body).status_code == 403
        assert command(client, path + "/complete-service", staff, "complete", {
            **body, "summary": "Synthetic repair",
        }).json()["code"] == "invalid_transition"
        assert command(client, path + "/check-in", staff, "in", {
            **body, "appointment_id": str(uuid4()),
        }).status_code == 404
        checked_in = command(client, path + "/check-in", staff, "in", body)
        assert checked_in.status_code == 200
        assert checked_in.json()["state"] == "IN_SERVICE"
        before_completion = datetime.now(UTC)
        completion = {**body, "expected_version": 4, "summary": "Synthetic repair"}
        assert command(client, path + "/complete-service", customer, "complete", completion).status_code == 403
        assert command(client, path + "/complete-service", staff, "complete", {
            **completion, "summary": " ",
        }).status_code == 422

        gate = Barrier(2)

        def complete(_):
            gate.wait(timeout=5)
            return command(client, path + "/complete-service", staff, "complete", completion)

        with ThreadPoolExecutor(max_workers=2) as pool:
            completed, replay = pool.map(complete, range(2))
        assert completed.status_code == replay.status_code == 200
        assert completed.json() == replay.json() == client.get(path, headers=staff).json()
        assert completed.json()["state"] == "AWAITING_CONFIRMATION"
        assert completed.json()["appointment_id"] == appointment
        assert command(client, path + "/complete-service", staff, "complete", {
            **completion, "summary": "Changed",
        }).json()["code"] == "key_reused"
        assert command(client, path + "/complete-service", staff, "new", completion).json()["code"] == "stale_version"

        escalated_id = create(client, str(vehicles[1]), second).json()["id"]
        assert classify(client, escalated_id, second, safety=True).status_code == 200
        handoff = next(item for item in client.get(queue, headers=staff).json()
                       if item["case"]["id"] == escalated_id)
        assert (handoff["language"], handoff["reason"], handoff["appointment"]) == ("en", "safety", None)
        ack_path = f"/v1/complaints/{escalated_id}/acknowledge"
        ack_body = {"expected_version": 2}
        assert command(client, ack_path, second, "ack", ack_body).status_code == 403
        assert command(client, ack_path, staff, "complete", ack_body).json()["code"] == "key_reused"
        ack = command(client, ack_path, staff, "ack", ack_body)
        assert ack.status_code == 200
        assert (ack.json()["state"], ack.json()["version"], ack.json()["workflow_revision"]) == ("ESCALATED", 3, 1)
        assert command(client, ack_path, staff, "ack", ack_body).json() == ack.json()
        assert command(client, ack_path, staff, "new-ack", {"expected_version": 3}).json()["code"] == "invalid_transition"
        assert all(item["case"]["id"] != escalated_id for item in client.get(queue, headers=staff).json())

    with Session(postgres) as db:
        case = db.get(Complaint, UUID(case_id))
        record = db.get(Appointment, UUID(appointment))
        jobs = db.scalars(select(OutboxJob).where(OutboxJob.appointment_id == record.id)).all()
        followup = next(job for job in jobs if job.kind == "CONFIRM")
        assert (case.summary, case.workflow_revision, record.status) == ("Synthetic repair", 3, "COMPLETED")
        assert before_completion <= record.completed_at == followup.due_at
        assert (followup.status, followup.workflow_revision) == ("READY", 3)
        assert sorted((job.kind, job.status) for job in jobs) == [("CONFIRM", "READY"), ("REMIND", "CANCELLED")]
        persisted = db.scalar(select(Handoff).where(Handoff.complaint_id == UUID(escalated_id)))
        assert (persisted.status, persisted.native_status) == ("ACKNOWLEDGED", "UNVERIFIED")
        assert persisted.advisor_ref and persisted.acknowledged_at

@pytest.mark.parametrize("outcome, state", [("resolved", "CLOSED"), ("persists", "ESCALATED")])
def test_replacement_booking_and_customer_resolution(postgres, outcome, state):
    client, [(vehicle, auth), (_, other_auth)] = client_and_vehicles(postgres, 2)
    slots = [uuid4() for _ in range(2)]
    start = (datetime.now(UTC) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    with Session(postgres) as db, db.begin():
        for slot in slots:
            db.add(Slot(id=slot, service_resource=str(slot), starts_at=start,
                        ends_at=start + timedelta(minutes=30)))
    with client:
        case_id = create(client, vehicle, auth).json()["id"]
        path = f"/v1/complaints/{case_id}"
        classify(client, case_id, auth)
        booked = command(client, path + "/book", auth, "book", {
            "slot_id": str(slots[0]), "expected_version": 2,
        }).json()
        old_id = booked["appointment_id"]
        move = {"appointment_id": old_id, "slot_id": str(slots[1]), "expected_version": 3}
        assert command(client, path + "/reschedule", other_auth, "move", move).status_code == 404
        assert command(client, path + "/reschedule", auth, "move", {
            **move, "slot_id": str(slots[0]),
        }).json()["code"] == "slot_taken"
        assert client.get(path, headers=auth).json() == booked
        moved = command(client, path + "/reschedule", auth, "move", move)
        assert moved.status_code == 200
        assert command(client, path + "/reschedule", auth, "move", move).json() == moved.json()
        replacement = UUID(moved.json()["appointment_id"])
        assert str(replacement) != old_id

        # Record accepted staff operations through the same domain entry point used by the API.
        from backend.api.schemas import CheckIn, CompleteService
        from backend.domain import staff

        with Session(postgres) as db:
            staff.execute(db, "synthetic", f"{case_id}-in", path + "/check-in",
                          CheckIn(appointment_id=replacement, expected_version=4), UUID(case_id))
            staff.execute(db, "synthetic", f"{case_id}-done", path + "/complete-service",
                          CompleteService(appointment_id=replacement, expected_version=5,
                                          summary="Synthetic repair"), UUID(case_id))
        resolution = {"appointment_id": str(replacement), "outcome": outcome, "expected_version": 6}
        assert command(client, path + "/resolution", auth, "resolution", {
            **resolution, "appointment_id": old_id,
        }).json()["code"] == "invalid_transition"
        result = command(client, path + "/resolution", auth, "resolution", resolution)
        assert result.status_code == 200 and result.json()["state"] == state
        assert command(client, path + "/resolution", auth, "resolution", resolution).json() == result.json()

    with Session(postgres) as db:
        assert db.get(Appointment, UUID(old_id)).status == "SUPERSEDED"
        assert db.get(Appointment, replacement).replaces_id == UUID(old_id)
        jobs = db.scalars(select(OutboxJob).where(
            OutboxJob.complaint_id == UUID(case_id), OutboxJob.kind.in_(["REMIND", "CONFIRM"]),
        )).all()
        assert len(jobs) == 3 and all(job.status == "CANCELLED" for job in jobs)
        events = db.scalars(select(CaseEvent).where(CaseEvent.complaint_id == UUID(case_id))
                            .order_by(CaseEvent.version)).all()
        handoff = db.scalar(select(Handoff).where(Handoff.complaint_id == UUID(case_id)))
        if outcome == "persists":
            assert [event.to_state for event in events[-2:]] == ["REOPENED", "ESCALATED"]
            assert (handoff.prior_state, handoff.reason) == ("REOPENED", "unresolved_post_service")
        else:
            assert events[-1].to_state == "CLOSED" and handoff is None

def test_advisor_reconcile_and_resume_after_customer_escalation(postgres):
    from backend.api.auth import Advisor

    client, [(vehicle, auth)] = client_and_vehicles(postgres, 1)
    binder = client.app.state.bind_principal
    advisor_auth = {"Authorization": "Bearer staff-demo"}
    stranger_auth = {"Authorization": "Bearer staff-other"}
    client.app.state.bind_principal = lambda request, token: (
        Advisor(ref=token) if token in {"staff-demo", "staff-other"} else binder(request, token)
    )
    with client:
        case_id = create(client, vehicle, auth).json()["id"]
        path = f"/v1/complaints/{case_id}"
        assert classify(client, case_id, auth).status_code == 200
        escalate = {"expected_version": 2, "reason": "customer_request", "context_summary": "Synthetic handoff"}
        assert command(client, path + "/escalate", auth, "escalate", escalate).json()["state"] == "ESCALATED"
        assert command(client, path + "/acknowledge", advisor_auth, "ack", {"expected_version": 3}).status_code == 200
        resume = {"expected_version": 4, "disposition": "Synthetic advisor handback",
                  "safety_cleared": True, "native_handback_confirmed": True}
        assert command(client, path + "/resume", advisor_auth, "resume", resume).json()["code"] == "invalid_transition"
        observation = {"expected_version": 4, "observed_status": "HANDED_BACK", "external_ref": "synthetic-ref"}
        reconcile = path + "/reconcile-handoff"
        assert command(client, reconcile, stranger_auth, "reconcile", observation).status_code == 403
        assert command(client, reconcile, advisor_auth, "reconcile", observation).json()["version"] == 5
        response = command(client, path + "/resume", advisor_auth, "resume", {**resume, "expected_version": 5})
        assert response.status_code == 200
        assert (response.json()["state"], response.json()["workflow_revision"]) == ("CLASSIFIED", 2)
        assert command(client, path + "/cancel", auth, "cancel", {
            "expected_version": 6, "reason": "Synthetic withdrawal",
        }).json()["state"] == "CANCELLED"

    with Session(postgres) as db:
        handoff = db.scalar(select(Handoff).where(Handoff.complaint_id == UUID(case_id)))
        assert (handoff.status, handoff.native_status, handoff.disposition) == (
            "RELEASED", "HANDED_BACK", resume["disposition"],
        )
