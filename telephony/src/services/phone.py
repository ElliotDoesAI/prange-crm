"""Phone normalization and opt-out keyword matching."""

from __future__ import annotations

import re


def is_strict_e164(phone: str | None) -> bool:
    """True only for strict E.164 (``+`` + 8-15 digits, no trunk prefix).

    Takes the RAW input, normalizes it, then full-matches: ``normalize_e164``
    is lenient by design (passes through anything it cannot parse), so the
    strict gate has to live here, not in the normalizer.
    """
    if not phone:
        return False
    return re.fullmatch(r"\+[1-9]\d{7,14}", normalize_e164(phone) or "") is not None

_STOP_KEYWORDS: frozenset[str] = frozenset(
    {"stop", "unsubscribe", "quit", "cancel", "opt out", "optout", "remove", "end"}
)
_HELP_KEYWORDS: frozenset[str] = frozenset({"help", "info"})


def _digits_only(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def normalize_e164(phone: str) -> str:
    """Normalize a phone number to E.164 when its format is recognized."""
    if not phone:
        return phone
    if phone.startswith("+"):
        return f"+{_digits_only(phone)}"
    digits = _digits_only(phone)
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return phone


def _normalize_body(text: str | None) -> str:
    if not text:
        return ""
    cleaned = text.strip()
    cleaned = re.sub(r"^[^a-zA-Z0-9]+|[^a-zA-Z0-9]+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.lower()


def is_stop_keyword(text: str | None) -> bool:
    """True if the message body is a CTIA-recognized opt-out (STOP family)."""
    body = _normalize_body(text)
    if not body:
        return False
    if body in _STOP_KEYWORDS:
        return True
    first = body.split(" ", 1)[0]
    return first in _STOP_KEYWORDS


def is_help_keyword(text: str | None) -> bool:
    """True if the message body is a HELP/INFO request."""
    body = _normalize_body(text)
    if not body:
        return False
    if body in _HELP_KEYWORDS:
        return True
    first = body.split(" ", 1)[0]
    return first in _HELP_KEYWORDS
