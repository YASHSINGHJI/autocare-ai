import os
from secrets import compare_digest

from fastapi import Request

from backend.config import local_database_url
from backend.main import create_app
from backend.persistence.fixtures import CONTACTS


def create_local_app():
    local_database_url()
    tokens = [os.environ.get("AUTOCARE_LOCAL_TOKEN"), os.environ.get("AUTOCARE_LOCAL_SECOND_TOKEN")]
    if not tokens[0] or any(token and (len(token) < 32 or not token.isascii()) for token in tokens):
        raise ValueError("Configure an ASCII local bearer token of at least 32 characters")
    if tokens[0] == tokens[1]:
        raise ValueError("Local principal tokens must be distinct")

    def bind(request: Request, credential: str):
        if not request.client or request.client.host not in {"127.0.0.1", "::1"} or not credential.isascii():
            return None
        for contact, token in zip(CONTACTS, tokens, strict=True):
            if token and compare_digest(credential, token):
                return contact
        return None

    return create_app(bind)
