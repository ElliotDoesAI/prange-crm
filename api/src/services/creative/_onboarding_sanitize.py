from __future__ import annotations
from typing import Any

NAMED_KEY = "domainPassword"


def omit_named_key(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: omit_named_key(item) for key, item in value.items() if key != NAMED_KEY}
    if isinstance(value, list):
        return [omit_named_key(item) for item in value]
    return value
