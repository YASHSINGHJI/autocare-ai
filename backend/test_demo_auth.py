from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.domain.demo_auth import DemoAuth, PinFixture
from backend.main import create_app


def auth_setup():
    customer_id, contact_id, secret = "synthetic-test", uuid4(), token_hex(32)
    pin, wrong_pin = token_hex(8), token_hex(8)
    auth = DemoAuth(secret, {customer_id: PinFixture.from_pin(contact_id, pin)})
    headers = {"Authorization": f"Bearer {secret}"}
    return auth, headers, {"customer_id": customer_id, "support_pin": pin}, wrong_pin


def test_authentication_needs_bearer_and_session_without_database(monkeypatch, caplog):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    auth, headers, body, wrong_pin = auth_setup()
    with TestClient(create_app(demo_auth=auth)) as client:
        path = "/agent/v1/authenticate"
        assert client.post(path, json=body).status_code == 401
        wrong = client.post(path, headers=headers, json={**body, "support_pin": wrong_pin})
        unknown = client.post(path, headers=headers, json={**body, "customer_id": "unknown"})
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"
        assert wrong.json()["message"] == unknown.json()["message"]
        assert client.post("/agent/v1/context", headers=headers, json={}).status_code == 401

        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        expiry = datetime.fromisoformat(response.json()["expires_at"])
        assert timedelta(minutes=9) < expiry - datetime.now(UTC) <= timedelta(minutes=10)
        session = {"session_token": response.json()["session_token"]}
        assert client.post("/agent/v1/context", json=session).status_code == 401
        assert client.post("/agent/v1/context", headers=headers, json=session).status_code == 503

    for secret in (body["support_pin"], wrong_pin, headers["Authorization"], session["session_token"]):
        assert secret not in caplog.text


def test_attempt_limits_under_concurrency_and_expiration(monkeypatch):
    import backend.domain.demo_auth as module

    now = 1000
    monkeypatch.setattr(module, "monotonic", lambda: now)
    auth, headers, body, wrong_pin = auth_setup()
    with TestClient(create_app(demo_auth=auth)) as client:
        path = "/agent/v1/authenticate"
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(
                lambda _: client.post(path, headers=headers, json={**body, "support_pin": wrong_pin}).status_code,
                range(8),
            ))
        assert sorted(results) == [401] * 5 + [429] * 3
        for index in range(22):
            unknown = {"customer_id": f"unknown-{index}", "support_pin": wrong_pin}
            assert client.post(path, headers=headers, json=unknown).status_code == 401
        assert client.post(path, headers=headers, json=body).status_code == 429

        now += 900
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 200
        now += 600
        response = client.post("/agent/v1/context", headers=headers, json={
            "session_token": response.json()["session_token"],
        })
        assert response.status_code == 401
