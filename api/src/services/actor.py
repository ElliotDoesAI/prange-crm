from __future__ import annotations
import re
import uuid

MAX_ACTOR_LEN = 80
SYSTEM = "system"
CONTACT = "contact"
AGENT_AUTOMATION = "agent:automation"
_OVERRIDE_RE = re.compile("^(?:api|agent):[A-Za-z0-9._:-]{1,72}$|^system$")


def for_user(user_id: uuid.UUID | str) -> str:
    return f"user:{user_id}"


def for_agent(name: str) -> str:
    return f"agent:{name}"[:MAX_ACTOR_LEN]


def for_api(token_id: str) -> str:
    return f"api:{token_id}"[:MAX_ACTOR_LEN]


def is_valid_override(value: str | None) -> bool:
    return bool(value) and len(value) <= MAX_ACTOR_LEN and (_OVERRIDE_RE.match(value) is not None)


def request_actor(user_id: uuid.UUID | str, x_actor: str | None = None) -> str:
    """Resolve the actor string for a user-facing request write."""
    if x_actor and is_valid_override(x_actor):
        return x_actor
    return for_user(user_id)
