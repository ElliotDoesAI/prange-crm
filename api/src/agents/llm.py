from __future__ import annotations
import asyncio
import contextlib
import contextvars
import json
import logging
import uuid
from datetime import UTC, datetime
from decimal import ROUND_UP, Decimal, InvalidOperation
from typing import Any
import httpx
from sqlalchemy import text
from src.core.config import settings
from src.core.database import get_async_session_factory
from src.core.models.activity import AgentRun
from src.services.agent_budget import llm_daily_spend_cap

logger = logging.getLogger(__name__)
_TIMEOUT = httpx.Timeout(45.0)
PRICE_USD_PER_MTOK: dict[str, dict[str, Decimal | str]] = {
    "openai/gpt-4.1": {
        "prompt": Decimal("2"),
        "completion": Decimal("8"),
        "as_of": "2026-09-05",
        "source": "https://openrouter.ai/openai/gpt-4.1",
    }
}
METER_AGENT = "llm_meter"
METER_TRIGGER = "api"
MALFORMED_RESPONSE = "llm_malformed_response"
_active_org: contextvars.ContextVar[uuid.UUID | None] = contextvars.ContextVar(
    "llm_active_org", default=None
)
_active_purpose: contextvars.ContextVar[str] = contextvars.ContextVar(
    "llm_active_purpose", default=""
)


def active_org_id() -> uuid.UUID | None:
    return _active_org.get()


def bind_org(org_id: uuid.UUID, purpose: str = "") -> tuple[Any, Any]:
    return (_active_org.set(org_id), _active_purpose.set(purpose or ""))


def reset_org(tokens: tuple[Any, Any]) -> None:
    _active_org.reset(tokens[0])
    _active_purpose.reset(tokens[1])


class LlmError(RuntimeError):
    pass


class LlmBudgetExceeded(LlmError):
    def __init__(
        self,
        *,
        org_id: uuid.UUID,
        cap_usd: Decimal,
        spent_usd: Decimal,
        estimate_usd: Decimal,
        model: str,
        purpose: str,
    ) -> None:
        self.org_id = org_id
        self.cap_usd = cap_usd
        self.spent_usd = spent_usd
        self.estimate_usd = estimate_usd
        self.model = model
        self.purpose = purpose
        super().__init__(
            f"llm_budget_exceeded org={org_id} cap={cap_usd} spent={spent_usd} estimate={estimate_usd} model={model} purpose={purpose}"
        )


