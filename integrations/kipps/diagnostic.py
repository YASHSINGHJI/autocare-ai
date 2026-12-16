"""Temporary, isolated receiver. Its only output is sanitized JSON Lines."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request

KNOWN = frozenset("caller_number claimed_number sender sender_id wa_id phone from contact context metadata arguments payload platform_sender x-probe-sender".split())
PHONE = re.compile(r"\+?[1-9][0-9]{6,14}")


def create_receiver(secret, account_a, account_b, output):
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", secret):
        raise ValueError("Supply a dedicated random URL-safe secret")
    if not all(PHONE.fullmatch(n) for n in (account_a, account_b)):
        raise ValueError("Use international-format synthetic account numbers")
    accounts = {account_a.lstrip("+"): "A", account_b.lstrip("+"): "B"}
    if len(accounts) != 2:
        raise ValueError("Two distinct accounts are required")
    salt = secrets.token_bytes(32)
    authorization = ("Bearer " + secret).encode()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    def field(name):
        if name in KNOWN:
            return name
        digest = hmac.new(salt, name.encode("utf-8", "surrogatepass"), hashlib.sha256)
        return "field_" + digest.hexdigest()[:16]

    def shape(value, depth=0):
        if depth >= 10:
            raise ValueError("Too deeply nested")
        if isinstance(value, dict):
            return {field(k): shape(v, depth + 1) for k, v in value.items()}
        if isinstance(value, list):
            return [shape(v, depth + 1) for v in value]
        kind = {str: "string", bool: "boolean", int: "integer", float: "number", type(None): "null"}[type(value)]
        if isinstance(value, (str, int)) and PHONE.fullmatch(str(value)):
            match = accounts.get(str(value).lstrip("+"))
            if match:
                return f"{kind}:account-{match}"
        return kind

    @app.post("/kipps/voice-probe")
    @app.post("/kipps/sender-probe")
    async def receive(request: Request):
        receipt = uuid.uuid4().hex
        record = {"utc": datetime.now(timezone.utc).isoformat(), "receipt": receipt}

        def log(status, **data):
            print(json.dumps({**record, "status": status, **data}), file=output, flush=True)

        tokens = [v for k, v in request.scope["headers"] if k == b"authorization"]
        if len(tokens) != 1 or not hmac.compare_digest(tokens[0], authorization):
            log(401)
            raise HTTPException(401)
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 16384:
                raise HTTPException(413)
            body.extend(chunk)
        try:
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError()
            structure = shape(payload)
        except (ValueError, RecursionError):
            raise HTTPException(400) from None
        headers = {field(k): shape(v) for k, v in request.headers.items()
                   if k not in {"authorization", "cookie", "proxy-authorization"}}
        log(200, method="POST", path=request.url.path, body=structure, headers=headers)
        return {"receipt": receipt}

    return app


def from_environment():
    return create_receiver(os.environ["PROBE_SECRET"], os.environ["PROBE_A"],
                           os.environ["PROBE_B"], sys.stdout)

