from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.api.schemas import (
    BookAppointment, CancelComplaint, Case, ClassifyComplaint, CreateComplaint,
    EscalateComplaint, RescheduleAppointment, Resolution,
)
from backend.domain import complaints
from backend.domain.errors import InvalidActionArguments, Problem, validation_issues
from backend.persistence.models import (
    ACTIVE_CASE, OCCUPIED, ActionProposal, Appointment, Complaint, Contact, Receipt, Slot,
)

Action = Literal["create", "classify", "book", "reschedule", "resolution", "cancel", "escalate"]
COMMANDS = {
    "create": CreateComplaint, "classify": ClassifyComplaint, "book": BookAppointment,
    "reschedule": RescheduleAppointment, "resolution": Resolution,
    "cancel": CancelComplaint, "escalate": EscalateComplaint,
}
REQUIRES_CONFIRMATION = {"book", "reschedule", "resolution", "cancel"}
LIFETIME = timedelta(minutes=10)


@dataclass(frozen=True)
class Confirmation:
    """Verified affirmative inbound event from a trusted, server-side channel adapter."""

    ref: str
    contact_id: UUID
    proposal_id: UUID
    action: Action
    received_at: datetime


def parse_command(action: Action, arguments: dict, expected_version: int | None):
    payload = dict(arguments)
    case_id = None
    if action == "create":
        if expected_version is not None:
            raise InvalidActionArguments([{"path": "body.expected_version", "type": "unexpected"}])
    else:
        try:
            case_id = UUID(str(payload.pop("complaint_id")))
        except KeyError:
            raise InvalidActionArguments([{"path": "body.arguments.complaint_id", "type": "missing"}]) from None
        except ValueError:
            raise InvalidActionArguments([{"path": "body.arguments.complaint_id", "type": "uuid_parsing"}]) from None
        if "expected_version" in payload:
            raise InvalidActionArguments([{"path": "body.arguments.expected_version", "type": "unexpected"}])
        payload["expected_version"] = expected_version
    command = COMMANDS[action]
    try:
        return case_id, command.model_validate(payload)
    except ValidationError as exc:
        issues = validation_issues(exc.errors(include_input=False), command.model_fields, prefix=("body", "arguments"))
        for issue in issues:
            if issue["path"] == "body.arguments.expected_version":
                issue["path"] = "body.expected_version"
        raise InvalidActionArguments(issues) from None


def format_summary(action, command, vehicle, language, zone, new_slot, current_slot):
    labels = {
        "en": {
            "create": "Register complaint", "classify": "Classify complaint", "book": "Book appointment",
            "reschedule": "Reschedule appointment", "resolution": "Record service outcome",
            "cancel": "Withdraw complaint", "escalate": "Refer complaint to an advisor",
            "from": "Current appointment", "to": "Proposed appointment", "until": "to",
            "resolved": "Issue resolved", "persists": "Issue persists",
        },
        "hi": {
            "create": "शिकायत दर्ज करें", "classify": "शिकायत का वर्ग तय करें", "book": "अपॉइंटमेंट बुक करें",
            "reschedule": "अपॉइंटमेंट का समय बदलें", "resolution": "सेवा का परिणाम दर्ज करें",
            "cancel": "शिकायत वापस लें", "escalate": "शिकायत सलाहकार को भेजें",
            "from": "मौजूदा अपॉइंटमेंट", "to": "प्रस्तावित अपॉइंटमेंट", "until": "से",
            "resolved": "समस्या हल हो गई", "persists": "समस्या बनी हुई है",
        },
    }
    language = language.lower().split("-")[0]
    if action in REQUIRES_CONFIRMATION and language not in labels:
        raise Problem(403, "confirmation_required", "Refer this proposal to an advisor for confirmation.")
    terms = labels.get(language, labels["en"])
    parts = [f"{terms[action]} ({vehicle.display_label})"]
    if isinstance(command, CreateComplaint):
        parts.append(command.description)
    if isinstance(command, ClassifyComplaint):
        parts.append(f"{command.category}, {command.assessment}, safety_flag={command.safety_flag}")
    if isinstance(command, CancelComplaint):
        parts.append(command.reason)
    if isinstance(command, EscalateComplaint):
        parts.extend([command.reason, command.context_summary])
    if isinstance(command, Resolution):
        parts.append(terms[command.outcome])
    for label, slot in (("from", current_slot), ("to", new_slot)):
        if slot is not None:
            start = slot.starts_at.astimezone(zone).strftime("%Y-%m-%d %H:%M %z")
            end = slot.ends_at.astimezone(zone).strftime("%H:%M %z")
            parts.append(f"{terms[label]}: {start} {terms['until']} {end}")
    return ". ".join(parts)