class _MalformedEnvelope(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def price_meta(model: str) -> dict[str, str]:
    row = PRICE_USD_PER_MTOK.get(model) or {}
    return {
        "price_as_of": str(row.get("as_of") or ""),
        "price_source": str(row.get("source") or ""),
    }


def _coerce_token_count(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if not isinstance(raw, (int, float, str, Decimal)):
        return None
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not value.is_finite() or value < 0:
        return None
    return int(value.to_integral_value(rounding=ROUND_UP))


def parse_envelope(data: Any) -> dict[str, int]:
    """Validate a provider envelope's usage block."""
    if not isinstance(data, dict):
        raise _MalformedEnvelope("envelope_not_object")
    usage_raw = data.get("usage")
    if not usage_raw:
        raise _MalformedEnvelope("missing_usage")
    if not isinstance(usage_raw, dict):
        raise _MalformedEnvelope("usage_not_object")
    tokens_in = _coerce_token_count(usage_raw.get("prompt_tokens"))
    tokens_out = _coerce_token_count(usage_raw.get("completion_tokens"))
    if tokens_in is None or tokens_out is None:
        raise _MalformedEnvelope("partial_usage")
    if tokens_in == 0 and tokens_out == 0:
        raise _MalformedEnvelope("zero_usage")
    return {"tokens_in": tokens_in, "tokens_out": tokens_out}


def _message_content(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise _MalformedEnvelope("missing_choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise _MalformedEnvelope("malformed_choice")
    message = first.get("message")
    if not isinstance(message, dict):
        raise _MalformedEnvelope("malformed_message")
    content = message.get("content")
    if not isinstance(content, str):
        raise _MalformedEnvelope("malformed_content")
    return content.strip()


def resolve_model(model: str, base_url: str) -> str:
    host = (base_url or "").lower()
    if "openrouter.ai" in host and (model or "").strip() == "gpt-4.1":
        return "openai/gpt-4.1"
    return model


def price_for(model: str, tokens_in: int, tokens_out: int) -> Decimal:
    row = PRICE_USD_PER_MTOK.get(model)
    if row is None:
        raise LlmError(f"unknown model: {model}")
    prompt = Decimal(str(row["prompt"]))
    completion = Decimal(str(row["completion"]))
    cost = (Decimal(tokens_in) * prompt + Decimal(tokens_out) * completion) / Decimal(1000000)
    return cost.quantize(Decimal("0.0001"), rounding=ROUND_UP)


def estimate_cost(*, model: str, payload: bytes, max_tokens: int) -> Decimal:
    return price_for(model, len(payload), int(max_tokens))


def _utc_midnight_sql() -> str:
    return "date_trunc('day', now() AT TIME ZONE 'utc')"


async def _reserve(org_id: uuid.UUID, *, estimate: Decimal, model: str, purpose: str) -> uuid.UUID:
    try:
        factory = get_async_session_factory(system="agents")
        async with factory() as db:
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": str(org_id)})
            cap = await llm_daily_spend_cap(db, org_id)
            spent_raw = (
                await db.execute(
                    text(
                        f"SELECT COALESCE(SUM(cost_usd), 0) FROM crm.agent_runs WHERE org_id=:o AND started_at >= {_utc_midnight_sql()}"
                    ),
                    {"o": org_id},
                )
            ).scalar()
            spent = Decimal(str(spent_raw or 0))
            if spent >= cap or spent + estimate > cap:
                logger.warning(
                    "llm_budget_exceeded org=%s cap=%s spent=%s estimate=%s model=%s purpose=%s",
                    org_id,
                    cap,
                    spent,
                    estimate,
                    model,
                    purpose,
                )
                await db.rollback()
                raise LlmBudgetExceeded(
                    org_id=org_id,
                    cap_usd=cap,
                    spent_usd=spent,
                    estimate_usd=estimate,
                    model=model,
                    purpose=purpose,
                )
            run = AgentRun(
                org_id=org_id,
                agent_name=METER_AGENT,
                trigger=METER_TRIGGER,
                status="llm_reserved",
                cost_usd=estimate,
                tokens_in=0,
                tokens_out=0,
                started_at=datetime.now(UTC),
                output={
                    "model": model,
                    "purpose": purpose,
                    "estimate_usd": str(estimate),
                    "status": "llm_reserved",
                    **price_meta(model),
                },
            )
            db.add(run)
            await db.commit()
            return run.id
    except LlmBudgetExceeded:
        raise
    except Exception as exc:
        logger.exception("llm.reserve_failed org=%s model=%s purpose=%s", org_id, model, purpose)
        raise LlmError(f"llm_reservation_failed: {exc}") from exc


async def _finalize(
    run_id: uuid.UUID,
    *,
    org_id: uuid.UUID,
    status: str,
    cost_usd: Decimal | None,
    meta: dict[str, Any] | None = None,
) -> None:
    outcome: dict[str, Any] = {"status": status}
    if cost_usd is not None:
        outcome["metered_usd"] = str(cost_usd)
    if meta:
        outcome.update(meta)
    try:
        factory = get_async_session_factory(system="agents")
        async with factory() as db:
            params: dict[str, Any] = {
                "s": status,
                "t": datetime.now(UTC),
                "id": run_id,
                "o": org_id,
                "a": METER_AGENT,
                "m": json.dumps(outcome),
            }
            cost_sql = "" if cost_usd is None else "cost_usd=:c, "
            if cost_usd is not None:
                params["c"] = str(cost_usd)
            result = await db.execute(
                text(
                    f"UPDATE crm.agent_runs SET status=:s, {cost_sql}finished_at=:t, output = COALESCE(output, '{{}}'::jsonb) || CAST(:m AS jsonb) WHERE id=:id AND org_id=:o AND agent_name=:a"
                ),
                params,
            )
            await db.commit()
            if result.rowcount == 0:
                logger.warning(
                    "llm.finalize_no_row run=%s org=%s status=%s", run_id, org_id, status
                )
    except Exception:
        logger.exception("llm.finalize_failed run=%s org=%s status=%s", run_id, org_id, status)


async def chat_json(
    *,
    system: str,
    user: str,
    schema: dict[str, Any],
    schema_name: str,
    temperature: float = 0.3,
    max_tokens: int = 800,
    org_id: uuid.UUID | None = None,
    purpose: str = "",
) -> tuple[dict[str, Any], dict[str, int]]:
    if org_id is None:
        org_id = _active_org.get()
    if not purpose:
        purpose = _active_purpose.get() or ""
    if org_id is None:
        raise LlmError("llm_org_required")
    model = resolve_model(settings.azure_openai_model, settings.azure_openai_base_url)
    price_for(model, 0, 0)
    api_key = settings.openrouter_api_key or settings.azure_openai_api_key
    if not api_key:
        raise LlmError("openrouter_api_key (or azure_openai_api_key) not configured")
    url = f"{settings.azure_openai_base_url.rstrip('/')}/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": temperature,
        "max_completion_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": schema},
        },
    }
    payload = json.dumps(body).encode("utf-8")
    estimate = estimate_cost(model=model, payload=payload, max_tokens=max_tokens)
    reservation_id = await _reserve(org_id, estimate=estimate, model=model, purpose=purpose)
    token = _active_org.set(org_id)
    settled = False

    async def _settle(
        status: str, cost_usd: Decimal | None, meta: dict[str, Any] | None = None
    ) -> None:
        nonlocal settled
        if settled:
            return
        write = asyncio.ensure_future(
            _finalize(reservation_id, org_id=org_id, status=status, cost_usd=cost_usd, meta=meta)
        )
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({write})
            raise
        finally:
            if write.done() and (not write.cancelled()) and (write.exception() is None):
                settled = True

    try:
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                try:
                    resp = await http.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json=body,
                    )
                except httpx.ConnectError as exc:
                    await _settle(
                        status="llm_unsent", cost_usd=Decimal("0"), meta={"reason": "connect_error"}
                    )
                    raise LlmError("transport: connect_error") from exc
                except BaseException as exc:
                    await _settle(
                        status="llm_ambiguous",
                        cost_usd=None,
                        meta={"reason": f"transport:{type(exc).__name__}"},
                    )
                    if isinstance(exc, Exception):
                        raise LlmError(f"transport: {type(exc).__name__}") from exc
                    raise
        except LlmError:
            raise
        except BaseException as exc:
            await _settle(
                status="llm_ambiguous",
                cost_usd=None,
                meta={"reason": f"client:{type(exc).__name__}"},
            )
            if isinstance(exc, Exception):
                raise LlmError(f"transport: {type(exc).__name__}") from exc
            raise
        if resp.status_code >= 400:
            logger.warning(
                "llm.http_error org=%s status=%s body=%s",
                org_id,
                resp.status_code,
                (getattr(resp, "text", "") or "")[:300],
            )
            await _settle(
                status="llm_ambiguous", cost_usd=None, meta={"reason": f"http_{resp.status_code}"}
            )
            raise LlmError(f"http_{resp.status_code}")
        try:
            data = resp.json()
        except Exception as exc:
            logger.warning(
                "llm.unparseable_envelope org=%s body=%s",
                org_id,
                (getattr(resp, "text", "") or "")[:200],
            )
            await _settle(
                status="llm_ambiguous", cost_usd=None, meta={"reason": "unparseable_envelope"}
            )
            raise LlmError(f"{MALFORMED_RESPONSE}: unparseable_envelope") from exc
        try:
            usage = parse_envelope(data)
        except _MalformedEnvelope as exc:
            await _settle(status="llm_ambiguous", cost_usd=None, meta={"reason": exc.reason})
            raise LlmError(f"{MALFORMED_RESPONSE}: {exc.reason}") from exc
        metered = price_for(model, usage["tokens_in"], usage["tokens_out"])
        if metered <= 0:
            await _settle(
                status="llm_ambiguous", cost_usd=None, meta={"reason": "zero_priced_usage"}
            )
            raise LlmError(f"{MALFORMED_RESPONSE}: zero_priced_usage")
        await _settle(
            status="llm_metered",
            cost_usd=metered,
            meta={
                "tokens_in": usage["tokens_in"],
                "tokens_out": usage["tokens_out"],
                **price_meta(model),
            },
        )
        try:
            content = _message_content(data)
        except _MalformedEnvelope as exc:
            raise LlmError(f"{MALFORMED_RESPONSE}: {exc.reason}") from exc
        try:
            return (json.loads(content), usage)
        except json.JSONDecodeError as exc:
            logger.warning("llm.bad_json %s", content[:200])
            raise LlmError("unparseable JSON from model") from exc
    except LlmError:
        await _settle(status="llm_ambiguous", cost_usd=None, meta={"reason": "unsettled_llm_error"})
        raise
    except BaseException as exc:
        await _settle(
            status="llm_ambiguous",
            cost_usd=None,
            meta={"reason": f"unexpected:{type(exc).__name__}"},
        )
        if isinstance(exc, Exception):
            raise LlmError(f"{MALFORMED_RESPONSE}: unexpected_{type(exc).__name__}") from exc
        raise
    finally:
        _active_org.reset(token)
