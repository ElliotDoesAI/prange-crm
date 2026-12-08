from __future__ import annotations
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.creative import kb as kb_app
from src.services.creative._kb import _MAX_ARTICLE_CHARS, _MAX_UPLOAD_BYTES, ALLOWED_UPLOAD_EXTS

router = APIRouter(prefix="/kb", tags=["kb"])


class ArticleIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = ""
    status: str = "active"


class ScrapeIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    title: str | None = Field(default=None, max_length=255)
    status: str = "active"


class ArticleOut(BaseModel):
    id: uuid.UUID
    title: str
    content: str
    status: str
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class KbStatusOut(BaseModel):
    embedding_provider: str
    articles: int
    chunks: int


@router.get("/articles", response_model=list[ArticleOut])
async def list_articles(
    status: str | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[ArticleOut]:
    with http_errors():
        rows = await kb_app(bind_scope(db, org)).list(status)
    return [ArticleOut(**row) for row in rows]


@router.post(
    "/articles",
    response_model=ArticleOut,
    status_code=201,
    dependencies=[Depends(require_not_client)],
)
async def create_article(
    payload: ArticleIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ArticleOut:
    with http_errors():
        row = await kb_app(bind_scope(db, org)).create(
            title=payload.title, content=payload.content, status=payload.status
        )
    return ArticleOut(**row)


@router.get("/articles/{article_id}", response_model=ArticleOut)
async def get_article(
    article_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ArticleOut:
    with http_errors():
        row = await kb_app(bind_scope(db, org)).get(article_id)
    return ArticleOut(**row)


@router.put(
    "/articles/{article_id}", response_model=ArticleOut, dependencies=[Depends(require_not_client)]
)
async def update_article(
    article_id: uuid.UUID,
    payload: ArticleIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ArticleOut:
    with http_errors():
        row = await kb_app(bind_scope(db, org)).update(
            article_id, title=payload.title, content=payload.content, status=payload.status
        )
    return ArticleOut(**row)


@router.delete(
    "/articles/{article_id}", status_code=204, dependencies=[Depends(require_not_client)]
)
async def delete_article(
    article_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await kb_app(bind_scope(db, org)).delete(article_id)


@router.post(
    "/scrape",
    response_model=ArticleOut,
    status_code=201,
    dependencies=[Depends(require_not_client)],
)
async def scrape_url(
    payload: ScrapeIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ArticleOut:
    with http_errors():
        row = await kb_app(bind_scope(db, org)).scrape(
            url=payload.url, title=payload.title, status=payload.status
        )
    return ArticleOut(**row)


@router.post(
    "/articles/{article_id}/upload",
    response_model=ArticleOut,
    dependencies=[Depends(require_not_client)],
)
async def upload_article_file(
    article_id: uuid.UUID,
    file: UploadFile = File(...),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ArticleOut:
    name = (file.filename or "").lower()
    if name.endswith(".pdf"):
        raise HTTPException(
            status_code=415,
            detail="PDF upload not supported yet (no PDF parser installed); use .txt/.md",
        )
    if name and (not name.endswith(ALLOWED_UPLOAD_EXTS)):
        raise HTTPException(
            status_code=415,
            detail=f"only text/markdown uploads supported ({', '.join(ALLOWED_UPLOAD_EXTS)})",
        )
    raw = (await file.read())[:_MAX_UPLOAD_BYTES]
    text = raw.decode("utf-8", errors="replace").strip()[:_MAX_ARTICLE_CHARS]
    with http_errors():
        row = await kb_app(bind_scope(db, org)).replace_content(article_id, text)
    return ArticleOut(**row)


@router.get("/status", response_model=KbStatusOut)
async def kb_status(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> KbStatusOut:
    with http_errors():
        row = await kb_app(bind_scope(db, org)).status()
    return KbStatusOut(**row)


enforce_module(router, "settings")
