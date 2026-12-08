from __future__ import annotations
import enum
import hashlib
import hmac
import time
import uuid
from dataclasses import dataclass

FUNNEL_PREVIEW_TTL = 15 * 60
WIRE_VERSION = "fp1"
_MAC_PREFIX = "fp1:funnel-preview:"


class PreviewTokenUnavailableError(Exception):
    pass


class InvalidReason(enum.Enum):
    EMPTY_SECRET = "empty_secret"
    MALFORMED = "malformed"
    BAD_SIGNATURE = "bad_signature"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class Valid:
    funnel_id: uuid.UUID
    org_id: uuid.UUID
    exp: int


def _secret_bytes(secret: str | None) -> bytes | None:
    if not isinstance(secret, str):
        return None
    if len(secret.strip()) < 32 or secret.strip().lower().startswith("changeme"):
        return None
    return secret.encode("utf-8")


def _mac_message(funnel_id: str, org_id: str, exp: int) -> bytes:
    return f"{_MAC_PREFIX}{funnel_id}:{org_id}:{exp}".encode("utf-8")


def mint(
    *,
    funnel_id: uuid.UUID,
    org_id: uuid.UUID,
    secret: str | None,
    now: int | None = None,
    ttl: int = FUNNEL_PREVIEW_TTL,
) -> str:
    key = _secret_bytes(secret)
    if key is None:
        raise PreviewTokenUnavailableError("preview signing not configured")
    clock = int(time.time() if now is None else now)
    exp = clock + int(ttl)
    fid = str(funnel_id)
    oid = str(org_id)
    signature = hmac.new(key, _mac_message(fid, oid, exp), hashlib.sha256).hexdigest()
    return f"{WIRE_VERSION}:{fid}:{oid}:{exp}:{signature}"


def verify(token: object, *, secret: str | None, now: int | None = None) -> Valid | InvalidReason:
    key = _secret_bytes(secret if isinstance(secret, str) else None)
    if key is None:
        return InvalidReason.EMPTY_SECRET
    if not isinstance(token, str) or token == "":
        return InvalidReason.MALFORMED
    parts = token.split(":")
    if len(parts) != 5:
        return InvalidReason.MALFORMED
    version, fid_s, oid_s, exp_s, signature = parts
    if version != WIRE_VERSION:
        return InvalidReason.MALFORMED
    try:
        funnel_id = uuid.UUID(fid_s)
        org_id = uuid.UUID(oid_s)
        exp = int(exp_s)
    except ValueError:
        return InvalidReason.MALFORMED
    expected = hmac.new(
        key, _mac_message(str(funnel_id), str(org_id), exp), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return InvalidReason.BAD_SIGNATURE
    clock = int(time.time() if now is None else now)
    if exp < clock:
        return InvalidReason.EXPIRED
    return Valid(funnel_id=funnel_id, org_id=org_id, exp=exp)
