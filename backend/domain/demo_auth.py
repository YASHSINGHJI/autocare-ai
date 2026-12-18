"""Single-process authentication for pre-provisioned synthetic customers."""

import json
import os
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import scrypt, sha256
from hmac import compare_digest, digest
from secrets import token_bytes, token_urlsafe
from threading import Lock
from time import monotonic
from uuid import UUID

from backend.domain.errors import Problem

ATTEMPT_WINDOW = 15 * 60
SESSION_LIFETIME = 10 * 60


def invalid_credentials() -> Problem:
    return Problem(401, "invalid_credentials", "A valid caller credential is required.")


def throttled() -> Problem:
    return Problem(429, "authentication_throttled", "Try again later.")


def pin_digest(pin: str, salt: bytes) -> bytes:
    return scrypt(pin.encode("utf-8"), salt=salt, n=32768, r=8, p=1, dklen=32, maxmem=64 * 1024**2)


@dataclass(frozen=True)
class PinFixture:
    contact_id: UUID
    salt: bytes = field(repr=False)
    digest: bytes = field(repr=False)

    def __post_init__(self):
        if len(self.salt) != 16 or len(self.digest) != 32:
            raise ValueError("Invalid demo PIN fixture.")

    @classmethod
    def from_pin(cls, contact_id: UUID, pin: str):
        salt = token_bytes(16)
        return cls(contact_id, salt, pin_digest(pin, salt))


class DemoAuth:
    def __init__(self, integration_bearer: str, fixtures: dict[str, PinFixture]):
        if len(integration_bearer) < 32 or not fixtures:
            raise ValueError("Demo authentication requires an integration credential and fixtures.")
        if len({fixture.contact_id for fixture in fixtures.values()}) != len(fixtures):
            raise ValueError("Demo authentication requires one fixture per contact.")
        self._integration_digest = sha256(integration_bearer.encode()).digest()
        self._fixtures = dict(fixtures)
        self._dummy = PinFixture(UUID(int=0), token_bytes(16), token_bytes(32))
        self._attempts: deque[float] = deque()
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._sessions: dict[bytes, tuple[UUID, float]] = {}
        self._lock = Lock()

    @classmethod
    def from_environment(cls):
        bearer = os.getenv("AUTOCARE_DEMO_INTEGRATION_BEARER")
        fixture_path = os.getenv("AUTOCARE_DEMO_PIN_FIXTURES")
        if bearer is None and fixture_path is None:
            return None
        if not bearer or not fixture_path:
            raise ValueError("Configure both demo authentication settings.")
        try:
            with open(fixture_path, encoding="utf-8") as fixture_file:
                entries = json.load(fixture_file)
            fixtures = {
                customer_id: PinFixture(
                    UUID(entry["contact_id"]), bytes.fromhex(entry["salt"]), bytes.fromhex(entry["digest"]),
                )
                for customer_id, entry in entries.items()
            }
        except (OSError, AttributeError, KeyError, TypeError, ValueError):
            raise ValueError("Unable to load demo PIN fixtures.") from None
        return cls(bearer, fixtures)

    def require_integration(self, bearer: str) -> None:
        digest = sha256(bearer.encode()).digest()
        if not compare_digest(digest, self._integration_digest):
            raise invalid_credentials()

    def proposal_token(self, proposal_id: UUID) -> str:
        return digest(self._integration_digest, b"action-proposal:" + proposal_id.bytes, "sha256").hex()

    def authenticate(self, customer_id: str, pin: str) -> tuple[str, datetime]:
        with self._lock:
            now = monotonic()
            cutoff = now - ATTEMPT_WINDOW
            while self._attempts and self._attempts[0] <= cutoff:
                self._attempts.popleft()
            if len(self._attempts) >= 30:
                raise throttled()
            self._attempts.append(now)

            for key, failures in list(self._failures.items()):
                while failures and failures[0] <= cutoff:
                    failures.popleft()
                if not failures:
                    del self._failures[key]
            if len(self._failures.get(customer_id, ())) >= 5:
                raise throttled()

            fixture = self._fixtures.get(customer_id)
            reference = fixture or self._dummy
            valid = compare_digest(pin_digest(pin, reference.salt), reference.digest)
            if not valid or fixture is None:
                self._failures[customer_id].append(monotonic())
                raise invalid_credentials()

            now = monotonic()
            self._sessions = {digest: session for digest, session in self._sessions.items() if session[1] > now}
            token = token_urlsafe(32)
            self._sessions[sha256(token.encode()).digest()] = (fixture.contact_id, now + SESSION_LIFETIME)
            return token, datetime.now(UTC) + timedelta(seconds=SESSION_LIFETIME)

    def customer(self, token: str | None) -> UUID:
        if not token:
            raise invalid_credentials()
        with self._lock:
            digest = sha256(token.encode()).digest()
            session = self._sessions.get(digest)
            if session is None:
                raise invalid_credentials()
            contact_id, expiry = session
            if expiry <= monotonic():
                del self._sessions[digest]
                raise invalid_credentials()
            return contact_id
