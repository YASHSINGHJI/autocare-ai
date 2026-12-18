"""Synchronous adapter for the tenant-tested Kipps Contacts operations."""

import json
import math
import os
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection


class KippsError(Exception):
    """Safe to log. An ambiguous write requires reconciliation before replay."""

    def __init__(self, message, *, status=None, ambiguous=False, retry_after=None):
        super().__init__(message)
        self.status = status
        self.ambiguous = ambiguous
        self.retry_after = retry_after


def _identifier(value):
    value = str(value)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid Kipps resource identifier")
    return value


def _retry_after(value):
    if value is None:
        return None
    if re.fullmatch(r"[0-9]{1,12}", value):
        return int(value)
    try:
        when = parsedate_to_datetime(value)
        return max(0, (when - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, OverflowError, TypeError):
        return None


class KippsClient:
    def __init__(self, api_key=None, *, timeout=10):
        key = os.environ.get("KIPPS_API_KEY") if api_key is None else api_key
        if not key or not key.isascii() or not key.isprintable() or not key.strip():
            raise ValueError("A valid Kipps API key is required")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Timeout must be positive and finite")
        self._authorization = "Api-Key " + key.strip()
        self._timeout = timeout

    def create_contact(self, fields):
        return self._request("POST", "contacts/", fields)

    def get_contact(self, contact_id):
        return self._request("GET", f"contacts/{_identifier(contact_id)}/")

    def update_contact(self, contact_id, fields):
        return self._request("PATCH", f"contacts/{_identifier(contact_id)}/", fields)

    def list_tags(self):
        return self._request("GET", "tags/")

    def create_tag(self, name):
        return self._request("POST", "tags/", {"name": name})

    def get_tag(self, tag_id):
        return self._request("GET", f"tags/{_identifier(tag_id)}/")

    def _request(self, method, path, fields=None):
        write = method != "GET"
        if write and not isinstance(fields, dict):
            raise ValueError("Kipps writes require a JSON object")
        body = json.dumps(fields, allow_nan=False).encode() if write else None
        headers = {"Authorization": self._authorization, "Accept": "application/json"}
        if write:
            headers["Content-Type"] = "application/json"
        for attempt in range(3):
            conn = HTTPSConnection("backend.kipps.ai", timeout=self._timeout)
            try:
                conn.request(method, "/api/v1/contacts/" + path, body, headers)
                response = conn.getresponse()
                status = response.status
                if status == (201 if method == "POST" else 200):
                    try:
                        return json.loads(response.read())
                    except (ValueError, UnicodeError):
                        raise KippsError("Invalid Kipps JSON response", status=status,
                                         ambiguous=write) from None
                delay = _retry_after(response.getheader("Retry-After"))
                error = KippsError(f"Kipps returned HTTP {status}", status=status,
                                   ambiguous=write and (status >= 500 or status == 408 or 200 <= status < 300),
                                   retry_after=delay)
                transient = status in (408, 429, 500, 502, 503, 504)
            except (OSError, HTTPException):
                error = KippsError("Kipps connection failed", ambiguous=write)
                transient = True
                delay = None
            finally:
                conn.close()
            if write or not transient or attempt == 2 or (delay is not None and delay > 5):
                raise error
            time.sleep(delay if delay is not None else random.uniform(0.1, 0.5) * 2**attempt)
