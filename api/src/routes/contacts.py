import uuid
from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.crm import Contact
from src.routes._http import bind_scope, http_errors
from src.services import contact_filters as cf
from src.services.customer_relationships import contacts as contact_app

router = APIRouter(prefix="/contacts", tags=["contacts"])


class OwnerSummary(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    name: str | None


class ContactSummary(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    first_name: str | None
    last_name: str | None
    full_name: str
    phone: str | None
    email: str | None
    company: str | None
    tags: list | None
    dnc: bool
    owner: OwnerSummary | None = None
    created_by: str | None = None
    updated_by: str | None = None
    created_at: str | None


class ContactDetail(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    first_name: str | None
    last_name: str | None
    full_name: str
    phone: str | None
    email: str | None
    company: str | None
    source: str | None
    tags: list | None
    custom: dict | None
    dnc: bool
    assigned_to: uuid.UUID | None
    notes: str | None
    created_by: str | None = None
    updated_by: str | None = None
    created_at: str | None
    updated_at: str | None


class ContactList(BaseModel):
    contacts: list[ContactSummary]
    total: int
    limit: int
    offset: int


class ContactCreate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    email: str | None = None
    company: str | None = None
    source: str | None = None
    tags: list | None = None
    assigned_to: uuid.UUID | None = None
    notes: str | None = None


class ContactUpdate(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    email: str | None = None
    company: str | None = None
    source: str | None = None
    tags: list | None = None
    assigned_to: uuid.UUID | None = None
    notes: str | None = None
    dnc: bool | None = None


def _summary(contact: Contact, owners: dict | None = None) -> ContactSummary:
    owner = None
    if contact.assigned_to is not None and owners is not None:
        if contact.assigned_to in owners:
            owner = OwnerSummary(id=contact.assigned_to, name=owners[contact.assigned_to])
    return ContactSummary(
        id=contact.id,
        first_name=contact.first_name,
        last_name=contact.last_name,
        full_name=contact.full_name,
        phone=contact.phone,
        email=contact.email,
        company=contact.company,
        tags=contact.tags or [],
        dnc=contact.dnc,
        owner=owner,
        created_by=contact.created_by,
        updated_by=contact.updated_by,
        created_at=contact.created_at.isoformat() if contact.created_at else None,
    )


def _detail(contact: Contact) -> ContactDetail:
    return ContactDetail(
        id=contact.id,
        first_name=contact.first_name,
        last_name=contact.last_name,
        full_name=contact.full_name,
        phone=contact.phone,
        email=contact.email,
        company=contact.company,
        source=contact.source,
        tags=contact.tags or [],
        custom=contact.custom,
        dnc=contact.dnc,
        assigned_to=contact.assigned_to,
        notes=contact.notes,
        created_by=contact.created_by,
        updated_by=contact.updated_by,
        created_at=contact.created_at.isoformat() if contact.created_at else None,
        updated_at=contact.updated_at.isoformat() if contact.updated_at else None,
    )


@router.get("", response_model=ContactList)
async def list_contacts(
    q: str | None = Query(default=None, description="Case-insensitive search term"),
    tag: str | None = Query(default=None, description="Filter by exact tag"),
    company: str | None = Query(
        default=None, description="Exact company match (case-insensitive, trimmed); not a broad q"
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ContactList:
    with http_errors():
        page = await contact_app(bind_scope(db, org)).list(
            q=q, tag=tag, company=company, limit=limit, offset=offset
        )
    return ContactList(
        contacts=[_summary(contact, page.owners) for contact in page.contacts],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=ContactDetail, status_code=status.HTTP_201_CREATED)
async def create_contact(
    body: ContactCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> ContactDetail:
    with http_errors():
        contact = await contact_app(bind_scope(db, org, actor_override=x_actor)).create(
            body.model_dump()
        )
    return _detail(contact)


class ImportResult(BaseModel):
    total_rows: int
    created: int
    updated: int
    skipped: int
    errors: list[dict]


@router.post("/import", response_model=ImportResult)
async def import_contacts_csv(
    file: UploadFile = File(...),
    mapping: str = Form(...),
    tags: str = Form(default="[]"),
    source: str = Form(default="csv_import"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ImportResult:
    raw = await file.read()
    with http_errors():
        result = await contact_app(bind_scope(db, org)).import_csv(
            raw=raw, mapping=mapping, tags=tags, source=source
        )
    return ImportResult(
        total_rows=result.total_rows,
        created=result.created,
        updated=result.updated,
        skipped=result.skipped,
        errors=result.errors,
    )


class ContactSearchRequest(BaseModel):
    query: dict | None = None
    q: str | None = None
    company: str | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


@router.post("/search", response_model=ContactList)
async def search_contacts(
    body: ContactSearchRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ContactList:
    with http_errors():
        page = await contact_app(bind_scope(db, org)).search(
            query=body.query, q=body.q, company=body.company, limit=body.limit, offset=body.offset
        )
    return ContactList(
        contacts=[_summary(contact, page.owners) for contact in page.contacts],
        total=page.total,
        limit=body.limit,
        offset=body.offset,
    )


class SavedViewsBody(BaseModel):
    views: list = Field(default_factory=list)
    expected_revision: str | None = None


@router.get("/views")
async def get_contact_views(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    views = contact_app(bind_scope(db, org)).saved_views()
    return {"views": views, "revision": cf.views_revision(views)}


@router.put("/views")
async def put_contact_views(
    body: SavedViewsBody,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        views, revision = await contact_app(bind_scope(db, org)).replace_saved_views(
            body.views, expected_revision=body.expected_revision
        )
    return {"views": views, "revision": revision}


class OpportunitySummary(BaseModel):
    id: uuid.UUID
    title: str | None
    value: float | None
    status: str
    stage_name: str | None


@router.get("/{contact_id}/opportunities", response_model=list[OpportunitySummary])
async def list_contact_opportunities(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[OpportunitySummary]:
    with http_errors():
        rows = await contact_app(bind_scope(db, org)).opportunities(contact_id)
    return [
        OpportunitySummary(
            id=opportunity.id,
            title=opportunity.title,
            value=float(opportunity.value) if opportunity.value is not None else None,
            status=opportunity.status,
            stage_name=stage_name,
        )
        for opportunity, stage_name in rows
    ]


@router.get("/{contact_id}", response_model=ContactDetail)
async def get_contact(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ContactDetail:
    with http_errors():
        contact = await contact_app(bind_scope(db, org)).get(contact_id)
    return _detail(contact)


@router.patch("/{contact_id}", response_model=ContactDetail)
async def update_contact(
    contact_id: uuid.UUID,
    body: ContactUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> ContactDetail:
    with http_errors():
        contact = await contact_app(bind_scope(db, org, actor_override=x_actor)).update(
            contact_id, body.model_dump(exclude_unset=True)
        )
    return _detail(contact)


@router.delete("/{contact_id}")
async def delete_contact(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await contact_app(bind_scope(db, org)).delete(contact_id)
    return {"deleted": True, "id": str(contact_id)}


from src.core.permissions import enforce_client_wall, enforce_module

enforce_module(router, "contacts", read_posts={"/search"})
enforce_client_wall(router, allow={"", "/import", "/views", "/search"})
