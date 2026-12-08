from __future__ import annotations
from html import escape
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db_public
from src.routes._http import http_errors
from src.services.collaboration import unsubscribe as unsubscribe_app

router = APIRouter(tags=["public-unsubscribe"])
_PAGE = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n<title>Unsubscribed</title>\n<style>\n  body {{ font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif;\n         background: #f7f9fc; color: #1e293b; margin: 0; }}\n  .card {{ max-width: 26rem; margin: 12vh auto 0; background: #fff;\n          border: 1px solid #e2e8f0; border-radius: 12px; padding: 2rem;\n          text-align: center; }}\n  h1 {{ font-size: 1.25rem; margin: 0 0 .5rem; }}\n  p {{ margin: .25rem 0; color: #47546b; font-size: .95rem; }}\n</style>\n</head>\n<body>\n  <div class="card">\n    <h1>You\'re unsubscribed</h1>\n    <p><strong>{email}</strong> won\'t receive any more emails from {org_name}.</p>\n    <p>You can close this page.</p>\n  </div>\n</body>\n</html>'


@router.get("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe(token: str, db: AsyncSession = Depends(get_db_public)) -> HTMLResponse:
    with http_errors():
        email, org_name = await unsubscribe_app(db).apply(token)
    return HTMLResponse(_PAGE.format(email=escape(email), org_name=escape(org_name)))
