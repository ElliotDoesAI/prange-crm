from __future__ import annotations
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.tenancy import AGENCY_ORG_ID
from src.services import checkout as checkout_svc
from src.services._errors import BadRequest, Conflict, NotFound


class PublicCheckout:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def display(self, token: str) -> dict[str, Any]:
        link = await checkout_svc.resolve_link(self.db, token)
        if link is None:
            raise NotFound("checkout link not found")
        await checkout_svc.mark_opened(self.db, link)
        return await checkout_svc.link_display(self.db, link)

    async def create_account(
        self, token: str, *, email: str, password: str | None
    ) -> dict[str, Any]:
        link = await checkout_svc.resolve_link(self.db, token)
        if link is None:
            raise NotFound("checkout link not found")
        if link.status in ("paid", "expired", "void"):
            raise Conflict(f"checkout link is {link.status}")
        try:
            account = await checkout_svc.ensure_account(self.db, email=email, password=password)
        except checkout_svc.CheckoutError as exc:
            raise BadRequest(str(exc)) from exc
        meta = dict(link.meta or {})
        meta.update({"email": email.strip().lower(), "supabase_user_id": account["user_id"]})
        link.meta = meta
        await self.db.flush()
        return {"created": account["created"], "exists": account["exists"]}

    async def complete(
        self,
        token: str,
        *,
        payment_method_id: str,
        email: str | None,
        password: str | None,
        addon_keys: list[str] | None,
        onetime_keys: list[str] | None,
    ) -> dict[str, Any]:
        try:
            return await checkout_svc.complete_checkout(
                self.db,
                token=token,
                payment_method_id=payment_method_id,
                email=email,
                password=password,
                agency_org_id=AGENCY_ORG_ID,
                client_addon_keys=addon_keys,
                client_onetime_keys=onetime_keys,
            )
        except checkout_svc.CheckoutError as exc:
            message = str(exc)
            if message == "invalid checkout link":
                raise NotFound(message) from exc
            raise BadRequest(message) from exc
