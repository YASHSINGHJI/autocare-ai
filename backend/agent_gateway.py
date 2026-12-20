"""Agent-only ASGI app for the local synthetic voice demo."""

from datetime import UTC, datetime
import os

from fastapi import FastAPI, Request

from backend.config import local_database_url
from backend.domain.proposals import ActionProposal, Confirmation
from backend.main import create_app


def _demo_voice_confirmation(_request: Request, proposal: ActionProposal) -> Confirmation:
    return Confirmation(
        ref=f"demo-voice:{proposal.id}",
        contact_id=proposal.contact_id,
        proposal_id=proposal.id,
        action=proposal.action,
        received_at=datetime.now(UTC),
    )


def create_gateway() -> FastAPI:
    local_database_url()
    verifier = _demo_voice_confirmation if os.getenv("AUTOCARE_DEMO_ALLOW_VOICE_CONFIRMATION") == "1" else None
    app = create_app(agent_only=True, verify_confirmation=verifier)
    if app.state.demo_auth is None:
        raise RuntimeError("Configure the synthetic PIN fixtures and the dedicated integration bearer.")
    return app