def prepare(db: Session, contact_id: UUID, action: Action, arguments: dict, expected_version: int | None,
            mint_token: Callable[[UUID], str], zone: ZoneInfo) -> tuple[str, ActionProposal]:
    case_id, command = parse_command(action, arguments, expected_version)
    canonical = command.model_dump(mode="json", exclude={"expected_version"})
    if case_id:
        canonical["complaint_id"] = str(case_id)

    if db.get(Contact, contact_id, with_for_update=True) is None:
        raise Problem(403, "unbound_principal", "Contact binding unavailable.")
    now = datetime.now(UTC)
    current_slot = new_slot = None
    if isinstance(command, CreateComplaint):
        vehicle = complaints.owned_vehicle(db, contact_id, command.vehicle_id)
        if command.prior_complaint_id:
            complaints.owned_case(db, contact_id, command.prior_complaint_id)
        if db.scalar(select(Complaint.id).where(Complaint.contact_id == contact_id, text(ACTIVE_CASE))):
            raise Problem(409, "active_case_exists", "This customer already has an active complaint.")
        language = command.language
    else:
        case = complaints.owned_case(db, contact_id, case_id)
        if case.version != expected_version:
            raise Problem(409, "stale_version", "Refresh the complaint before trying again.")
        vehicle = complaints.owned_vehicle(db, contact_id, case.vehicle_id)
        language = case.language
        if isinstance(command, (RescheduleAppointment, Resolution)):
            appointment = db.scalar(select(Appointment).where(
                Appointment.id == command.appointment_id, Appointment.complaint_id == case.id,
            ))
            if appointment is None:
                raise Problem(404, "not_found", "Appointment not found.")
            status = "BOOKED" if isinstance(command, RescheduleAppointment) else "COMPLETED"
            if appointment.status != status or complaints.case_view(db, case).appointment_id != appointment.id:
                raise Problem(409, "invalid_transition", "This is not the current appointment for that action.")
            current_slot = db.get(Slot, appointment.slot_id)
        if isinstance(command, CancelComplaint) and case.state == "BOOKED":
            current_slot = db.scalar(select(Slot).join(Appointment, Appointment.slot_id == Slot.id).where(
                Appointment.complaint_id == case.id, Appointment.status == "BOOKED",
            ))
        if isinstance(command, BookAppointment):
            new_slot = db.get(Slot, command.slot_id)
            if new_slot is None:
                raise Problem(404, "not_found", "Slot not found.")
            if new_slot.starts_at <= now or db.scalar(select(Appointment.id).where(
                Appointment.slot_id == command.slot_id, text(OCCUPIED),
            )):
                raise Problem(409, "slot_taken", "Slot is no longer available.")

    pending = db.scalar(select(ActionProposal).where(
        ActionProposal.contact_id == contact_id, ActionProposal.action == action,
        ActionProposal.arguments == canonical, ActionProposal.expected_version == expected_version,
        ActionProposal.consumed_receipt_id.is_(None), ActionProposal.expires_at > now,
    ).order_by(ActionProposal.created_at.desc()).limit(1))
    if pending is not None:
        token = mint_token(pending.id)
        if token_digest(token) == pending.token_digest:
            return token, pending

    proposal_id = uuid4()
    token = mint_token(proposal_id)
    proposal = ActionProposal(
        id=proposal_id, contact_id=contact_id, token_digest=token_digest(token),
        action=action, arguments=canonical, expected_version=expected_version,
        summary=format_summary(action, command, vehicle, language, zone, new_slot, current_slot),
        created_at=now, expires_at=now + LIFETIME,
    )
    db.add(proposal)
    return token, proposal


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def execute(db: Session, contact_id: UUID, token: str,
            verify_confirmation: Callable[[ActionProposal], Confirmation | None]) -> tuple[Case, int]:
    proposal = db.scalar(select(ActionProposal).where(
        ActionProposal.token_digest == token_digest(token), ActionProposal.contact_id == contact_id,
    ).with_for_update())
    if proposal is None:
        raise Problem(404, "not_found", "Action proposal not found.")
    case_id, command = parse_command(proposal.action, proposal.arguments, proposal.expected_version)
    # A committed receipt can outlive the proposal's deadline. Its contact must still authenticate.
    key = f"agent-proposal:{proposal.id}"
    path = f"/agent/v1/execute/{proposal.action}/{case_id or 'new'}"

    def authorize_first_execution():
        now = datetime.now(UTC)
        if proposal.expires_at <= now:
            raise Problem(409, "proposal_expired", "Prepare a new proposal.")
        if proposal.action not in REQUIRES_CONFIRMATION:
            return
        confirmation = verify_confirmation(proposal)
        if (confirmation is None or not confirmation.ref or len(confirmation.ref) > 255
                or confirmation.contact_id != contact_id or confirmation.proposal_id != proposal.id
                or confirmation.action != proposal.action or confirmation.received_at.tzinfo is None
                or not proposal.created_at <= confirmation.received_at <= datetime.now(UTC)
                or confirmation.received_at >= proposal.expires_at):
            raise Problem(403, "confirmation_required", "Obtain verified confirmation or refer to an advisor.")
        if db.scalar(select(ActionProposal.id).where(
            ActionProposal.contact_id == contact_id, ActionProposal.confirmation_ref == confirmation.ref,
        )):
            raise Problem(409, "confirmation_reused", "Obtain a new confirmation for this proposal.")
        proposal.confirmation_ref = confirmation.ref

    result = complaints.execute_in_transaction(
        db, contact_id, key, path, command, case_id, before_apply=authorize_first_execution,
    )
    if proposal.consumed_receipt_id is None:
        proposal.consumed_receipt_id = db.scalar(select(Receipt.id).where(
            Receipt.principal_scope == f"contact:{contact_id}", Receipt.key == key,
        ))
    return result
