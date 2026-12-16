from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import service_timezone
from backend.domain.demo_auth import DemoAuth, PinFixture
from backend.main import create_app
from backend.persistence.models import Appointment, OutboxJob, Slot
from backend.test_demo_auth import auth_setup
from backend.test_postgres import client_and_vehicles, postgres, pytestmark


def test_voice_journey_requires_verified_confirmation_and_replays_booking(postgres):
    internal, [(vehicle, owner_headers), (other_vehicle, other_headers)] = client_and_vehicles(postgres, 2)
    contact = internal.app.state.bind_principal(None, owner_headers["Authorization"].split()[1])
    other_contact = internal.app.state.bind_principal(None, other_headers["Authorization"].split()[1])
    _, headers, credentials, _ = auth_setup()
    auth = DemoAuth(headers["Authorization"].split()[1], {
        credentials["customer_id"]: PinFixture.from_pin(contact, credentials["support_pin"]),
        "second-synthetic": PinFixture.from_pin(other_contact, credentials["support_pin"]),
    })
    slot_id = uuid4()
    start = (datetime.now(UTC) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    with Session(postgres) as db, db.begin():
        db.add(Slot(id=slot_id, service_resource=f"voice-{slot_id}", starts_at=start,
                    ends_at=start + timedelta(minutes=30)))

    app = create_app(demo_auth=auth, agent_only=True)
    with TestClient(app) as voice:
        def post(endpoint, body, status=200):
            response = voice.post(f"/agent/v1/{endpoint}", headers=headers, json=body)
            assert response.status_code == status, response.json().get("code") if response.is_error else None
            return response.json()

        session = {"session_token": post("authenticate", credentials)["session_token"]}
        context = post("context", session)
        assert context["vehicles"][0]["id"] == vehicle
        assert context["active_case"] is None

        arguments = {"vehicle_id": vehicle, "description": "Synthetic engine noise", "language": "en"}
        create = {**session, "action": "create", "arguments": arguments}
        post("prepare", {**create, "arguments": {**arguments, "vehicle_id": other_vehicle}}, 404)
        draft = post("prepare", create)
        assert post("prepare", create) == draft
        assert post("context", session)["active_case"] is None
        received = post("execute", {**session, "action_token": draft["action_token"]}, 201)
        assert received["state"] == "RECEIVED"

        draft = post("prepare", {
            **session, "action": "classify", "expected_version": received["version"],
            "arguments": {"complaint_id": received["id"], "category": "mechanical",
                          "safety_flag": False, "assessment": "clear"},
        })
        classified = post("execute", {**session, "action_token": draft["action_token"]})
        assert classified["state"] == "CLASSIFIED"
        slots = post("slots", {**session, "complaint_id": received["id"],
                               "date": start.astimezone(service_timezone()).date().isoformat()})
        assert str(slot_id) in {item["id"] for item in slots}
        proposal = post("prepare", {
            **session, "action": "book", "expected_version": classified["version"],
            "arguments": {"complaint_id": received["id"], "slot_id": str(slot_id)},
        })
        assert "Synthetic test vehicle" in proposal["summary"]
        execute = {**session, "action_token": proposal["action_token"]}
        foreign_session = post("authenticate", {**credentials, "customer_id": "second-synthetic"})
        post("execute", {**execute, "session_token": foreign_session["session_token"]}, 404)
        post("execute", {**execute, "confirmed": True}, 422)
        assert post("execute", execute, 403)["code"] == "confirmation_required"

        from backend.domain.proposals import Confirmation

        def verified_local_event(request, proposal):
            return Confirmation("synthetic-inbound-1", contact, proposal.id, proposal.action, datetime.now(UTC))

        app.state.verify_confirmation = verified_local_event
        booked = post("execute", execute)
        assert booked["state"] == "BOOKED"
        assert booked["appointment_id"]
        app.state.verify_confirmation = None
        assert post("execute", execute) == booked

    with Session(postgres) as db:
        case_id = UUID(received["id"])
        assert db.scalar(select(func.count()).select_from(Appointment).where(
            Appointment.complaint_id == case_id,
        )) == 1
        jobs = db.scalars(select(OutboxJob.kind).where(OutboxJob.complaint_id == case_id)).all()
        assert jobs.count("REMIND") == 1
        assert jobs.count("CRM_SYNC") == 3

def test_agent_gateway_routes(postgres, monkeypatch, tmp_path):
    import json

    from backend.agent_gateway import create_gateway

    _, headers, credentials, _ = auth_setup()
    fixture = PinFixture.from_pin(uuid4(), credentials["support_pin"])
    fixture_path = tmp_path / "voice-fixtures.json"
    fixture_path.write_text(json.dumps({
        credentials["customer_id"]: {
            "contact_id": str(fixture.contact_id), "salt": fixture.salt.hex(), "digest": fixture.digest.hex(),
        },
    }), encoding="utf-8")
    monkeypatch.setenv("AUTOCARE_DEMO_INTEGRATION_BEARER", headers["Authorization"].split()[1])
    monkeypatch.setenv("AUTOCARE_DEMO_PIN_FIXTURES", str(fixture_path))
    with TestClient(create_gateway(), follow_redirects=False) as voice:
        response = voice.post("/agent/v1/authenticate", headers=headers, json=credentials)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert voice.post("/agent/v1/authenticate", json=credentials).status_code == 401
        assert voice.post("/agent/v1/authenticate/", json=credentials).status_code == 404
        for path in ("/v1/handoffs", "/v1/complaints", "/health", "/docs", "/redoc", "/openapi.json"):
            assert voice.get(path, headers=headers).status_code == 404
            assert voice.post(path, headers=headers).status_code == 404
