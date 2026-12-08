from __future__ import annotations
import re
import uuid
from typing import Any
from sqlalchemy import func, select
from src.core.models.kb import KB_ARTICLE_STATUSES, KbArticle, KbChunk
from src.core.scope import Scope
from src.services import kb as kb_service
from src.services._errors import BadGateway, InvalidInput, NotFound
from src.services.url_guard import UnsafeUrlError, safe_get

_MAX_FETCH_BYTES = 2000000
_MAX_UPLOAD_BYTES = 2000000
_MAX_ARTICLE_CHARS = 200000
ALLOWED_UPLOAD_EXTS = (".txt", ".md", ".markdown", ".text")


def html_to_text(html: str) -> str:
    html = re.sub("(?is)<(script|style|noscript)\\b.*?</\\1>", " ", html)
    html = re.sub("(?is)<br\\s*/?>", "\n", html)
    html = re.sub("(?is)</(p|div|li|h[1-6]|tr|section|article)>", "\n", html)
    text = re.sub("(?s)<[^>]+>", " ", html)
    for ent, ch in (
        ("&amp;", "&"),
        ("&lt;", "<"),
        ("&gt;", ">"),
        ("&quot;", '"'),
        ("&#39;", "'"),
        ("&nbsp;", " "),
    ):
        text = text.replace(ent, ch)
    text = re.sub("[ \\t]+", " ", text)
    text = re.sub("\\n\\s*\\n\\s*\\n+", "\n\n", text)
    return text.strip()


def title_from_html(html: str, fallback: str) -> str:
    match = re.search("(?is)<title[^>]*>(.*?)</title>", html)
    if match:
        title = re.sub("\\s+", " ", match.group(1)).strip()
        if title:
            return title[:255]
    return fallback[:255]


class KbWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _validate_status(self, status: str) -> str:
        if status not in KB_ARTICLE_STATUSES:
            raise InvalidInput(f"status must be one of {KB_ARTICLE_STATUSES}")
        return status

    async def _chunk_count(self, article_id: uuid.UUID) -> int:
        return int(
            (
                await self.db.execute(
                    select(func.count())
                    .select_from(KbChunk)
                    .where(KbChunk.article_id == article_id)
                )
            ).scalar_one()
        )

    def _view(self, article: KbArticle, chunk_count: int) -> dict[str, Any]:
        return {
            "id": article.id,
            "title": article.title,
            "content": article.content,
            "status": article.status,
            "chunk_count": chunk_count,
            "created_at": article.created_at,
            "updated_at": article.updated_at,
        }

    async def list(self, status: str | None) -> list[dict[str, Any]]:
        stmt = select(KbArticle).where(KbArticle.org_id == self.scope.organization_id)
        if status:
            stmt = stmt.where(KbArticle.status == self._validate_status(status))
        stmt = stmt.order_by(KbArticle.updated_at.desc())
        rows = (await self.db.execute(stmt)).scalars().all()
        return [self._view(row, await self._chunk_count(row.id)) for row in rows]

    async def create(self, *, title: str, content: str, status: str) -> dict[str, Any]:
        self._validate_status(status)
        article = KbArticle(
            org_id=self.scope.organization_id, title=title.strip(), content=content, status=status
        )
        self.db.add(article)
        await self.db.flush()
        await self.db.refresh(article)
        index = await kb_service.index_article(self.db, article)
        return self._view(article, index["chunks"])

    async def get(self, article_id: uuid.UUID) -> dict[str, Any]:
        article = await kb_service.get_article(
            self.db, org_id=self.scope.organization_id, article_id=article_id
        )
        if not article:
            raise NotFound("article not found")
        return self._view(article, await self._chunk_count(article.id))

    async def update(
        self, article_id: uuid.UUID, *, title: str, content: str, status: str
    ) -> dict[str, Any]:
        self._validate_status(status)
        article = await kb_service.get_article(
            self.db, org_id=self.scope.organization_id, article_id=article_id
        )
        if not article:
            raise NotFound("article not found")
        article.title = title.strip()
        article.content = content
        article.status = status
        await self.db.flush()
        await self.db.refresh(article)
        index = await kb_service.index_article(self.db, article)
        return self._view(article, index["chunks"])

    async def delete(self, article_id: uuid.UUID) -> None:
        article = await kb_service.get_article(
            self.db, org_id=self.scope.organization_id, article_id=article_id
        )
        if not article:
            raise NotFound("article not found")
        await self.db.delete(article)
        await self.db.flush()

    async def scrape(self, *, url: str, title: str | None, status: str) -> dict[str, Any]:
        self._validate_status(status)
        cleaned = url.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            raise InvalidInput("url must be http(s)")
        try:
            resp = await safe_get(
                cleaned, timeout=15.0, headers={"User-Agent": "Knowledge-base/1.0"}
            )
        except UnsafeUrlError as exc:
            raise InvalidInput(f"url not allowed: {exc}") from exc
        except Exception as exc:
            raise BadGateway(f"fetch failed: {str(exc)[:160]}") from exc
        if resp.status_code >= 400:
            raise BadGateway(f"fetch http_{resp.status_code}")
        raw = resp.content[:_MAX_FETCH_BYTES]
        try:
            html = raw.decode(resp.encoding or "utf-8", errors="replace")
        except (LookupError, UnicodeDecodeError):
            html = raw.decode("utf-8", errors="replace")
        ctype = (resp.headers.get("content-type") or "").lower()
        if "html" in ctype or "<html" in html[:2000].lower():
            text = html_to_text(html)
            resolved_title = title or title_from_html(html, cleaned)
        else:
            text = html.strip()
            resolved_title = title or cleaned
        text = text[:_MAX_ARTICLE_CHARS]
        if not text:
            raise InvalidInput("no extractable text at url")
        return await self.create(
            title=(resolved_title or cleaned).strip()[:255], content=text, status=status
        )

    async def replace_content(self, article_id: uuid.UUID, text: str) -> dict[str, Any]:
        article = await kb_service.get_article(
            self.db, org_id=self.scope.organization_id, article_id=article_id
        )
        if not article:
            raise NotFound("article not found")
        if not text:
            raise InvalidInput("empty file")
        article.content = text[:_MAX_ARTICLE_CHARS]
        await self.db.flush()
        await self.db.refresh(article)
        index = await kb_service.index_article(self.db, article)
        return self._view(article, index["chunks"])

    async def status(self) -> dict[str, Any]:
        articles = int(
            (
                await self.db.execute(
                    select(func.count())
                    .select_from(KbArticle)
                    .where(KbArticle.org_id == self.scope.organization_id)
                )
            ).scalar_one()
        )
        chunks = int(
            (
                await self.db.execute(
                    select(func.count())
                    .select_from(KbChunk)
                    .where(KbChunk.org_id == self.scope.organization_id)
                )
            ).scalar_one()
        )
        return {
            "embedding_provider": kb_service.embedding_provider(),
            "articles": articles,
            "chunks": chunks,
        }
