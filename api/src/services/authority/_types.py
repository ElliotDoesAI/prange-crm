from __future__ import annotations
import uuid
from dataclasses import dataclass
from typing import Any, Literal

RefusalCode = Literal[
    "no_grant",
    "mode_off",
    "mode_draft",
    "mode_approval",
    "paused",
    "revoked",
    "expired",
    "over_volume",
    "out_of_scope",
    "provider_unavailable",
    "policy_version_retired",
    "unknown_scope_key",
    "kind_not_granted",
]
REFUSAL_CODES: tuple[str, ...] = (
    "no_grant",
    "mode_off",
    "mode_draft",
    "mode_approval",
    "paused",
    "revoked",
    "expired",
    "over_volume",
    "out_of_scope",
    "provider_unavailable",
    "policy_version_retired",
    "unknown_scope_key",
    "kind_not_granted",
)


@dataclass
class AuthorityContext:
    org_id: uuid.UUID
    sessionmaker: Any
    action_class: int
    kind: str
    location_id: str | None = None
    grant_id: uuid.UUID | None = None
    principal: Any = None
    destination: Any = None


@dataclass
class GrantDecision:
    mode: str | None
    grant_id: uuid.UUID | None
    policy_version: int
    limits: dict[str, Any] | None
    refusal_code: str | None


@dataclass
class BoundaryReceipt:
    grant_id: uuid.UUID
    policy_version: int
    principal: Any = None
    destination: Any = None


class ActionGrantRefused(Exception):
    def __init__(
        self,
        refusal_code: str,
        grant_id: uuid.UUID | None,
        action_class: int,
        kind: str,
        policy_version: int,
    ) -> None:
        self.reason = "action_grant"
        self.refusal_code = refusal_code
        self.grant_id = grant_id
        self.action_class = action_class
        self.kind = kind
        self.policy_version = policy_version
        named = grant_id if grant_id is not None else "no_grant"
        super().__init__(
            f"action_grant refused {refusal_code} grant={named} class={action_class} kind={kind}"
        )
