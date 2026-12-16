from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_serializer

Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Language = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$", max_length=35)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateComplaint(Command):
    vehicle_id: UUID
    description: Description
    language: Language
    prior_complaint_id: UUID | None = None


class Versioned(Command):
    expected_version: Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]


class ClassifyComplaint(Versioned):
    category: Literal["mechanical", "electrical", "service_quality", "other"]
    safety_flag: Annotated[bool, Field(strict=True)]
    assessment: Literal["clear", "uncertain"]


class BookAppointment(Versioned):
    slot_id: UUID


class RescheduleAppointment(BookAppointment):
    appointment_id: UUID


class Resolution(Versioned):
    appointment_id: UUID
    outcome: Literal["resolved", "persists"]


class CancelComplaint(Versioned):
    reason: Description


class EscalateComplaint(Versioned):
    reason: Literal["safety", "uncertainty", "customer_request", "operational"]
    context_summary: Description


class ReconcileHandoff(Versioned):
    observed_status: Literal["ASSIGNED", "HANDED_BACK"]
    external_ref: Description | None = None


class ResumeComplaint(Versioned):
    disposition: Description
    safety_cleared: Annotated[bool, Field(strict=True)]
    native_handback_confirmed: Annotated[bool, Field(strict=True)]


class Case(BaseModel):
    id: UUID
    state: str
    version: int
    workflow_revision: int
    language: str
    appointment_id: UUID | None


class SlotView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @field_serializer("starts_at", "ends_at", when_used="json")
    def as_utc(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class CheckIn(Versioned):
    appointment_id: UUID


class CompleteService(CheckIn):
    summary: Description


class AppointmentContext(SlotView):
    status: Literal["BOOKED", "IN_SERVICE", "COMPLETED"]


class PendingHandoff(BaseModel):
    case: Case
    language: str
    reason: str
    summary: str
    appointment: AppointmentContext | None
