from __future__ import annotations
import logging
import re
import uuid
from typing import Any
import httpx
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.kb import KbArticle, KbChunk

logger = logging.getLogger(__name__)
EMBEDDING_DIMENSIONS = 1536
_MAX_CHUNK_SIZE = 1400
_MIN_CHUNK_SIZE = 80
_EMBED_TIMEOUT = httpx.Timeout(30.0)
_STRUCTURAL_PATTERNS = ("\\n#{1,6}\\s", "\\n\\n+", "\\n(?=[-*•]\\s)", "\\n")
_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "but",
        "if",
        "to",
        "of",
        "in",
        "on",
        "for",
        "is",
        "are",
        "was",
        "were",
        "be",
        "do",
        "does",
        "did",
        "you",
        "your",
        "we",
        "our",
        "i",
        "it",
        "this",
        "that",
        "with",
        "what",
        "how",
        "can",
        "will",
        "would",
        "should",
        "have",
        "has",
        "had",
        "at",
        "by",
        "as",
        "from",
    }
)


def chunk_article(*, title: str, content: str) -> list[str]:
    title = (title or "").strip()
    content = str(content or "")
    title_prefix = f"Article: {title}\n\n" if title else ""
    effective_max = max(_MIN_CHUNK_SIZE, _MAX_CHUNK_SIZE - len(title_prefix))
    sections = _split_into_sections(content, effective_max)
    chunks = [
        f"{title_prefix}{section}"
        for section in sections
        if len(section.strip()) >= _MIN_CHUNK_SIZE
    ]
    if not chunks and content.strip():
        return [f"{title_prefix}{content.strip()}"]
    return chunks


def _split_on_pattern(text_in: str, pattern: str) -> list[str]:
    parts = re.split(f"({pattern})", text_in)
    if len(parts) <= 1:
        return [text_in]
    result = [parts[0]]
    for index in range(1, len(parts), 2):
        delimiter = parts[index]
        body = parts[index + 1] if index + 1 < len(parts) else ""
        result.append(delimiter + body)
    return [p for p in result if p.strip()]


def _char_split_at_word(text_in: str, max_size: int, overlap: int = 50) -> list[str]:
    max_size = max(1, max_size)
    overlap = min(overlap, max_size - 1) if max_size > 1 else 0
    chunks: list[str] = []
    start = 0
    while start < len(text_in):
        end = start + max_size
        if end >= len(text_in):
            chunks.append(text_in[start:])
            break
        boundary = text_in.rfind(" ", start, end)
        if boundary == -1 or boundary <= start:
            boundary = end
        chunks.append(text_in[start:boundary])
        start = max(boundary - overlap, start + 1)
    return [c.strip() for c in chunks if c.strip()]


def _merge_and_split(pieces: list[str], max_size: int) -> list[str]:
    result: list[str] = []
    current = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        candidate = (current + "\n\n" + piece).strip() if current else piece
        if len(candidate) <= max_size:
            current = candidate
            continue
        if current:
            result.append(current)
        if len(piece) > max_size:
            result.extend(_split_into_sections(piece, max_size))
            current = ""
        else:
            current = piece
    if current:
        result.append(current)
    return result


def _split_into_sections(text_in: str, max_size: int) -> list[str]:
    text_in = text_in.strip()
    if not text_in:
        return []
    if len(text_in) <= max_size:
        return [text_in]
    for pattern in _STRUCTURAL_PATTERNS:
        pieces = _split_on_pattern(text_in, pattern)
        if len(pieces) > 1:
            return _merge_and_split(pieces, max_size)
    return _char_split_at_word(text_in, max_size)


def embedding_mismatch_reason() -> str | None:
    provider = (settings.kb_embedding_provider or "none").strip().lower()
    base = (settings.azure_openai_base_url or "").lower()
    if provider == "azure" and "openrouter.ai" in base:
        return "kb_embedding_refused: azure header cannot call OpenRouter"
    return None


def embedding_provider() -> str:
    if embedding_mismatch_reason():
        logger.error(embedding_mismatch_reason())
        return "none"
    provider = (settings.kb_embedding_provider or "none").strip().lower()
    if (
        provider == "azure"
        and settings.azure_openai_api_key
        and settings.kb_azure_embedding_deployment
    ):
        return "azure"
    if provider == "gemini" and settings.gemini_api_key:
        return "gemini"
    return "none"


