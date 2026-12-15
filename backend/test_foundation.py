from uuid import UUID

from fastapi.testclient import TestClient

from backend.domain.rules import classify
from backend.main import app
from backend.persistence.fixtures import CONTACTS, VEHICLES


def test_classification_prioritizes_safety_and_uncertainty():
    assert classify("clear", True) == ("ESCALATED", "safety")
    assert classify("uncertain", False) == ("ESCALATED", "uncertainty")
    assert classify("clear", False) == ("CLASSIFIED", None)


def test_deployed_app_does_not_accept_fixture_principal():
    with TestClient(app) as client:
        response = client.post(
            "/v1/complaints",
            headers={"Authorization": "Bearer synthetic", "Idempotency-Key": "create"},
            json={"vehicle_id": str(VEHICLES[0]), "description": "Engine noise", "language": "en"},
        )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


def test_fixtures_have_two_distinct_owners():
    assert len(set(CONTACTS)) == len(set(VEHICLES)) == 2
    assert all(isinstance(value, UUID) for value in CONTACTS + VEHICLES)
