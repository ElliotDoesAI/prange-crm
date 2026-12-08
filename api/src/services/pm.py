from __future__ import annotations
import json
import uuid
from datetime import date, datetime, timezone
from typing import Any
from sqlalchemy import Integer, case, func, or_, select, text
from sqlalchemy.dialects.postgresql import array as pg_array
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from src.core.models.pm import (
    PM_BOARD_COLUMNS,
    PM_TASK_IDENTIFIER_PREFIX,
    PM_TASK_PRIORITIES,
    PM_TASK_STATES,
    PM_TRIAGE_OUTCOMES,
    PmBoard,
    PmLabel,
    PmTask,
    PmTaskLabel,
)


async def ensure_default_board(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    prefix: str = PM_TASK_IDENTIFIER_PREFIX,
    name: str = "Work items",
) -> PmBoard:
    board = (
        await db.execute(
            select(PmBoard)
            .where(PmBoard.org_id == org_id, PmBoard.is_default.is_(True))
            .order_by(PmBoard.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if board is not None:
        return board
    board = PmBoard(org_id=org_id, name=name, prefix=prefix, next_seq=1, is_default=True)
    db.add(board)
    await db.flush()
    await db.refresh(board)
    return board


async def reserve_identifier(db: AsyncSession, board: PmBoard) -> tuple[int, str]:
    seq = int(
        (
            await db.execute(
                text(
                    "UPDATE crm.pm_boards SET next_seq = next_seq + 1, updated_at = now() WHERE org_id = :o AND id = :b RETURNING next_seq - 1"
                ),
                {"o": str(board.org_id), "b": str(board.id)},
            )
        ).scalar_one()
    )
    if seq < 1:
        raise ValueError("Task sequence must be a positive integer")
    return (seq, f"{board.prefix}-{seq}")


def normalize_state(state: str | None) -> str:
    s = (state or "ready").strip().lower()
    return s if s in PM_TASK_STATES else "ready"


def normalize_priority(priority: str | None) -> str:
    p = (priority or "none").strip().lower()
    return p if p in PM_TASK_PRIORITIES else "none"


TRIAGE_OUTCOMES = PM_TRIAGE_OUTCOMES
WORK_ITEM_CONTEXT_SECTIONS = (
    "Outcome",
    "Context",
    "Scope",
    "Acceptance criteria",
    "Inputs",
    "Constraints / approvals",
    "Dependencies / blockers",
    "Completion evidence",
)
CONTEXT_MEANINGLESS_CHARS = "-*#[] \t\n\r\x0b\x0c"
_CONTEXT_STRIP_TABLE = {ord(character): None for character in CONTEXT_MEANINGLESS_CHARS}


def missing_context_sections(description: str | None) -> list[str]:
    text_value = description or ""
    lower = text_value.lower()
    positions = {
        section: lower.find(f"## {section}".lower()) for section in WORK_ITEM_CONTEXT_SECTIONS
    }
    missing: list[str] = []
    for section, start in positions.items():
        if start < 0:
            missing.append(section)
            continue
        body_start = start + len(f"## {section}")
        later = [position for position in positions.values() if position > start]
        body_end = min(later) if later else len(text_value)
        body = text_value[body_start:body_end]
        meaningful = body.translate(_CONTEXT_STRIP_TABLE)
        if not meaningful or "TODO" in body.upper():
            missing.append(section)
    return missing


async def create_task(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    board: PmBoard,
    title: str,
    description: str | None = None,
    state: str = "ready",
    priority: str = "none",
    assignee_id: uuid.UUID | None = None,
    start_date: date | None = None,
    due_date: date | None = None,
    position: float | None = None,
    actor: str | None = None,
) -> PmTask:
    seq, identifier = await reserve_identifier(db, board)
    norm_state = normalize_state(state)
    if position is None:
        maxpos = (
            await db.execute(
                text(
                    "SELECT COALESCE(MAX(position), 0) FROM crm.pm_tasks WHERE org_id = :o AND board_id = :b AND state = :s"
                ),
                {"o": str(org_id), "b": str(board.id), "s": norm_state},
            )
        ).scalar_one()
        position = float(maxpos) + 1.0
    task = PmTask(
        org_id=org_id,
        board_id=board.id,
        seq=seq,
        identifier=identifier,
        title=title,
        description=description,
        state=norm_state,
        priority=normalize_priority(priority),
        assignee_id=assignee_id,
        start_date=start_date,
        due_date=due_date,
        position=position,
        completed_at=datetime.now(timezone.utc) if norm_state in ("done", "cancelled") else None,
        created_by=actor,
        updated_by=actor,
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)
    return task


async def set_task_labels(
    db: AsyncSession, org_id: uuid.UUID, task: PmTask, label_ids: list[uuid.UUID]
) -> None:
    valid = set(
        (
            await db.execute(
                select(PmLabel.id).where(PmLabel.org_id == org_id, PmLabel.id.in_(label_ids or []))
            )
        )
        .scalars()
        .all()
    )
    await db.execute(
        text("DELETE FROM crm.pm_task_labels WHERE org_id = :o AND task_id = :t"),
        {"o": str(org_id), "t": str(task.id)},
    )
    for lid in valid:
        db.add(PmTaskLabel(org_id=org_id, task_id=task.id, label_id=lid))
    await db.flush()


DESCRIPTION_PREVIEW_CHARS = 500
DESCRIPTION_MAX_BYTES = 64 * 1024
LIST_RESPONSE_BYTE_BUDGET = 1024 * 1024


def description_preview(description: str | None) -> tuple[str | None, int, bool]:
    if description is None:
        return (None, 0, False)
    stored_bytes = len(description.encode("utf-8"))
    if len(description) <= DESCRIPTION_PREVIEW_CHARS:
        return (description, stored_bytes, False)
    return (description[:DESCRIPTION_PREVIEW_CHARS], stored_bytes, True)


def description_limit_violation(
    description: str | None, *, stored: str | None = None
) -> str | None:
    if description is None:
        return None
    size = len(description.encode("utf-8"))
    if size <= DESCRIPTION_MAX_BYTES:
        return None
    stored_size = len(stored.encode("utf-8")) if stored else 0
    if stored_size > DESCRIPTION_MAX_BYTES and size <= stored_size:
        return None
    detail = f"description is {size} bytes, above the {DESCRIPTION_MAX_BYTES} byte limit"
    if stored_size > DESCRIPTION_MAX_BYTES:
        detail += f"; this task is grandfathered at {stored_size} bytes, so an edit may not make it larger"
    return detail


def payload_bytes(item: Any) -> int:
    return len(json.dumps(item, separators=(",", ":"), default=str).encode("utf-8"))


def _settle_response_bytes(report: dict[str, Any], envelope: Any, budget: int) -> None:
    for _ in range(6):
        size = payload_bytes(envelope)
        if size == report["response_bytes"]:
            break
        report["response_bytes"] = size
    report["over_budget"] = report["response_bytes"] > budget


def _budget_report(
    *, returned: int, available: int, response_bytes: int, budget: int
) -> dict[str, Any]:
    return {
        "returned": returned,
        "available": available,
        "response_bytes": response_bytes,
        "budget_bytes": budget,
        "truncated": returned < available,
        "over_budget": response_bytes > budget,
    }


def apply_byte_budget(
    items: list[dict[str, Any]], *, budget: int = LIST_RESPONSE_BYTE_BUDGET
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        candidate = [*kept, item]
        envelope = {
            "tasks": candidate,
            "truncation": _budget_report(
                returned=len(candidate), available=len(items), response_bytes=budget, budget=budget
            ),
        }
        if index > 0 and payload_bytes(envelope) > budget:
            break
        kept = candidate
    report = _budget_report(
        returned=len(kept), available=len(items), response_bytes=0, budget=budget
    )
    _settle_response_bytes(report, {"tasks": kept, "truncation": report}, budget)
    return (kept, report)


def apply_board_byte_budget(
    payload: dict[str, Any], *, budget: int = LIST_RESPONSE_BYTE_BUDGET
) -> dict[str, Any]:
    columns = payload.get("columns", [])
    available = sum((len(column["tasks"]) for column in columns))
    overhead = payload_bytes(
        {
            **payload,
            "columns": [{**column, "tasks": []} for column in columns],
            "truncation": _budget_report(
                returned=available, available=available, response_bytes=budget, budget=budget
            ),
        }
    )
    total = overhead
    returned = 0
    exhausted = False
    for column in columns:
        kept: list[dict[str, Any]] = []
        for item in column["tasks"]:
            if exhausted:
                break
            size = payload_bytes(item) + 1
            if returned and total + size > budget:
                exhausted = True
                break
            kept.append(item)
            total += size
            returned += 1
        column["tasks"] = kept
    payload["truncation"] = _budget_report(
        returned=returned, available=available, response_bytes=0, budget=budget
    )
    _settle_response_bytes(payload["truncation"], payload, budget)
    return payload


def _iso(d: datetime | date | None) -> str | None:
    return d.isoformat() if d is not None else None


def serialize_task(
    task: PmTask, *, label_ids: list[str] | None = None, include_description: bool = False
) -> dict[str, Any]:
    """Serialize one task, withholding the full body unless explicitly asked for."""
    preview, stored_bytes, preview_truncated = description_preview(task.description)
    payload: dict[str, Any] = {
        "id": str(task.id),
        "board_id": str(task.board_id),
        "seq": task.seq,
        "identifier": task.identifier,
        "title": task.title,
        "description_preview": preview,
        "description_bytes": stored_bytes,
        "description_truncated": preview_truncated,
        "context_ready": not missing_context_sections(task.description),
        "missing_context": missing_context_sections(task.description),
        "state": task.state,
        "priority": task.priority,
        "assignee_id": str(task.assignee_id) if task.assignee_id else None,
        "start_date": _iso(task.start_date),
        "due_date": _iso(task.due_date),
        "position": task.position,
        "label_ids": label_ids
        if label_ids is not None
        else [str(tl.label_id) for tl in task.labels or []],
        "created_by": task.created_by,
        "updated_by": task.updated_by,
        "created_at": _iso(task.created_at),
        "updated_at": _iso(task.updated_at),
        "completed_at": _iso(task.completed_at),
    }
    if include_description:
        payload["description"] = task.description
    return payload


def serialize_projected_task(row: Any, *, label_ids: list[str] | None = None) -> dict[str, Any]:
    missing = list(row.missing_context or [])
    return {
        "id": str(row.id),
        "board_id": str(row.board_id),
        "seq": row.seq,
        "identifier": row.identifier,
        "title": row.title,
        "description_preview": row.description_preview,
        "description_bytes": row.description_bytes,
        "description_truncated": row.description_truncated,
        "context_ready": not missing,
        "missing_context": missing,
        "state": row.state,
        "priority": row.priority,
        "assignee_id": str(row.assignee_id) if row.assignee_id else None,
        "start_date": _iso(row.start_date),
        "due_date": _iso(row.due_date),
        "position": row.position,
        "label_ids": label_ids or [],
        "created_by": row.created_by,
        "updated_by": row.updated_by,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "completed_at": _iso(row.completed_at),
    }


def serialize_label(label: PmLabel) -> dict[str, Any]:
    return {
        "id": str(label.id),
        "name": label.name,
        "color": label.color,
        "created_at": _iso(label.created_at),
    }


def serialize_board(board: PmBoard) -> dict[str, Any]:
    return {
        "id": str(board.id),
        "name": board.name,
        "prefix": board.prefix,
        "next_seq": board.next_seq,
        "is_default": board.is_default,
    }


_COLLECTION_SCALARS = (
    PmTask.id,
    PmTask.board_id,
    PmTask.seq,
    PmTask.identifier,
    PmTask.title,
    PmTask.state,
    PmTask.priority,
    PmTask.assignee_id,
    PmTask.start_date,
    PmTask.due_date,
    PmTask.position,
    PmTask.created_by,
    PmTask.updated_by,
    PmTask.created_at,
    PmTask.updated_at,
    PmTask.completed_at,
)


def missing_context_sql(body, body_chars, positions: list):
    terms = []
    for index, section in enumerate(WORK_ITEM_CONTEXT_SECTIONS):
        start = positions[index]
        header_length = len(f"## {section}")
        later = [
            case((positions[other] > start, positions[other]), else_=None)
            for other in range(len(WORK_ITEM_CONTEXT_SECTIONS))
            if other != index
        ]
        body_end = func.coalesce(func.least(*later), body_chars + 1)
        body_start = start + header_length
        section_body = func.substr(
            body, body_start, func.greatest(body_end - body_start, 0).cast(Integer)
        )
        terms.append(
            case(
                (
                    or_(
                        start == 0,
                        func.translate(section_body, CONTEXT_MEANINGLESS_CHARS, "") == "",
                        func.strpos(func.upper(section_body), "TODO") > 0,
                    ),
                    section,
                ),
                else_=None,
            )
        )
    return func.array_remove(pg_array(terms), None)


def projected_task_query(*predicates, order_by, limit: int | None = None):
    src = (
        select(
            *_COLLECTION_SCALARS,
            func.coalesce(PmTask.description, "").label("body"),
            PmTask.description.is_not(None).label("has_body"),
        )
        .where(*predicates)
        .subquery()
    )
    located = select(
        src,
        func.lower(src.c.body).label("lowered"),
        func.length(src.c.body).label("body_chars"),
        *[
            func.strpos(func.lower(src.c.body), f"## {section}".lower()).label(f"pos_{index}")
            for index, section in enumerate(WORK_ITEM_CONTEXT_SECTIONS)
        ],
    ).subquery()
    missing_context = missing_context_sql(
        located.c.body,
        located.c.body_chars,
        [located.c[f"pos_{index}"] for index in range(len(WORK_ITEM_CONTEXT_SECTIONS))],
    ).label("missing_context")
    stmt = select(
        *[located.c[column.key] for column in _COLLECTION_SCALARS],
        case(
            (located.c.has_body, func.left(located.c.body, DESCRIPTION_PREVIEW_CHARS)), else_=None
        ).label("description_preview"),
        func.octet_length(located.c.body).label("description_bytes"),
        (located.c.body_chars > DESCRIPTION_PREVIEW_CHARS).label("description_truncated"),
        missing_context,
    ).order_by(*[located.c[column.name] for column in order_by])
    return stmt.limit(limit) if limit is not None else stmt


async def load_label_ids(
    db: AsyncSession, org_id: uuid.UUID, task_ids: list[uuid.UUID]
) -> dict[str, list[str]]:
    if not task_ids:
        return {}
    rows = (
        await db.execute(
            select(PmTaskLabel.task_id, PmTaskLabel.label_id).where(
                PmTaskLabel.org_id == org_id, PmTaskLabel.task_id.in_(task_ids)
            )
        )
    ).all()
    grouped: dict[str, list[str]] = {}
    for task_id, label_id in rows:
        grouped.setdefault(str(task_id), []).append(str(label_id))
    return grouped


async def load_board_tasks(
    db: AsyncSession, org_id: uuid.UUID, board_id: uuid.UUID, *, extra_predicates: tuple = ()
) -> list:
    return list(
        (
            await db.execute(
                projected_task_query(
                    PmTask.org_id == org_id,
                    PmTask.board_id == board_id,
                    *extra_predicates,
                    order_by=(PmTask.position, PmTask.seq),
                )
            )
        ).all()
    )


async def load_board_task_entities(
    db: AsyncSession, org_id: uuid.UUID, board_id: uuid.UUID
) -> list[PmTask]:
    return list(
        (
            await db.execute(
                select(PmTask)
                .where(PmTask.org_id == org_id, PmTask.board_id == board_id)
                .options(selectinload(PmTask.labels))
                .order_by(PmTask.position, PmTask.seq)
            )
        )
        .scalars()
        .all()
    )


def build_kanban(
    board: PmBoard, tasks: list, label_ids: dict[str, list[str]] | None = None
) -> dict[str, Any]:
    by_state: dict[str, list[dict]] = {c: [] for c in PM_BOARD_COLUMNS}
    for t in tasks:
        by_state.setdefault(t.state, []).append(
            serialize_projected_task(t, label_ids=(label_ids or {}).get(str(t.id), []))
        )
    columns = [
        {"state": c, "count": len(by_state.get(c, [])), "tasks": by_state.get(c, [])}
        for c in PM_BOARD_COLUMNS
    ]
    return {"board": serialize_board(board), "columns": columns}
