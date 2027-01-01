"""Versioned application authentication; never uses the n8n owner password."""

import hashlib
import hmac
import time
from uuid import UUID

from fastapi import HTTPException


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def signed_headers(key: str, path: str, event_id: str, body: bytes, stamp=None) -> dict:
    stamp = str(int(time.time()) if stamp is None else stamp)
    message = b"\n".join([b"v1", b"POST", path.encode(), stamp.encode(), event_id.encode(), body])
    signature = hmac.new(key.encode(), message, hashlib.sha256).hexdigest()
    return {
        "X-LeadRelay-Timestamp": stamp,
        "X-LeadRelay-Event": event_id,
        "X-LeadRelay-Signature": f"v1={signature}",
        "Content-Type": "application/json",
    }


def verify(key: str, path: str, headers, body: bytes) -> str:
    try:
        stamp = headers["x-leadrelay-timestamp"]
        event = headers["x-leadrelay-event"]
        UUID(event)
        if abs(int(time.time()) - int(stamp)) > 300:
            raise ValueError("stale")
        expected = signed_headers(key, path, event, body, stamp)["X-LeadRelay-Signature"]
        if not hmac.compare_digest(expected, headers["x-leadrelay-signature"]):
            raise ValueError("signature")
        return event
    except (KeyError, ValueError, OverflowError):
        raise HTTPException(401, "Invalid application signature") from None
