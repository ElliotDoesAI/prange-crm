"""Plan the first hop and fallback for an inbound call."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# Routing modes.
MODE_AI_ONLY = "ai_only"
MODE_HUMAN_FIRST = "human_first"
_VALID_MODES = frozenset({MODE_AI_ONLY, MODE_HUMAN_FIRST})

# Fallback dispositions after no human answers.
FALLBACK_AI = "ai"
FALLBACK_VOICEMAIL = "voicemail"
_VALID_FALLBACKS = frozenset({FALLBACK_AI, FALLBACK_VOICEMAIL})

DEFAULT_RING_TIMEOUT_S = 20
# Guard rails so a misconfigured tenant can't ring forever or instantly drop.
_MIN_RING_TIMEOUT_S = 5
_MAX_RING_TIMEOUT_S = 120


@dataclass
class StaffTarget:
    """One staff member the inbound call rings before the AI fallback."""

    name: str
    phone: str


@dataclass
class InboundRoutingConfig:
    """Resolved per-tenant inbound routing config (from agent_config["voice"])."""

    mode: str = MODE_AI_ONLY
    staff_targets: list[StaffTarget] = field(default_factory=list)
    ring_timeout_s: int = DEFAULT_RING_TIMEOUT_S
    fallback: str = FALLBACK_AI

    @property
    def is_human_first(self) -> bool:
        """human_first is only ACTIVE when a staff target exists; otherwise an
        empty roster silently degrades to ai_only (never ring a phantom number)."""
        return self.mode == MODE_HUMAN_FIRST and bool(self.staff_targets)

    @property
    def first_target(self) -> StaffTarget | None:
        return self.staff_targets[0] if self.staff_targets else None


def parse_inbound_routing(voice_cfg: dict[str, Any] | None) -> InboundRoutingConfig:
    """Build an ``InboundRoutingConfig`` from ``agent_config["voice"]``.

    Defensive: any malformed shape falls back to ai_only (current behaviour), so
    a bad config can NEVER break inbound - it just doesn't ring a human."""
    if not isinstance(voice_cfg, dict):
        return InboundRoutingConfig()
    raw = voice_cfg.get("inbound_routing")
    if not isinstance(raw, dict):
        return InboundRoutingConfig()

    mode = str(raw.get("mode") or MODE_AI_ONLY).strip().lower()
    if mode not in _VALID_MODES:
        mode = MODE_AI_ONLY

    targets: list[StaffTarget] = []
    raw_targets = raw.get("staff_targets")
    if isinstance(raw_targets, list):
        for item in raw_targets:
            if not isinstance(item, dict):
                continue
            phone = str(item.get("phone") or "").strip()
            if not phone:
                continue
            name = str(item.get("name") or "").strip() or "staff"
            targets.append(StaffTarget(name=name, phone=phone))

    try:
        ring = int(raw.get("ring_timeout_s") or DEFAULT_RING_TIMEOUT_S)
    except (TypeError, ValueError):
        ring = DEFAULT_RING_TIMEOUT_S
    ring = max(_MIN_RING_TIMEOUT_S, min(_MAX_RING_TIMEOUT_S, ring))

    fallback = str(raw.get("fallback") or FALLBACK_AI).strip().lower()
    if fallback not in _VALID_FALLBACKS:
        fallback = FALLBACK_AI

    return InboundRoutingConfig(
        mode=mode,
        staff_targets=targets,
        ring_timeout_s=ring,
        fallback=fallback,
    )


# ---------------------------------------------------------------------------
# Routing decision (pure - DRY-testable, no I/O)
# ---------------------------------------------------------------------------

# The ordered command kinds the webhook executes. Pure strings so a test can
# assert the SEQUENCE without a live Telnyx account.
CMD_ANSWER = "answer"               # answer the inbound leg (so we can bridge/dial)
CMD_DIAL_STAFF = "dial_staff"       # transfer/dial-out to the staff target
CMD_TRANSFER_AI = "transfer_ai"     # forward leg to the Retell receptionist SIP
CMD_SPEAK_VOICEMAIL = "speak_voicemail"  # speak the VM prompt then record/hangup
CMD_HANGUP = "hangup"


@dataclass
class RoutingDecision:
    """The decision for one inbound call: what to do FIRST + the fallback plan."""

    route: str               # 'human_first' | 'ai_only'
    commands: list[str]      # ordered command kinds the webhook will run on initiated
    staff_phone: str | None = None
    staff_name: str | None = None
    ring_timeout_s: int = DEFAULT_RING_TIMEOUT_S
    fallback: str = FALLBACK_AI
    reason: str = ""

    @property
    def routed_meta(self) -> str:
        """The ``meta.routed`` tag the call activity records for the FIRST hop."""
        if self.route == "human_first" and self.staff_name:
            return f"staff:{self.staff_name}"
        return "ai_fallback"


def decide_inbound_route(cfg: InboundRoutingConfig) -> RoutingDecision:
    """Decide the inbound route from the tenant config.

    human_first (with a staff target) → answer, then dial the first staff target;
    on no-answer/busy/timeout the webhook runs the fallback (AI or voicemail).
    ai_only (or no staff) → straight to the AI receptionist (today's behaviour)."""
    if cfg.is_human_first:
        target = cfg.first_target
        assert target is not None  # is_human_first guarantees a target
        return RoutingDecision(
            route="human_first",
            commands=[CMD_ANSWER, CMD_DIAL_STAFF],
            staff_phone=target.phone,
            staff_name=target.name,
            ring_timeout_s=cfg.ring_timeout_s,
            fallback=cfg.fallback,
            reason="human_first_first_target",
        )
    return RoutingDecision(
        route="ai_only",
        commands=[CMD_TRANSFER_AI],
        ring_timeout_s=cfg.ring_timeout_s,
        fallback=FALLBACK_AI,
        reason="ai_only" if cfg.mode == MODE_AI_ONLY else "human_first_no_staff",
    )


def fallback_commands(decision: RoutingDecision) -> list[str]:
    """The ordered command kinds to run when the staff leg fails to connect
    (no_answer / busy / timeout / failed). AI → transfer to Retell; voicemail →
    speak the VM prompt then hang up."""
    if decision.fallback == FALLBACK_VOICEMAIL:
        return [CMD_SPEAK_VOICEMAIL, CMD_HANGUP]
    return [CMD_TRANSFER_AI]
