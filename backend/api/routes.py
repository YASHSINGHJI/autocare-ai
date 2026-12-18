from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from backend.api.auth import Advisor, Caller, Customer, Staff
from backend.api.schemas import (
    BookAppointment, CancelComplaint, Case, CheckIn, ClassifyComplaint, CompleteService, CreateComplaint,
    EscalateComplaint, PendingHandoff, ReconcileHandoff, RescheduleAppointment, Resolution, ResumeComplaint,
    SlotView, Versioned,
)
from backend.domain import complaints, staff
from backend.domain.errors import Problem

router = APIRouter(prefix="/v1")


def open_session(request: Request) -> Session:
    engine = request.app.state.engine
    if engine is None:
        raise Problem(503, "database_unavailable", "Database unavailable.")
    return Session(engine)


def session(request: Request):
    with open_session(request) as db:
        yield db


Database = Annotated[Session, Depends(session)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=255, pattern=r"^[!-~]+$")]


@router.post("/complaints", status_code=201)
def create(body: CreateComplaint, request: Request, contact: Customer, db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body)[0]


@router.get("/complaints/{id}", summary="Look up a complaint as its customer or an advisor")
def get_case(id: UUID, caller: Caller, db: Database) -> Case:
    case = staff.get_case(db, id) if isinstance(caller, Advisor) else complaints.owned_case(db, caller, id)
    return complaints.case_view(db, case)


@router.post("/complaints/{id}/classify")
def classify(id: UUID, body: ClassifyComplaint, request: Request, contact: Customer, db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]


@router.get("/slots")
def slots(complaint_id: UUID, date: Annotated[date, Query(lt=date.max)], request: Request,
          contact: Customer, db: Database) -> list[SlotView]:
    return [SlotView.model_validate(slot) for slot in complaints.available_slots(
        db, contact, complaint_id, date, request.app.state.service_timezone,
    )]


@router.post("/complaints/{id}/book")
def book(id: UUID, body: BookAppointment, request: Request, contact: Customer, db: Database, key: Key) -> Case:
    # The adapter must establish confirmation before delegating this internal command.
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]


@router.post("/complaints/{id}/reschedule")
def reschedule(id: UUID, body: RescheduleAppointment, request: Request, contact: Customer,
               db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]


@router.post("/complaints/{id}/resolution")
def resolve(id: UUID, body: Resolution, request: Request, contact: Customer, db: Database, key: Key) -> Case:
    return complaints.execute(db, contact, key, request.url.path, body, id)[0]


@router.post("/complaints/{id}/cancel")
def cancel(id: UUID, body: CancelComplaint, request: Request, caller: Caller, db: Database, key: Key) -> Case:
    if isinstance(caller, Advisor):
        return staff.execute(db, caller.ref, key, request.url.path, body, id)
    return complaints.execute(db, caller, key, request.url.path, body, id)[0]


@router.post("/complaints/{id}/escalate")
def escalate(id: UUID, body: EscalateComplaint, request: Request, caller: Caller, db: Database, key: Key) -> Case:
    if isinstance(caller, Advisor):
        return staff.execute(db, caller.ref, key, request.url.path, body, id)
    return complaints.execute(db, caller, key, request.url.path, body, id)[0]


@router.get("/handoffs", tags=["staff"], summary="List pending handoffs for advisor pickup")
def pending_handoffs(status: Annotated[Literal["PENDING"], Query()], advisor: Staff,
                     db: Database) -> list[PendingHandoff]:
    return staff.pending_handoffs(db)


@router.post("/complaints/{id}/check-in", tags=["staff"], summary="Check in the current booked appointment")
def check_in(id: UUID, body: CheckIn, advisor: Staff, db: Database, key: Key) -> Case:
    return staff.execute(db, advisor.ref, key, f"/v1/complaints/{id}/check-in", body, id)


@router.post("/complaints/{id}/complete-service", tags=["staff"],
             summary="Complete service and queue confirmation")
def complete_service(id: UUID, body: CompleteService, advisor: Staff, db: Database, key: Key) -> Case:
    return staff.execute(db, advisor.ref, key, f"/v1/complaints/{id}/complete-service", body, id)


@router.post("/complaints/{id}/acknowledge", tags=["staff"], summary="Take ownership of a pending handoff")
def acknowledge(id: UUID, body: Versioned, advisor: Staff, db: Database, key: Key) -> Case:
    return staff.execute(db, advisor.ref, key, f"/v1/complaints/{id}/acknowledge", body, id)


@router.post("/complaints/{id}/reconcile-handoff", tags=["staff"])
def reconcile_handoff(id: UUID, body: ReconcileHandoff, request: Request,
                      advisor: Staff, db: Database, key: Key) -> Case:
    return staff.execute(db, advisor.ref, key, request.url.path, body, id)


@router.post("/complaints/{id}/resume", tags=["staff"])
def resume(id: UUID, body: ResumeComplaint, request: Request, advisor: Staff, db: Database, key: Key) -> Case:
    return staff.execute(db, advisor.ref, key, request.url.path, body, id)
