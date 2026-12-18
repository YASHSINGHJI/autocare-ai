from datetime import UTC, datetime
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.domain.demo_auth import DemoAuth, PinFixture
from backend.main import create_app
from backend.persistence.models import Complaint
from backend.test_demo_auth import auth_setup
from backend.test_postgres import client_and_vehicles, create, postgres, pytestmark


def test_voice_session_scopes_vehicle_context_and_slots(postgres):
    internal, [(vehicle, owner_headers), (other_vehicle, other_headers)] = client_and_vehicles(postgres, 2)
    contact_id = internal.app.state.bind_principal(None, owner_headers["Authorization"].split()[1])
    _, headers, body, wrong_pin = auth_setup()
    auth = DemoAuth(headers["Authorization"].split()[1], {
        body["customer_id"]: PinFixture.from_pin(contact_id, body["support_pin"]),
    })
    with internal, TestClient(create_app(demo_auth=auth)) as voice:
        count = select(func.count()).select_from(Complaint)
        with Session(postgres) as db:
            before = db.scalar(count)
        assert voice.post("/agent/v1/authenticate", headers=headers, json={
            **body, "support_pin": wrong_pin,
        }).status_code == 401
        with Session(postgres) as db:
            assert db.scalar(count) == before

        mine = create(internal, vehicle, owner_headers).json()
        foreign = create(internal, other_vehicle, other_headers).json()
        response = voice.post("/agent/v1/authenticate", headers=headers, json=body)
        assert response.status_code == 200
        session = {"session_token": response.json()["session_token"]}

        response = voice.post("/agent/v1/context", headers=headers, json=session)
        assert response.json() == {
            "vehicles": [{"id": str(UUID(vehicle)), "display_label": "Synthetic test vehicle"}],
            "active_case": mine,
        }
        slots = {"date": datetime.now(UTC).date().isoformat(), **session}
        assert voice.post("/agent/v1/slots", headers=headers, json={
            **slots, "complaint_id": foreign["id"],
        }).status_code == 404
        assert voice.post("/agent/v1/slots", headers=headers, json={
            **slots, "complaint_id": mine["id"],
        }).json() == []
