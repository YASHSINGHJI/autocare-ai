from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.domain.errors import Problem


@dataclass(frozen=True)
class Advisor:
    ref: str


bearer = HTTPBearer(auto_error=False, description="Use your own customer or staff bearer credential.")


def principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> UUID | Advisor:
    binder = request.app.state.bind_principal
    identity = binder(request, credentials.credentials) if binder and credentials else None
    if not isinstance(identity, (UUID, Advisor)):
        raise Problem(401, "invalid_credentials", "A valid caller credential is required.")
    return identity


Caller = Annotated[UUID | Advisor, Depends(principal)]


def require_customer(identity: Caller) -> UUID:
    if not isinstance(identity, UUID):
        raise Problem(403, "insufficient_role", "A customer credential is required.")
    return identity


def require_advisor(identity: Caller) -> Advisor:
    if not isinstance(identity, Advisor):
        raise Problem(403, "insufficient_role", "An advisor credential is required.")
    return identity


Customer = Annotated[UUID, Depends(require_customer)]
Staff = Annotated[Advisor, Depends(require_advisor)]
