from __future__ import annotations
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db_public
from src.routes._http import http_errors
from src.services.commercial import public_checkout as public_checkout_app

router = APIRouter(prefix="/public/checkout", tags=["public-checkout"])


class AccountRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    recaptcha_token: str | None = None


class CompleteRequest(BaseModel):
    payment_method_id: str = Field(min_length=3, max_length=255)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    addon_keys: list[str] | None = Field(default=None, max_length=8)
    onetime_addon_keys: list[str] | None = Field(default=None, max_length=8)


@router.get("/{token}")
async def get_checkout(token: str, db: AsyncSession = Depends(get_db_public)) -> dict:
    with http_errors():
        return await public_checkout_app(db).display(token)


@router.post("/{token}/account")
async def create_account(
    token: str, body: AccountRequest, db: AsyncSession = Depends(get_db_public)
) -> dict:
    with http_errors():
        return await public_checkout_app(db).create_account(
            token, email=body.email, password=body.password
        )


@router.post("/{token}/complete")
async def complete(
    token: str,
    body: CompleteRequest,
    db: AsyncSession = Depends(get_db_public),
) -> dict:
    with http_errors():
        return await public_checkout_app(db).complete(
            token,
            payment_method_id=body.payment_method_id,
            email=body.email,
            password=body.password,
            addon_keys=body.addon_keys,
            onetime_keys=body.onetime_addon_keys,
        )