async def embed_texts(texts: list[str]) -> list[list[float]] | None:
    if not texts:
        return []
    provider = embedding_provider()
    if provider == "none":
        return None
    try:
        if provider == "azure":
            return await _embed_azure(texts)
        if provider == "gemini":
            return await _embed_gemini(texts)
    except Exception as exc:
        logger.warning("kb.embed_failed provider=%s err=%s", provider, str(exc)[:200])
    return None


async def _embed_azure(texts: list[str]) -> list[list[float]]:
    url = f"{settings.azure_openai_base_url.rstrip('/')}/embeddings"
    body = {"model": settings.kb_azure_embedding_deployment, "input": texts}
    async with httpx.AsyncClient(timeout=_EMBED_TIMEOUT) as http:
        resp = await http.post(
            url,
            headers={"api-key": settings.azure_openai_api_key, "Content-Type": "application/json"},
            json=body,
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"kb.provider_error status={resp.status_code}")
    data = resp.json()
    rows = sorted(data.get("data") or [], key=lambda d: d.get("index", 0))
    out = [list(map(float, r.get("embedding") or [])) for r in rows]
    _validate_dims(out)
    return out


async def _embed_gemini(texts: list[str]) -> list[list[float]]:
    model = settings.kb_gemini_embedding_model
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents?key={settings.gemini_api_key}"
    body = {
        "requests": [
            {
                "model": f"models/{model}",
                "content": {"parts": [{"text": t}]},
                "outputDimensionality": EMBEDDING_DIMENSIONS,
            }
            for t in texts
        ]
    }
    async with httpx.AsyncClient(timeout=_EMBED_TIMEOUT) as http:
        resp = await http.post(url, json=body)
    if resp.status_code >= 400:
        raise RuntimeError(f"kb.provider_error status={resp.status_code}")
    data = resp.json()
    out = [list(map(float, e.get("values") or [])) for e in data.get("embeddings") or []]
    _validate_dims(out)
    return out


def _validate_dims(vectors: list[list[float]]) -> None:
    for v in vectors:
        if len(v) != EMBEDDING_DIMENSIONS:
            raise RuntimeError(
                f"embedding dim mismatch: got {len(v)}, expected {EMBEDDING_DIMENSIONS}"
            )


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join((repr(float(x)) for x in vec)) + "]"


async def index_article(db: AsyncSession, article: KbArticle) -> dict[str, Any]:
    await db.execute(delete(KbChunk).where(KbChunk.article_id == article.id))
    chunks = (
        chunk_article(title=article.title, content=article.content)
        if article.status == "active"
        else []
    )
    if not chunks:
        await db.flush()
        return {"chunks": 0, "embedded": False}
    embeddings = await embed_texts(chunks)
    embedded = embeddings is not None and len(embeddings) == len(chunks)
    for idx, chunk_text in enumerate(chunks):
        chunk_id = uuid.uuid4()
        if embedded:
            vec_lit = _vector_literal(embeddings[idx])
            await db.execute(
                text(
                    "\n                    INSERT INTO crm.kb_chunks\n                        (id, article_id, org_id, chunk_index, content, embedding)\n                    VALUES\n                        (:id, :article_id, :org_id, :chunk_index, :content,\n                         CAST(:embedding AS vector))\n                    "
                ),
                {
                    "id": chunk_id,
                    "article_id": article.id,
                    "org_id": article.org_id,
                    "chunk_index": idx,
                    "content": chunk_text,
                    "embedding": vec_lit,
                },
            )
        else:
            db.add(
                KbChunk(
                    id=chunk_id,
                    article_id=article.id,
                    org_id=article.org_id,
                    chunk_index=idx,
                    content=chunk_text,
                )
            )
    await db.flush()
    logger.info(
        "kb.indexed article=%s org=%s chunks=%d embedded=%s provider=%s",
        article.id,
        article.org_id,
        len(chunks),
        embedded,
        embedding_provider(),
    )
    return {"chunks": len(chunks), "embedded": embedded}


def _keywords(query: str) -> list[str]:
    toks = re.findall("[a-zA-Z0-9]+", (query or "").lower())
    return [t for t in toks if len(t) > 2 and t not in _STOPWORDS]


