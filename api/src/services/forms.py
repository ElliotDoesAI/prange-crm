from __future__ import annotations
from html import escape
from src.core.models.suppression import ConsentRecord
from src.core.config import settings as product_settings
import secrets
import uuid
from datetime import datetime, timezone
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.models.crm import Contact
from src.core.models.marketing import Form, FormSubmission
from src.core.models.organization import Organization
from src.services import form_logic
from src.services.acquisition_channel import derive_channel
from src.services.automations import emit_event
from src.services.timeline import record

SLUG_PREFIX = "fm_"
_CONTACT_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "first_name": ("first_name", "firstname", "fname"),
    "last_name": ("last_name", "lastname", "lname"),
    "email": ("email", "email_address"),
    "phone": ("phone", "phone_number", "mobile"),
    "company": ("company", "business_name", "business"),
}


def mint_slug() -> str:
    return SLUG_PREFIX + secrets.token_urlsafe(12)


def _coerce(v) -> str:
    if isinstance(v, list):
        return ", ".join((str(x) for x in v))
    return "" if v is None else str(v)


def _pluck_contact_field(values: dict, hidden: set, aliases: tuple[str, ...]) -> str | None:
    for key in aliases:
        if key in hidden:
            continue
        v = values.get(key)
        s = _coerce(v).strip()
        if s:
            return s
    return None


