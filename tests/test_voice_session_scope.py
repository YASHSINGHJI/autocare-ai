"""Run against the demo PIN backend with AUTOCARE_RUN_POSTGRES_TESTS=1."""
import os
from secrets import token_hex
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("AUTOCARE_RUN_POSTGRES_TESTS") != "1", reason="requires disposable PostgreSQL"
)


def test_two_demo_sessions(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session
    from backend.config import local_database_url
    from backend.domain import demo_auth
    from backend.main import create_app
    from backend.persistence.database import make_engine
    from backend.persistence.models import Contact, Vehicle

    clock = [1000]
    monkeypatch.setattr(demo_auth, "monotonic", lambda: clock[0])
    fixtures, pins, vehicles = {}, {}, {}
    engine = make_engine(local_database_url())
    try:
        with Session(engine) as db, db.begin():
            for name in ("synthetic-A", "synthetic-B"):
                contact, vehicle = uuid4(), uuid4()
                pins[name] = token_hex(8)
                fixtures[name] = demo_auth.PinFixture.from_pin(contact, pins[name])
                vehicles[name] = str(vehicle)
                db.add(Contact(id=contact, kipps_contact_id=str(contact)))
                db.flush()
                db.add(Vehicle(id=vehicle, contact_id=contact, display_label="QA vehicle"))
    finally:
        engine.dispose()

    bearer = token_hex(32)
    headers = {"Authorization": "Bearer " + bearer}
    auth = demo_auth.DemoAuth(bearer, fixtures)
    with TestClient(create_app(demo_auth=auth)) as client:
        def login(name, pin):
            return client.post("/agent/v1/authenticate", headers=headers,
                               json={"customer_id": name, "support_pin": pin})

        def context(session):
            return client.post("/agent/v1/context", headers=headers, json=session)

        assert context({}).status_code == 401
        sessions = {}
        for name, pin in pins.items():
            issued = login(name, pin)
            assert issued.status_code == 200
            sessions[name] = {"session_token": issued.json()["session_token"]}
        assert sessions["synthetic-A"] != sessions["synthetic-B"]
        for name, session in sessions.items():
            response = context(session)
            assert response.status_code == 200
            assert [vehicle["id"] for vehicle in response.json()["vehicles"]] == [vehicles[name]]
            assert client.post("/agent/v1/context", json=session).status_code == 401

        for _ in range(5):
            assert login("synthetic-A", pins["synthetic-B"]).status_code == 401
        assert login("synthetic-A", pins["synthetic-A"]).status_code == 429
        assert login("synthetic-B", pins["synthetic-B"]).status_code == 200
        clock[0] += 599
        assert context(sessions["synthetic-A"]).status_code == 200
        clock[0] += 1
        assert context(sessions["synthetic-A"]).status_code == 401
