import json
import logging
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.test_demo_auth import auth_setup


@pytest.mark.parametrize(
    ("changes", "path", "error_type"),
    [
        ({"arguments": "{}"}, "body.arguments", "dict_type"),
        ({"expected_version": "1"}, "body.expected_version", "int_type"),
        ({"arguments": {"slot_id": "synthetic-private-value"}}, "body.arguments.complaint_id", "missing"),
        ({"slot_id": "synthetic-private-value"}, "body.<unknown>", "extra_forbidden"),
        ({"synthetic-private-key": "synthetic-private-value"}, "body.<unknown>", "extra_forbidden"),
        ({"action": "create", "expected_version": 1}, "body.expected_version", "unexpected"),
        ({"expected_version": None}, "body.expected_version", "int_type"),
        (
            {"arguments": {"complaint_id": str(uuid4()), "slot_id": str(uuid4()), "expected_version": 1}},
            "body.arguments.expected_version",
            "unexpected",
        ),
        (
            {"arguments": {"complaint_id": str(uuid4()), "slot_id": "synthetic-private-value"}},
            "body.arguments.slot_id",
            "uuid_parsing",
        ),
    ],
)
def test_prepare_validation_logs_safe_field_and_type(monkeypatch, caplog, changes, path, error_type):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("backend.api.demo_voice.open_session", MagicMock())
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    auth, headers, credentials, _ = auth_setup()
    with TestClient(create_app(demo_auth=auth, agent_only=True)) as client:
        login = client.post("/agent/v1/authenticate", headers=headers, json=credentials)
        session_token = login.json()["session_token"]
        response = client.post("/agent/v1/prepare", headers=headers, json={
            "session_token": session_token,
            "action": "book",
            "expected_version": 1,
            "arguments": {"complaint_id": str(uuid4()), "slot_id": str(uuid4())},
            **changes,
        })

    assert response.status_code == 422
    request_id = response.headers["X-Request-ID"]
    assert set(response.json()) == {"code", "message", "request_id"}
    assert response.json()["code"] == "invalid_request"
    assert response.json()["request_id"] == request_id

    events = [json.loads(record.getMessage()) for record in caplog.records if record.name == "uvicorn.error"]
    diagnostics = [event for event in events if event["event"] == "request_validation_failed"]
    assert diagnostics == [{
        "event": "request_validation_failed",
        "request_id": request_id,
        "route": "/agent/v1/prepare",
        "issues": [{"path": path, "type": error_type}],
    }]
    for secret in (session_token, headers["Authorization"], credentials["support_pin"],
                   "synthetic-private-key", "synthetic-private-value"):
        assert secret not in caplog.text
        assert secret not in response.text
