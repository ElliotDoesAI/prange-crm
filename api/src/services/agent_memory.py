from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.kb import embed_texts

log = logging.getLogger(__name__)


def _vec_literal(v: list[float]) -> str:
    return "[" + ",".join((f"{x:.6f}" for x in v)) + "]"


async def write_episode(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    opportunity_id: uuid.UUID | None,
    contact_id: uuid.UUID | None,
    outcome: str,
    service: str | None = None,
    channels: dict | None = None,
    timing: dict | None = None,
    objections: list | None = None,
    reason: str | None = None,
    value_cents: int | None = None,
) -> uuid.UUID | None:
    ch = channels or {}
    tm = timing or {}
    objs = objections or []
    summary = f"{outcome.upper()} - {service or 'service'} deal. Channels: {ch.get('sms', 0)} SMS / {ch.get('email', 0)} email / {ch.get('call', 0)} calls over {tm.get('days_to_close', '?')} days ({tm.get('touches', 0)} touches). Objections: {', '.join((str(o) for o in objs)) or 'none'}. {reason or ''}".strip()
    emb = None
    try:
        vecs = await embed_texts([summary])
        if vecs and vecs[0]:
            emb = _vec_literal(vecs[0])
    except Exception:
        emb = None
    import json as _json

    row = (
        await db.execute(
            text(
                "\n                INSERT INTO crm.playbook_episodes\n                  (org_id, opportunity_id, contact_id, outcome, value_cents, service,\n                   channels, timing, objections, reason, summary, embedding)\n                VALUES\n                  (:org, :opp, :contact, :outcome, :val, :service,\n                   CAST(:channels AS jsonb), CAST(:timing AS jsonb), CAST(:objs AS jsonb),\n                   :reason, :summary,\n                   CAST(:emb AS text)::vector)\n                RETURNING id\n                "
            ),
            {
                "org": str(org_id),
                "opp": str(opportunity_id) if opportunity_id else None,
                "contact": str(contact_id) if contact_id else None,
                "outcome": outcome,
                "val": value_cents,
                "service": service,
                "channels": _json.dumps(ch),
                "timing": _json.dumps(tm),
                "objs": _json.dumps(objs),
                "reason": reason,
                "summary": summary,
                "emb": emb,
            },
        )
    ).scalar()
    return row


async def retrieve_similar(
    db: AsyncSession, org_id: uuid.UUID, query_text: str, *, k: int = 3
) -> list[dict[str, Any]]:
    if not query_text or not query_text.strip():
        return []
    try:
        vecs = await embed_texts([query_text])
        if vecs and vecs[0]:
            rows = (
                (
                    await db.execute(
                        text(
                            "SELECT id, outcome, summary, reason, similarity FROM crm.match_playbook_episodes(:org, CAST(:emb AS text)::vector, :k)"
                        ),
                        {"org": str(org_id), "emb": _vec_literal(vecs[0]), "k": k},
                    )
                )
                .mappings()
                .all()
            )
            if rows:
                return [dict(r) | {"matched_by": "vector"} for r in rows]
    except Exception:
        pass
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT id, outcome, summary, reason,\n                       ts_rank(search_vector, websearch_to_tsquery('english', :q)) AS similarity\n                FROM crm.playbook_episodes\n                WHERE org_id = :org\n                  AND search_vector @@ websearch_to_tsquery('english', :q)\n                ORDER BY similarity DESC LIMIT :k\n                "
                ),
                {"org": str(org_id), "q": query_text, "k": k},
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) | {"matched_by": "fts"} for r in rows]


async def write_episode_for_opportunity(
    db: AsyncSession, org_id: uuid.UUID, opportunity_id: uuid.UUID
) -> uuid.UUID | None:
    opp = (
        (
            await db.execute(
                text(
                    "SELECT o.contact_id, o.value, s.name AS stage FROM crm.opportunities o LEFT JOIN crm.stages s ON s.id=o.stage_id WHERE o.id=:o AND o.org_id=:org"
                ),
                {"o": str(opportunity_id), "org": str(org_id)},
            )
        )
        .mappings()
        .first()
    )
    if not opp:
        return None
    stage = (opp["stage"] or "").lower()
    outcome = "won" if "won" in stage else "lost" if "lost" in stage else "closed"
    contact_id = opp["contact_id"]
    channels: dict[str, int] = {"sms": 0, "email": 0, "call": 0}
    timing: dict[str, Any] = {}
    service = None
    objections: list = []
    if contact_id:
        agg = (
            (
                await db.execute(
                    text(
                        "SELECT kind, count(*) n FROM crm.activities WHERE org_id=:org AND contact_id=:c GROUP BY kind"
                    ),
                    {"org": str(org_id), "c": str(contact_id)},
                )
            )
            .mappings()
            .all()
        )
        for a in agg:
            if a["kind"] in channels:
                channels[a["kind"]] = int(a["n"])
        timing["touches"] = sum(channels.values())
        c = (
            (
                await db.execute(
                    text("SELECT company, custom FROM crm.contacts WHERE id=:c"),
                    {"c": str(contact_id)},
                )
            )
            .mappings()
            .first()
        )
        if c:
            service = (c["custom"] or {}).get("service_need") or c["company"]
    return await write_episode(
        db,
        org_id,
        opportunity_id=opportunity_id,
        contact_id=contact_id,
        outcome=outcome,
        service=service,
        channels=channels,
        timing=timing,
        objections=objections,
        reason=f"Closed at stage '{opp['stage']}'.",
        value_cents=int(float(opp["value"]) * 100) if opp["value"] is not None else None,
    )
