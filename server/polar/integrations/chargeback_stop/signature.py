import hashlib
import hmac
import time
from collections.abc import Iterable
from datetime import timedelta

from fastapi import HTTPException

SIGNATURE_TOLERANCE = timedelta(minutes=5)


def verify_signature(
    raw_body: bytes, signature_header: str, secrets: Iterable[str]
) -> None:
    parts = dict(p.split("=", 1) for p in signature_header.split(",") if "=" in p)
    t = parts.get("t")
    v1 = parts.get("v1")
    if t is None or v1 is None or not (t.isascii() and t.isdigit()) or len(t) > 18:
        raise HTTPException(401)

    if abs(int(time.time()) - int(t)) > SIGNATURE_TOLERANCE.total_seconds():
        raise HTTPException(401)

    payload = f"{t}.".encode() + raw_body
    for secret in secrets:
        if not secret:
            continue
        expected = hmac.new(secret.encode(), payload, hashlib.sha512).hexdigest()
        if hmac.compare_digest(expected.encode(), v1.encode()):
            return
    raise HTTPException(401)
