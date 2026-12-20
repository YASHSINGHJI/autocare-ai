import os
from secrets import compare_digest

from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware

from backend.agent_gateway import _demo_voice_confirmation
from backend.api.auth import Advisor
from backend.config import local_database_url
from backend.main import create_app
from backend.persistence.fixtures import CONTACTS

LOCAL_ADVISOR = Advisor("local-demo-advisor")


def create_local_app():
    local_database_url()
    bindings = (
        (CONTACTS[0], os.getenv("AUTOCARE_LOCAL_TOKEN")),
        (CONTACTS[1], os.getenv("AUTOCARE_LOCAL_SECOND_TOKEN")),
        (LOCAL_ADVISOR, os.getenv("AUTOCARE_LOCAL_STAFF_TOKEN")),
    )
    tokens = [token for _, token in bindings if token]
    if not bindings[0][1] or any(
        len(token) < 32 or not token.isascii() or not all("!" <= char <= "~" for char in token)
        for token in tokens
    ):
        raise ValueError("Configure local bearer tokens with at least 32 visible ASCII characters")
    if len(tokens) != len(set(tokens)):
        raise ValueError("Local principal tokens must be distinct")

    def bind(request: Request, credential: str):
        if not request.client or request.client.host not in {"127.0.0.1", "::1"} or not credential.isascii():
            return None
        for identity, token in bindings:
            if token and compare_digest(credential, token):
                return identity
        return None

    verifier = _demo_voice_confirmation if os.getenv("AUTOCARE_DEMO_ALLOW_VOICE_CONFIRMATION") == "1" else None
    app = create_app(bind, verify_confirmation=verifier)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:8765"],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )
    return app
