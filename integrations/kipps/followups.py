"""Kipps Contacts consent lookup and workflow trigger adapter for follow-up jobs."""

from http.client import HTTPException, HTTPSConnection
import json
import math
import os
import re
import sys
from urllib.parse import urlsplit
from uuid import UUID

from integrations.kipps.client import KippsClient, KippsError

_TRUE_CONSENT = frozenset({"true", "1", "yes", "y", "opted_in", "allowed", "granted"})
_FALSE_CONSENT = frozenset({"false", "0", "no", "n", "opted_out", "denied", "revoked"})
_REF_KEYS = ("provider_ref", "execution_id", "request_id", "message_id", "workflow_run_id", "id")
_TIMEOUT_MAX = 50.0  # Keep bounded below the 60s follow-up worker lease.


def _parse_consent(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_CONSENT:
            return True
        if normalized in _FALSE_CONSENT:
            return False
    return None


def _parse_destination(contact: dict, custom_fields: dict, phone_field: str | None) -> str | None:
    candidates = [
        custom_fields.get(phone_field) if phone_field else None,
        contact.get("phone_number"),
        contact.get("phone"),
        contact.get("whatsapp_number"),
    ]
    for candidate in candidates:
        if isinstance(candidate, str):
            cleaned = candidate.strip()
            if cleaned and re.fullmatch(r"\+?[0-9]{7,15}", cleaned):
                return cleaned
    return None


def _parse_language(contact: dict, custom_fields: dict, language_field: str | None, default_language: str | None) -> str | None:
    candidates = [
        custom_fields.get(language_field) if language_field else None,
        contact.get("language"),
        default_language,
    ]
    for candidate in candidates:
        if isinstance(candidate, str):
            cleaned = candidate.strip()
            if cleaned:
                return cleaned
    return None


def _validate_https_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("Kipps workflow trigger URL must use https with a host")
    target = parts.path or "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    return url.strip()


def _extract_provider_ref(payload) -> str | None:
    if not isinstance(payload, dict):
        return None
    for key in _REF_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


class KippsFollowupAdapter:
    """Lookup fresh consent/destination from Kipps Contacts and trigger REMIND/CONFIRM workflows."""

    def __init__(
        self,
        client: KippsClient,
        trigger_urls: dict[str, str],
        *,
        consent_type,
        result_type,
        consent_field: str = "whatsapp_consent",
        language_field: str | None = "preferred_language",
        phone_field: str | None = None,
        default_language: str | None = None,
        api_key: str | None = None,
        timeout: float = 15.0,
    ):
        if not consent_field or not consent_field.strip():
            raise ValueError("consent_field must be non-empty")
        if not math.isfinite(timeout) or timeout <= 0 or timeout >= _TIMEOUT_MAX:
            raise ValueError(f"Timeout must be between 0 and {_TIMEOUT_MAX} seconds")
        if not trigger_urls:
            raise ValueError("At least one Kipps workflow trigger URL is required")
        self.client = client
        self.trigger_urls = {kind: _validate_https_url(url) for kind, url in trigger_urls.items()}
        self.consent_type = consent_type
        self.result_type = result_type
        self.consent_field = consent_field.strip()
        self.language_field = language_field.strip() if language_field else None
        self.phone_field = phone_field.strip() if phone_field else None
        self.default_language = default_language.strip() if default_language else None
        key = os.environ.get("KIPPS_API_KEY") if api_key is None else api_key
        if not key or not key.isascii() or not key.isprintable() or not key.strip():
            raise ValueError("A valid Kipps API key is required")
        self._authorization = "Api-Key " + key.strip()
        self._timeout = timeout

    def lookup(self, contact_ref: str):
        try:
            UUID(str(contact_ref))
            contact = self.client.get_contact(contact_ref)
        except (KippsError, ValueError, TypeError):
            return self.consent_type(allowed=None)
        if not isinstance(contact, dict) or str(contact.get("id")) != str(contact_ref):
            return self.consent_type(allowed=None)
        custom_fields = contact.get("custom_fields")
        if not isinstance(custom_fields, dict):
            custom_fields = {}

        allowed = _parse_consent(custom_fields.get(self.consent_field))
        if allowed is None and self.consent_field in contact:
            allowed = _parse_consent(contact.get(self.consent_field))
        destination = _parse_destination(contact, custom_fields, self.phone_field)
        language = _parse_language(contact, custom_fields, self.language_field, self.default_language)
        return self.consent_type(allowed=allowed, destination=destination, language=language)

    def _post_trigger(self, url: str, body: bytes) -> tuple[int, bytes]:
        parts = urlsplit(url)
        target = parts.path or "/"
        if parts.query:
            target = f"{target}?{parts.query}"
        headers = {
            "Authorization": self._authorization,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        conn = HTTPSConnection(parts.netloc, timeout=self._timeout)
        try:
            conn.request("POST", target, body, headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def send(self, request):
        url = self.trigger_urls.get(request.kind)
        if not url:
            return self.result_type(status="FAILED")

        payload = {
            "job_id": str(request.job_id),
            "complaint_id": str(request.complaint_id),
            "appointment_id": str(request.appointment_id),
            "kind": request.kind,
            "destination": request.destination,
            "language": request.language,
            "starts_at": request.starts_at.isoformat(),
        }
        body = json.dumps(payload, allow_nan=False).encode()
        try:
            status, raw = self._post_trigger(url, body)
        except (OSError, HTTPException, TimeoutError):
            # Network or timeout after request initiation is ambiguous; never auto-retry.
            return self.result_type(status="UNKNOWN")

        if 200 <= status < 300:
            try:
                data = json.loads(raw) if raw else {}
            except (ValueError, UnicodeError):
                return self.result_type(status="UNKNOWN")
            ref = _extract_provider_ref(data)
            if ref:
                return self.result_type(status="ACCEPTED", provider_ref=ref)
            return self.result_type(status="UNKNOWN")

        if status == 429:
            return self.result_type(status="RETRY")
        if status in (400, 401, 403, 404, 422):
            return self.result_type(status="FAILED")
        return self.result_type(status="UNKNOWN")


def create_adapter() -> KippsFollowupAdapter:
    # A worker launched with -m owns its Consent/DispatchResult dataclasses in __main__.
    entry = sys.modules["__main__"]
    if getattr(getattr(entry, "__spec__", None), "name", None) == "backend.worker.followups":
        consent_type = entry.Consent
        result_type = entry.DispatchResult
    else:
        from backend.worker.followups import Consent, DispatchResult

        consent_type = Consent
        result_type = DispatchResult

    shared_url = os.getenv("KIPPS_WORKFLOW_TRIGGER_URL", "").strip()
    remind_url = os.getenv("KIPPS_REMIND_WORKFLOW_URL", "").strip() or shared_url
    confirm_url = os.getenv("KIPPS_CONFIRM_WORKFLOW_URL", "").strip() or shared_url
    trigger_urls = {}
    if remind_url:
        trigger_urls["REMIND"] = remind_url
    if confirm_url:
        trigger_urls["CONFIRM"] = confirm_url
    if not trigger_urls:
        raise ValueError("Configure KIPPS_WORKFLOW_TRIGGER_URL or per-kind workflow URLs")

    return KippsFollowupAdapter(
        KippsClient(),
        trigger_urls,
        consent_type=consent_type,
        result_type=result_type,
        consent_field=os.getenv("KIPPS_FIELD_CONSENT", "whatsapp_consent"),
        language_field=os.getenv("KIPPS_FIELD_LANGUAGE", "preferred_language"),
        phone_field=os.getenv("KIPPS_FIELD_PHONE") or None,
        default_language=os.getenv("KIPPS_DEFAULT_LANGUAGE") or None,
    )
