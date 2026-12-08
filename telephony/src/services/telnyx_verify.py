"""Verify signed inbound events before processing them."""

from __future__ import annotations

import base64
import logging
import time


logger = logging.getLogger(__name__)

DEFAULT_TOLERANCE_SECONDS = 300


def _verify_ed25519(
    raw_body: bytes, signature_b64: str, timestamp: str, public_key_b64: str
) -> bool:
    """Raw Ed25519 check over ``"{timestamp}|{raw_body}"``. False on any failure."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PublicKey,
        )
    except Exception:  # pragma: no cover - cryptography missing
        logger.error("telnyx.verify.no_crypto_lib")
        return False

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        signed = timestamp.encode("utf-8") + b"|" + raw_body
        key.verify(base64.b64decode(signature_b64), signed)
        return True
    except InvalidSignature:
        return False
    except Exception as exc:  # malformed key/sig/timestamp
        logger.warning("telnyx.verify.error err=%s", exc)
        return False


def check_telnyx_webhook(
    raw_body: bytes,
    signature_b64: str | None,
    timestamp: str | None,
    *,
    public_key: str,
    tolerance: int = DEFAULT_TOLERANCE_SECONDS,
) -> tuple[bool, str]:
    """Verify the request signature and its timestamp using the supplied public key."""
    if not public_key.strip():
        return False, "missing_public_key"

    if not signature_b64 or not timestamp:
        return False, "missing_signature_headers"

    # Replay guard: reject stale timestamps.
    try:
        if tolerance <= 0 or abs(int(time.time()) - int(timestamp)) > tolerance:
            return False, "replay_timestamp_outside_tolerance"
    except (TypeError, ValueError):
        return False, "bad_timestamp"

    if _verify_ed25519(raw_body, signature_b64, timestamp, public_key):
        return True, "verified"
    return False, "bad_signature"
