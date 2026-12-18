"""Agent-only ASGI app for the local synthetic voice demo."""

from fastapi import FastAPI

from backend.config import local_database_url
from backend.main import create_app


def create_gateway() -> FastAPI:
    local_database_url()
    app = create_app(agent_only=True)
    if app.state.demo_auth is None:
        raise RuntimeError("Configure the synthetic PIN fixtures and the dedicated integration bearer.")
    return app
