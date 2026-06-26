from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Optional, Union

Body = Union[str, bytes, bytearray]


class SignatureVerificationError(Exception):
    pass


def _to_str(body: Body) -> str:
    return body.decode() if isinstance(body, (bytes, bytearray)) else body


def verify_signature(
    raw_body: Body,
    signature_header: str,
    signing_secret: str,
    *,
    tolerance: int = 300,
    now: Optional[int] = None,
) -> bool:
    """Verify a Shieldz webhook signature.

    Header: ``t=<unix>,v1=<hex>[,v1=<hex>]`` (multiple v1 during rotation).
    The signed payload is ``f"{t}.{raw_body}"`` (HMAC-SHA256, hex). Pass the
    RAW request body. Returns True or raises SignatureVerificationError.
    """
    if not signature_header:
        raise SignatureVerificationError("missing signature header")
    if not signing_secret:
        raise SignatureVerificationError("missing signing secret")

    parts = [p.strip() for p in signature_header.split(",")]
    t = next((p[2:] for p in parts if p.startswith("t=")), None)
    sigs = [p[3:] for p in parts if p.startswith("v1=")]
    if not t or not sigs:
        raise SignatureVerificationError("malformed signature header")

    current = now if now is not None else int(time.time())
    try:
        ts = int(t)
    except ValueError:
        raise SignatureVerificationError("malformed timestamp")
    if abs(current - ts) > tolerance:
        raise SignatureVerificationError("timestamp outside tolerance")

    expected = hmac.new(
        signing_secret.encode(), f"{t}.{_to_str(raw_body)}".encode(), hashlib.sha256
    ).hexdigest()
    if not any(hmac.compare_digest(s, expected) for s in sigs):
        raise SignatureVerificationError("no matching signature")
    return True


def construct_event(
    raw_body: Body,
    signature_header: str,
    signing_secret: str,
    *,
    tolerance: int = 300,
    now: Optional[int] = None,
) -> Any:
    verify_signature(raw_body, signature_header, signing_secret, tolerance=tolerance, now=now)
    return json.loads(_to_str(raw_body))
