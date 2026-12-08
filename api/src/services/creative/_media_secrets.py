from __future__ import annotations
from typing import Any

_DOMAIN_PASSWORD = "domainPassword"


def omit_domain_password(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: omit_domain_password(child)
            for key, child in value.items()
            if key != _DOMAIN_PASSWORD
        }
    if isinstance(value, list):
        return [omit_domain_password(child) for child in value]
    return value
