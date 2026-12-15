from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.api.schemas import BookAppointment, Case, ClassifyComplaint, CreateComplaint, SlotView
from backend.domain import complaints
from backend.domain.errors import Problem

router = APIRouter(prefix="/v1")
bearer = HTTPBearer(auto_error=False)


def principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> UUID:
    bind = request.app.state.bind_principal
    contact_id = bind(request, credentials.credentials) if bind and credentials else None
    if contact_id is None:
        raise Problem(401, "invalid_credentials", "A valid caller credential is required.")
    return contact_id


def session(request: Request):
    engine = request.app.state.engine
    if engine is None:
        raise Problem(503, "database_unavailable", "Database unavailable.")
    with Session(engine) as db:
        yield db


Principal = Annotated[UUID, Depends(principal)]
Database = Annotated[Session, Depends(session)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=255, pattern=r"^[!-~]+$")]


@router.post("/complaints", status_code=201)
def create(body: CreateComplaint, request: Request, contact: Principal, db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body)[0]


@router.get("/complaints/{id}")
def get_case(id: UUID, contact: Principal, db: Database) -> Case:
    return complaints.case_view(db, complaints.owned_case(db, contact, id))


@router.post("/complaints/{id}/classify")
def classify(id: UUID, body: ClassifyComplaint, request: Request, contact: Principal, db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]


@router.get("/slots")
def slots(complaint_id: UUID, date: Annotated[date, Query(lt=date.max)], request: Request,
          contact: Principal, db: Database) -> list[SlotView]:
    return [SlotView.model_validate(slot) for slot in complaints.available_slots(
        db, contact, complaint_id, date, request.app.state.service_timezone,
    )]


@router.post("/complaints/{id}/book")
def book(id: UUID, body: BookAppointment, request: Request, contact: Principal, db: Database, key: Key) -> Case:
    # The adapter must establish confirmation before delegating this internal command.
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]
