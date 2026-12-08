from __future__ import annotations
from datetime import timedelta

ACTION_GRANT_POLICY_VERSION = 1
ACCEPTED_POLICY_VERSIONS: tuple[int, ...] = (1,)
ATTESTATION_WINDOW = timedelta(days=7)
MODE_RANK = {"off": 0, "draft": 1, "approval": 2, "auto": 3}
V1_DOMAIN = "customer-engagement"
V1_ACTION_CLASS = 2
V1_KIND = "sms"
V1_CONNECTION = "telephony"
ADMIN_MEMBER_ROLES = frozenset({"owner", "admin"})
