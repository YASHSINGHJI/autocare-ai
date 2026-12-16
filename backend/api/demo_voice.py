from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, Security
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import Field, SecretStr, StrictStr, StringConstraints
from sqlalchemy import select, text

from backend.api.auth import bearer
from backend.api.routes import open_session
from backend.api.schemas import Case, Command, SlotView
from backend.domain import complaints, proposals
from backend.domain.demo_auth import DemoAuth, invalid_credentials
from backend.persistence.models import ACTIVE_CASE, Complaint, Vehicle

router = APIRouter(prefix="/agent/v1", tags=["demo voice"])


class AuthenticationRequest(Command):
    customer_id: Annotated[StrictStr, StringConstraints(min_length=1, max_length=128)]
    support_pin: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class AuthenticationResponse(Command):
    session_token: str
    expires_at: datetime


class SessionRequest(Command):
    session_token: Annotated[SecretStr, Field(min_length=1, max_length=128)] | None = None


class SlotsRequest(SessionRequest):
    complaint_id: UUID
    date: Annotated[date, Field(lt=date.max)]


class PrepareRequest(SessionRequest):
    action: proposals.Action
    arguments: dict
    expected_version: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)] | None = None


class ExecuteRequest(SessionRequest):
    action_token: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class ProposalView(Command):
    action_token: str
    expires_at: datetime
    summary: str


class VehicleView(Command):
    id: UUID
    display_label: str


class ContextView(Command):
    vehicles: list[VehicleView]
    active_case: Case | None


def integration(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> DemoAuth:
    auth = request.app.state.demo_auth
    if auth is None or credentials is None:
        raise invalid_credentials()
    auth.require_integration(credentials.credentials)
    return auth


Integration = Annotated[DemoAuth, Depends(integration)]


def session_customer(body: SessionRequest, auth: DemoAuth) -> UUID:
    token = body.session_token.get_secret_value() if body.session_token else None
    return auth.customer(token)


@router.post("/authenticate")
def authenticate(body: AuthenticationRequest, auth: Integration, response: Response) -> AuthenticationResponse:
    token, expiry = auth.authenticate(body.customer_id, body.support_pin.get_secret_value())
    response.headers["Cache-Control"] = "no-store"
    return AuthenticationResponse(session_token=token, expires_at=expiry)


@router.post("/context")
def context(body: SessionRequest, auth: Integration, request: Request) -> ContextView:
    contact = session_customer(body, auth)
    with open_session(request) as db:
        vehicles = db.scalars(select(Vehicle).where(Vehicle.contact_id == contact).order_by(Vehicle.id))
        active_case = db.scalar(select(Complaint).where(Complaint.contact_id == contact, text(ACTIVE_CASE)))
        return ContextView(
            vehicles=[VehicleView(id=vehicle.id, display_label=vehicle.display_label) for vehicle in vehicles],
            active_case=complaints.case_view(db, active_case) if active_case else None,
        )


@router.post("/slots")
def slots(body: SlotsRequest, auth: Integration, request: Request) -> list[SlotView]:
    contact = session_customer(body, auth)
    with open_session(request) as db:
        return [SlotView.model_validate(slot) for slot in complaints.available_slots(
            db, contact, body.complaint_id, body.date, request.app.state.service_timezone,
        )]

@router.post("/prepare")
def prepare(body: PrepareRequest, auth: Integration, request: Request) -> ProposalView:
    contact = session_customer(body, auth)
    with open_session(request) as db, db.begin():
        token, proposal = proposals.prepare(
            db, contact, body.action, body.arguments, body.expected_version,
            auth.proposal_token, request.app.state.service_timezone,
        )
        return ProposalView(
            action_token=token, expires_at=proposal.expires_at.astimezone(UTC), summary=proposal.summary,
        )


@router.post("/execute")
def execute(body: ExecuteRequest, auth: Integration, request: Request, response: Response) -> Case:
    contact = session_customer(body, auth)
    verifier = request.app.state.verify_confirmation

    def verified_event(proposal):
        # Integrations must pass independently verified evidence through trusted server-side code.
        return verifier(request, proposal) if verifier is not None else None

    with open_session(request) as db, db.begin():
        result, response.status_code = proposals.execute(
            db, contact, body.action_token.get_secret_value(), verified_event,
        )
    return result