async def retrieve(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    query: str,
    match_count: int = 6,
    min_similarity: float = 0.3,
) -> list[dict[str, Any]]:
    query = (query or "").strip()
    if not query:
        return []
    if embedding_provider() != "none":
        vecs = await embed_texts([query])
        if vecs:
            try:
                rows = (
                    await db.execute(
                        text(
                            "\n                            SELECT title, content, similarity\n                              FROM crm.match_kb_chunks(\n                                  :org_id, CAST(:q AS vector),\n                                  :match_count, :min_similarity)\n                            "
                        ),
                        {
                            "org_id": org_id,
                            "q": _vector_literal(vecs[0]),
                            "match_count": match_count,
                            "min_similarity": min_similarity,
                        },
                    )
                ).all()
                if rows:
                    boosted = _keyword_boost(query, rows)
                    return [
                        {"title": t, "content": c, "similarity": float(s), "source": "vector"}
                        for t, c, s in boosted
                    ]
            except Exception as exc:
                logger.warning("kb.vector_retrieve_failed org=%s err=%s", org_id, str(exc)[:200])
    return await _keyword_retrieve(db, org_id=org_id, query=query, match_count=match_count)


def _keyword_boost(query: str, rows: list) -> list:
    kws = set(_keywords(query))
    if not kws:
        return rows

    def score(row) -> float:
        _title, content, sim = row
        overlap = len(kws & set(_keywords(content)))
        return float(sim) + min(overlap, 5) * 0.01

    return sorted(rows, key=score, reverse=True)


async def _keyword_retrieve(
    db: AsyncSession, *, org_id: uuid.UUID, query: str, match_count: int
) -> list[dict[str, Any]]:
    kws = _keywords(query)
    if not kws:
        return []
    ts_query = " | ".join(kws)
    try:
        rows = (
            await db.execute(
                text(
                    "\n                    SELECT a.title, c.content,\n                           ts_rank(\n                               to_tsvector('english', c.content),\n                               to_tsquery('english', :tsq)\n                           ) AS rank,\n                           (CASE WHEN strpos(lower(c.content), lower(:raw)) > 0 THEN 1.0 ELSE 0.0 END) AS trgm\n                      FROM crm.kb_chunks c\n                      JOIN crm.kb_articles a ON a.id = c.article_id\n                     WHERE c.org_id = :org_id\n                       AND a.status = 'active'\n                       AND (\n                           to_tsvector('english', c.content)\n                               @@ to_tsquery('english', :tsq)\n                           OR strpos(lower(c.content), lower(:raw)) > 0\n                       )\n                     ORDER BY (\n                         ts_rank(\n                             to_tsvector('english', c.content),\n                             to_tsquery('english', :tsq)\n                         ) + (CASE WHEN strpos(lower(c.content), lower(:raw)) > 0 THEN 1.0 ELSE 0.0 END)\n                     ) DESC\n                     LIMIT :match_count\n                    "
                ),
                {"org_id": org_id, "tsq": ts_query, "raw": query, "match_count": match_count},
            )
        ).all()
    except Exception as exc:
        logger.warning("kb.keyword_retrieve_failed org=%s err=%s", org_id, str(exc)[:200])
        return []
    return [
        {
            "title": t,
            "content": c,
            "similarity": float(rank or 0.0) + float(trgm or 0.0),
            "source": "keyword",
        }
        for t, c, rank, trgm in rows
    ]


def compile_retrieved(hits: list[dict[str, Any]], *, max_chars: int = 1800) -> str:
    if not hits:
        return ""
    out: list[str] = []
    used = 0
    seen: set[str] = set()
    for h in hits:
        body = (h.get("content") or "").strip()
        if not body or body in seen:
            continue
        seen.add(body)
        if used + len(body) > max_chars and out:
            break
        out.append(body)
        used += len(body)
    return "\n\n---\n\n".join(out)


async def get_article(
    db: AsyncSession, *, org_id: uuid.UUID, article_id: uuid.UUID
) -> KbArticle | None:
    return (
        await db.execute(
            select(KbArticle).where(KbArticle.id == article_id, KbArticle.org_id == org_id)
        )
    ).scalar_one_or_none()