def form_to_dict(f: Form) -> dict:
    return {
        "id": str(f.id),
        "org_id": str(f.org_id),
        "name": f.name,
        "slug": f.slug,
        "status": f.status,
        "schema": f.schema,
        "settings": f.settings,
        "view_count": f.view_count,
        "created_by": f.created_by,
        "updated_by": f.updated_by,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


def public_form_dict(f: Form) -> dict:
    settings = f.settings or {}
    thank_you = settings.get("thank_you") or form_logic.DEFAULT_SETTINGS["thank_you"]
    return {
        "id": str(f.id),
        "slug": f.slug,
        "name": f.name,
        "schema": f.schema,
        "submit_label": settings.get("submit_label") or "Submit",
        "honeypot": bool(settings.get("honeypot", True)),
        "thank_you": {
            "mode": thank_you.get("mode", "message"),
            "message": thank_you.get("message"),
            "redirect_url": thank_you.get("redirect_url"),
        },
    }


def submission_to_dict(s: FormSubmission) -> dict:
    return {
        "id": str(s.id),
        "form_id": str(s.form_id),
        "contact_id": str(s.contact_id) if s.contact_id else None,
        "data": s.data or {},
        "utm": s.utm or {},
        "page_url": s.page_url,
        "status": s.status,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def embed_snippets(form: Form) -> dict:
    app_base = (app_settings.app_base_url or "").rstrip("/")
    api_base = (app_settings.public_base_url or "").rstrip("/")
    hosted_url = f"{app_base}/forms/{form.slug}"
    iframe_snippet = f'<iframe src="{escape(hosted_url)}?embed=1" width="100%" height="700" style="border:0;" title="{escape(form.name)}"></iframe>'
    js_snippet = f'<script src="{escape(api_base)}/api/v1/public/forms/embed.js" data-crm-form="{escape(form.slug)}" data-height="700" async></script>'
    qr_url = f"{api_base}/api/v1/public/forms/{form.slug}/qr.svg"
    return {
        "hosted_url": hosted_url,
        "iframe_snippet": iframe_snippet,
        "js_snippet": js_snippet,
        "qr_url": qr_url,
    }


async def load_form(
    db: AsyncSession, form_id: uuid.UUID, org_id: uuid.UUID | None = None
) -> Form | None:
    stmt = select(Form).where(Form.id == form_id)
    if org_id is not None:
        stmt = stmt.where(Form.org_id == org_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def load_published_by_slug(db: AsyncSession, slug: str) -> Form | None:
    return (
        await db.execute(select(Form).where(Form.slug == slug, Form.status == "published"))
    ).scalar_one_or_none()


async def load_form_by_any_slug(db: AsyncSession, slug: str) -> Form | None:
    return (await db.execute(select(Form).where(Form.slug == slug))).scalar_one_or_none()


async def list_forms_with_counts(db: AsyncSession, org_id: uuid.UUID) -> list[dict]:
    counts_stmt = (
        select(FormSubmission.form_id, func.count(FormSubmission.id).label("cnt"))
        .where(FormSubmission.org_id == org_id, FormSubmission.status == "ok")
        .group_by(FormSubmission.form_id)
    )
    counts = {row.form_id: int(row.cnt) for row in (await db.execute(counts_stmt)).all()}
    forms = (
        (
            await db.execute(
                select(Form)
                .where(Form.org_id == org_id)
                .order_by(Form.created_at.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    out: list[dict] = []
    for f in forms:
        submissions = counts.get(f.id, 0)
        conversion = round(submissions / f.view_count * 100, 1) if f.view_count else 0.0
        row = form_to_dict(f)
        row.update({"submission_count": submissions, "conversion_rate": conversion})
        out.append(row)
    return out


async def form_analytics(db: AsyncSession, form: Form, *, days: int = 30) -> dict:
    from datetime import timedelta

    since = datetime.now(timezone.utc) - timedelta(days=days)
    total_submissions = int(
        await db.scalar(
            select(func.count(FormSubmission.id)).where(
                FormSubmission.form_id == form.id, FormSubmission.status == "ok"
            )
        )
        or 0
    )
    by_status = {
        row.status: int(row.cnt)
        for row in (
            await db.execute(
                select(FormSubmission.status, func.count(FormSubmission.id).label("cnt"))
                .where(FormSubmission.form_id == form.id, FormSubmission.created_at >= since)
                .group_by(FormSubmission.status)
            )
        ).all()
    }
    day_rows = (
        await db.execute(
            select(
                func.date_trunc("day", FormSubmission.created_at).label("day"),
                func.count(FormSubmission.id).label("cnt"),
            )
            .where(
                FormSubmission.form_id == form.id,
                FormSubmission.status == "ok",
                FormSubmission.created_at >= since,
            )
            .group_by(func.date_trunc("day", FormSubmission.created_at))
            .order_by(func.date_trunc("day", FormSubmission.created_at))
        )
    ).all()
    series = [{"day": row.day.date().isoformat(), "submissions": int(row.cnt)} for row in day_rows]
    conversion = round(total_submissions / form.view_count * 100, 1) if form.view_count else 0.0
    return {
        "view_count": form.view_count,
        "submission_count": total_submissions,
        "conversion_rate": conversion,
        "by_status": by_status,
        "series": series,
    }


async def list_submissions(
    db: AsyncSession,
    form_id: uuid.UUID,
    *,
    limit: int = 100,
    offset: int = 0,
    status: str | None = None,
) -> list[FormSubmission]:
    stmt = select(FormSubmission).where(FormSubmission.form_id == form_id)
    if status:
        stmt = stmt.where(FormSubmission.status == status)
    stmt = stmt.order_by(FormSubmission.created_at.desc()).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())


async def increment_view_count(db: AsyncSession, form: Form) -> None:
    await db.execute(update(Form).where(Form.id == form.id).values(view_count=Form.view_count + 1))


def _thank_you_response(settings: dict, submission: FormSubmission) -> dict:
    thank_you = settings.get("thank_you") or form_logic.DEFAULT_SETTINGS["thank_you"]
    is_redirect = thank_you.get("mode") == "redirect"
    return {
        "ok": True,
        "status": "ok",
        "contact_id": str(submission.contact_id) if submission.contact_id else None,
        "created": False,
        "message": None if is_redirect else thank_you.get("message"),
        "redirect_url": thank_you.get("redirect_url") if is_redirect else None,
    }


async def _last_submission_for_email(
    db: AsyncSession, form_id: uuid.UUID, email: str
) -> FormSubmission | None:
    return (
        await db.execute(
            select(FormSubmission)
            .join(Contact, Contact.id == FormSubmission.contact_id)
            .where(FormSubmission.form_id == form_id, Contact.email == email)
            .order_by(FormSubmission.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _maybe_notify_staff(db: AsyncSession, form: Form, submission: FormSubmission) -> str:
    settings = form.settings or {}
    emails = settings.get("notify_emails") or []
    if not emails:
        return "skipped"
    from src.services.lead_alerts import send_internal_email

    org = await db.get(Organization, form.org_id)
    if org is None:
        return "skipped"
    readable = form_logic.readable_values(form.schema or {}, submission.data or {})
    lines = "\n".join((f"{k}: {v}" for k, v in readable.items())) or "(no fields captured)"
    subject = f"New form submission: {form.name}"
    body = f'A new lead submitted "{form.name}".\n\n{lines}\n\n - {product_settings.app_name}'
    return await send_internal_email(db, org=org, recipients=emails, subject=subject, body=body)


def _consent_for_submission(form, submission, contact, values, hidden):
    fields = form_logic.all_fields(form.schema or {})
    for field in fields:
        key = field.get("key")
        channel = field.get("consent_channel")
        if field.get("type") != "consent" or channel not in ("sms", "email") or key in hidden:
            continue
        if values.get(key) is not True and values.get(key) != "true":
            continue
        kind = "phone" if channel == "sms" else "email"
        destination = getattr(contact, kind)
        if not destination or not any(
            f.get("type") == kind
            and f.get("key") in _CONTACT_FIELD_ALIASES[kind]
            and f["key"] not in hidden
            and values.get(f["key"]) == destination
            for f in fields
        ):
            continue
        label = (
            "I agree to receive text messages." if channel == "sms" else "I agree to receive email."
        )
        wording = f"{label} {field.get('consent_text') or field.get('label') or ''}".strip()
        yield ConsentRecord(
            org_id=form.org_id,
            contact_id=contact.id,
            channel=channel,
            status="granted",
            source="form",
            actor="contact",
            meta={
                "form_id": str(form.id),
                "submission_id": str(submission.id),
                "field": key,
                "destination": destination,
                "wording": wording,
            },
        )


async def submit(
    db: AsyncSession,
    form: Form,
    *,
    values: dict,
    utm: dict | None,
    page_url: str | None,
    hp: str | None,
) -> dict:
    org_id = form.org_id
    settings = form.settings or {}
    schema = form.schema or {}
    values = values or {}
    if form_logic.is_honeypot_filled(hp):
        submission = FormSubmission(
            org_id=org_id,
            form_id=form.id,
            data=values,
            utm=utm or None,
            page_url=page_url,
            status="spam",
        )
        db.add(submission)
        await db.flush()
        return _thank_you_response(settings, submission)
    logic_result = form_logic.evaluate_logic(schema, values)
    hidden = logic_result["hidden"]
    if logic_result["disqualified"]:
        submission = FormSubmission(
            org_id=org_id,
            form_id=form.id,
            data=values,
            utm=utm or None,
            page_url=page_url,
            status="disqualified",
        )
        db.add(submission)
        await db.flush()
        message = (
            logic_result["message"]
            or settings.get("disqualify_message")
            or form_logic.DEFAULT_SETTINGS["disqualify_message"]
        )
        return {
            "ok": True,
            "status": "disqualified",
            "contact_id": None,
            "created": False,
            "message": message,
            "redirect_url": None,
        }
    email = _pluck_contact_field(values, hidden, _CONTACT_FIELD_ALIASES["email"])
    phone = _pluck_contact_field(values, hidden, _CONTACT_FIELD_ALIASES["phone"])
    first_name = _pluck_contact_field(values, hidden, _CONTACT_FIELD_ALIASES["first_name"])
    last_name = _pluck_contact_field(values, hidden, _CONTACT_FIELD_ALIASES["last_name"])
    company = _pluck_contact_field(values, hidden, _CONTACT_FIELD_ALIASES["company"])
    dup_window = settings.get(
        "duplicate_window_min", form_logic.DEFAULT_SETTINGS["duplicate_window_min"]
    )
    if email and dup_window:
        last = await _last_submission_for_email(db, form.id, email)
        now = datetime.now(timezone.utc)
        if last is not None and form_logic.within_duplicate_window(
            last.created_at, now, dup_window
        ):
            submission = FormSubmission(
                org_id=org_id,
                form_id=form.id,
                contact_id=last.contact_id,
                data=values,
                utm=utm or None,
                page_url=page_url,
                status="duplicate",
            )
            db.add(submission)
            await db.flush()
            if last.contact_id:
                previous = await db.scalar(
                    select(Contact).where(Contact.id == last.contact_id, Contact.org_id == org_id)
                )
                if previous is not None:
                    db.add_all(
                        list(_consent_for_submission(form, submission, previous, values, hidden))
                    )
                    await db.flush()
            return _thank_you_response(settings, submission)
    submission = FormSubmission(
        org_id=org_id,
        form_id=form.id,
        data=values,
        utm=utm or None,
        page_url=page_url,
        status="ok",
    )
    db.add(submission)
    await db.flush()
    contact: Contact | None = None
    created = False
    if phone or email:
        if phone:
            contact = (
                await db.execute(
                    select(Contact).where(Contact.org_id == org_id, Contact.phone == phone)
                )
            ).scalar_one_or_none()
        if contact is None and email:
            contact = (
                await db.execute(
                    select(Contact).where(Contact.org_id == org_id, Contact.email == email)
                )
            ).scalar_one_or_none()
        readable = form_logic.readable_values(schema, values)
        base_tags = {*(settings.get("tags") or []), "form-lead"}
        merged_utm = dict(utm or {})
        if contact is None:
            contact = Contact(
                org_id=org_id,
                first_name=first_name or None,
                last_name=last_name or None,
                phone=phone or None,
                email=email or None,
                company=company or None,
                source="form",
                attribution=merged_utm or None,
                acquisition_channel=derive_channel(
                    source="form", attribution=merged_utm, custom=None
                ),
                custom=readable,
                tags=sorted(base_tags),
                created_by="system",
                updated_by="system",
            )
            db.add(contact)
            await db.flush()
            created = True
        else:
            if first_name and (not contact.first_name):
                contact.first_name = first_name
            if last_name and (not contact.last_name):
                contact.last_name = last_name
            if email and (not contact.email):
                contact.email = email
            if phone and (not contact.phone):
                contact.phone = phone
            if company and (not contact.company):
                contact.company = company
            merged_custom = dict(contact.custom or {})
            merged_custom.update(readable)
            contact.custom = merged_custom
            contact.tags = sorted({*(contact.tags or []), *base_tags})
            contact.updated_by = "system"
            await db.flush()
        submission.contact_id = contact.id
        db.add_all(list(_consent_for_submission(form, submission, contact, values, hidden)))
        await db.flush()
        await record(
            db,
            org_id=org_id,
            contact_id=contact.id,
            kind="form_submitted",
            body=f"Form submitted: {form.name}",
            actor="system",
            meta={
                "form_id": str(form.id),
                "form_name": form.name,
                "submission_id": str(submission.id),
                "fields": readable,
            },
        )
        await emit_event(
            db,
            org_id=org_id,
            event="form_submitted",
            data={
                "contact_id": str(contact.id),
                "form_id": str(form.id),
                "form_name": form.name,
                "submission_id": str(submission.id),
                **readable,
                **merged_utm,
            },
        )
        if created:
            await emit_event(
                db,
                org_id=org_id,
                event="lead_created",
                data={
                    "contact_id": str(contact.id),
                    "first_name": contact.first_name,
                    "last_name": contact.last_name,
                    "phone": contact.phone,
                    "email": contact.email,
                    "source": "form",
                    "form_id": str(form.id),
                    "form_name": form.name,
                },
            )
    await _maybe_notify_staff(db, form, submission)
    thank_you = settings.get("thank_you") or form_logic.DEFAULT_SETTINGS["thank_you"]
    is_redirect = thank_you.get("mode") == "redirect"
    return {
        "ok": True,
        "status": "ok",
        "contact_id": str(contact.id) if contact else None,
        "created": created,
        "message": None if is_redirect else thank_you.get("message"),
        "redirect_url": thank_you.get("redirect_url") if is_redirect else None,
    }
