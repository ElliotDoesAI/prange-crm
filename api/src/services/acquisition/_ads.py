from __future__ import annotations
import base64
import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from src.core.config import settings
from src.core.crypto import reseal_legacy_token
from src.core.database import bind_named_system, clear_rls_bypass
from src.core.models.activity import Activity
from src.core.models.ads import (
    AD_PROVIDERS,
    SOCIAL_POST_STATUSES,
    AdConnection,
    AdLaunch,
    AdTemplate,
    SocialAccount,
    SocialPost,
)
from src.core.models.organization import OrgMember
from src.core.permissions import audit
from src.core.scope import Scope
from src.core.tenancy import AGENCY_ORG_ID
from src.services._errors import (
    BadGateway,
    Forbidden,
    InvalidInput,
    NotFound,
    ServiceUnavailable,
)
from src.services.ads import google_oauth, meta_oauth
from src.services.ads import postiz as postiz_mod
from src.services.ads import social as social_svc
from src.services.ads.templates import SEED_TEMPLATES

logger = logging.getLogger(__name__)
UTC = timezone.utc
_STATE_TTL_SECONDS = 3600


def _require_agency(org_id: uuid.UUID) -> None:
    if org_id != AGENCY_ORG_ID:
        raise Forbidden("A managing workspace is required.")


def _connection_out(connection: AdConnection) -> dict[str, Any]:
    return {
        "id": str(connection.id),
        "provider": connection.provider,
        "name": connection.name,
        "ad_account_id": connection.ad_account_id,
        "page_id": connection.page_id,
        "pixel_id": connection.pixel_id,
        "instagram_id": connection.instagram_id,
        "customer_id": connection.customer_id,
        "has_token": bool(connection.access_token),
        "has_conversions_key": bool((connection.meta or {}).get("conversions_key")),
        "status": connection.status,
        "config": connection.config,
        "created_at": connection.created_at.isoformat() if connection.created_at else None,
    }


def _template_out(template: AdTemplate) -> dict[str, Any]:
    return {
        "id": str(template.id),
        "org_id": str(template.org_id) if template.org_id else None,
        "shared": template.org_id is None,
        "name": template.name,
        "vertical": template.vertical,
        "provider": template.provider,
        "description": template.description,
        "structure": template.structure,
        "active": template.active,
        "is_seed": template.is_seed,
    }


def _launch_out(launch: AdLaunch) -> dict[str, Any]:
    return {
        "id": str(launch.id),
        "connection_id": str(launch.connection_id) if launch.connection_id else None,
        "template_id": str(launch.template_id) if launch.template_id else None,
        "provider": launch.provider,
        "name": launch.name,
        "status": launch.status,
        "budget_cents": launch.budget_cents,
        "answers": launch.answers,
        "external_ids": launch.external_ids,
        "utm": launch.utm,
        "error": launch.error,
        "created_at": launch.created_at.isoformat() if launch.created_at else None,
    }


def _account_out(account: SocialAccount) -> dict[str, Any]:
    return {
        "id": str(account.id),
        "integration_id": account.integration_id,
        "platform": account.platform,
        "name": account.name,
        "avatar_url": account.avatar_url,
        "active": account.active,
    }


def _social_out(post: SocialPost) -> dict[str, Any]:
    return {
        "id": str(post.id),
        "title": post.title,
        "body": post.body,
        "channels": post.channels,
        "media_urls": post.media_urls,
        "scheduled_at": post.scheduled_at.isoformat() if post.scheduled_at else None,
        "status": post.status,
        "provider_refs": post.provider_refs,
        "error": post.error,
        "created_at": post.created_at.isoformat() if post.created_at else None,
    }


def _invalid_channels(exc: social_svc.ChannelOwnershipError) -> InvalidInput:
    ids = ", ".join(exc.integration_ids)
    return InvalidInput(f"{exc.reason}: {ids}".strip())


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign_state(org_id: uuid.UUID, user_id: uuid.UUID, provider: str) -> str:
    payload = {"o": str(org_id), "m": str(user_id), "t": int(time.time()), "p": provider}
    body = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        settings.supabase_jwt_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()[:32]
    return f"{body}.{signature}"


def _verify_state(state: str, provider: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    try:
        body, signature = state.split(".", 1)
    except ValueError:
        return None
    expected = hmac.new(
        settings.supabase_jwt_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()[:32]
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(_b64u_decode(body))
        if payload.get("p") != provider:
            return None
        if time.time() - int(payload["t"]) > _STATE_TTL_SECONDS:
            return None
        return (uuid.UUID(payload["o"]), uuid.UUID(payload["m"]))
    except (KeyError, ValueError, TypeError):
        return None


def _ads_landing(query: str) -> str:
    base = (settings.app_base_url or settings.public_base_url or "").rstrip("/")
    return f"{base}/dashboard/ads?{query}"


def _meta_assets_view(connection: AdConnection) -> dict[str, Any]:
    discovered = (connection.meta or {}).get("discovered") or {}
    return {
        "connection_id": str(connection.id),
        "status": connection.status,
        "selected": {
            "ad_account_id": connection.ad_account_id,
            "page_id": connection.page_id,
            "pixel_id": connection.pixel_id,
            "instagram_id": connection.instagram_id,
        },
        "adaccounts": discovered.get("adaccounts", []),
        "pages": discovered.get("pages", []),
        "pixels": discovered.get("pixels", []),
        "connected_at": (connection.meta or {}).get("connected_at"),
    }


def _google_assets_view(connection: AdConnection) -> dict[str, Any]:
    discovered = (connection.meta or {}).get("discovered") or {}
    return {
        "connection_id": str(connection.id),
        "status": connection.status,
        "selected": {
            "customer_id": connection.customer_id,
            "conversion_action_id": (connection.config or {}).get("conversion_action_id"),
        },
        "customers": discovered.get("customers", []),
        "connected_at": (connection.meta or {}).get("connected_at"),
    }


async def _ensure_seed_templates(db: AsyncSession) -> None:
    existing = (
        (
            await db.execute(
                select(AdTemplate.name).where(
                    AdTemplate.org_id.is_(None), AdTemplate.is_seed.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    have = set(existing)
    to_add = [seed for seed in SEED_TEMPLATES if seed["name"] not in have]
    if not to_add:
        return
    await bind_named_system(db, "ads.seed_templates")
    try:
        for seed in to_add:
            db.add(
                AdTemplate(
                    org_id=None,
                    name=seed["name"],
                    vertical=seed.get("vertical"),
                    provider=seed.get("provider", "meta"),
                    description=seed.get("description"),
                    structure=seed.get("structure", {}),
                    active=True,
                    is_seed=True,
                )
            )
        await db.flush()
    finally:
        await clear_rls_bypass(db)


class AdsWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _connection(self, connection_id: uuid.UUID) -> AdConnection:
        connection = (
            await self.db.execute(
                select(AdConnection).where(
                    AdConnection.id == connection_id,
                    AdConnection.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if connection is None:
            raise NotFound("connection not found")
        return connection

    async def list_connections(self, provider: str | None) -> dict[str, Any]:
        statement = select(AdConnection).where(AdConnection.org_id == self.scope.organization_id)
        if provider:
            statement = statement.where(AdConnection.provider == provider)
        rows = (
            (await self.db.execute(statement.order_by(AdConnection.created_at.desc())))
            .scalars()
            .all()
        )
        return {"connections": [_connection_out(row) for row in rows]}

    async def create_connection(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["provider"] not in AD_PROVIDERS:
            raise InvalidInput("invalid provider")
        connection = AdConnection(
            org_id=self.scope.organization_id,
            provider=data["provider"],
            name=data.get("name"),
            ad_account_id=data.get("ad_account_id"),
            page_id=data.get("page_id"),
            pixel_id=data.get("pixel_id"),
            instagram_id=data.get("instagram_id"),
            customer_id=data.get("customer_id"),
            access_token=data.get("access_token"),
            config=data.get("config"),
            status="active",
        )
        self.db.add(connection)
        await self.db.flush()
        return _connection_out(connection)

    async def update_connection(
        self, connection_id: uuid.UUID, data: dict[str, Any]
    ) -> dict[str, Any]:
        connection = await self._connection(connection_id)
        await reseal_legacy_token(self.db, connection, "access_token")
        for field, value in data.items():
            setattr(connection, field, value)
        await self.db.flush()
        return _connection_out(connection)

    async def delete_connection(self, connection_id: uuid.UUID) -> None:
        connection = (
            await self.db.execute(
                select(AdConnection).where(
                    AdConnection.org_id == self.scope.organization_id,
                    AdConnection.id == connection_id,
                )
            )
        ).scalar_one_or_none()
        if connection is None:
            raise NotFound("connection not found")
        provider = connection.provider
        connection_id_str = str(connection.id)
        self.db.add(
            Activity(
                org_id=self.scope.organization_id,
                kind="connector_disconnected",
                actor=self.scope.actor,
                body=f"ads {provider} disconnected (local_only)",
                meta={
                    "provider": provider,
                    "connection_id": connection_id_str,
                    "lane": "ads",
                    "outcome": "local_only",
                },
            )
        )
        await self.db.flush()
        await self.db.delete(connection)
        await self.db.flush()

    def meta_oauth_url(self) -> dict[str, str]:
        if not meta_oauth.is_configured():
            raise ServiceUnavailable("Meta OAuth is not configured")
        state = _sign_state(self.scope.organization_id, self.scope.user_id, "meta")
        return {"url": meta_oauth.build_auth_url(state)}

    async def meta_assets(self, connection_id: uuid.UUID) -> dict[str, Any]:
        connection = await self._connection(connection_id)
        if connection.provider != "meta":
            raise NotFound("meta connection not found")
        return _meta_assets_view(connection)

    async def select_meta_assets(
        self,
        connection_id: uuid.UUID,
        *,
        ad_account_id: str,
        page_id: str | None,
        pixel_id: str | None,
        instagram_id: str | None,
        name: str | None,
    ) -> dict[str, Any]:
        connection = await self._connection(connection_id)
        if connection.provider != "meta":
            raise NotFound("meta connection not found")
        assets = (connection.meta or {}).get("discovered") or {}
        try:
            meta_oauth.validate_selection(
                assets, ad_account_id=ad_account_id, page_id=page_id, pixel_id=pixel_id
            )
        except meta_oauth.MetaOAuthError as exc:
            raise InvalidInput(str(exc)) from exc
        account_id = ad_account_id if ad_account_id.startswith("act_") else f"act_{ad_account_id}"
        connection.ad_account_id = account_id
        connection.page_id = page_id
        connection.pixel_id = pixel_id
        connection.instagram_id = instagram_id
        if name:
            connection.name = name
        elif not connection.name or connection.name.startswith("Meta ("):
            account = next(
                (item for item in assets.get("adaccounts", []) if item["id"] == account_id), None
            )
            connection.name = (account or {}).get("name") or "Meta ad account"
        connection.status = (
            "active" if connection.ad_account_id and connection.page_id else "pending_selection"
        )
        await self.db.flush()
        return _connection_out(connection)

    def google_oauth_url(self) -> dict[str, str]:
        if not google_oauth.is_configured():
            raise ServiceUnavailable("Google OAuth is not configured")
        state = _sign_state(self.scope.organization_id, self.scope.user_id, "google")
        return {"url": google_oauth.build_auth_url(state)}

    async def google_assets(self, connection_id: uuid.UUID) -> dict[str, Any]:
        connection = await self._connection(connection_id)
        if connection.provider != "google":
            raise NotFound("google connection not found")
        return _google_assets_view(connection)

    async def select_google_assets(
        self,
        connection_id: uuid.UUID,
        *,
        customer_id: str,
        conversion_action_id: str | None,
        name: str | None,
    ) -> dict[str, Any]:
        connection = await self._connection(connection_id)
        if connection.provider != "google":
            raise NotFound("google connection not found")
        assets = (connection.meta or {}).get("discovered") or {}
        try:
            google_oauth.validate_selection(
                assets, customer_id=customer_id, conversion_action_id=conversion_action_id
            )
        except google_oauth.GoogleOAuthError as exc:
            raise InvalidInput(str(exc)) from exc
        normalized_id = customer_id.replace("-", "").replace("customers/", "").strip()
        connection.customer_id = normalized_id
        if conversion_action_id:
            connection.config = {
                **(connection.config or {}),
                "conversion_action_id": conversion_action_id,
            }
        if name:
            connection.name = name
        elif not connection.name or connection.name.startswith("Google ("):
            customer = next(
                (item for item in assets.get("customers", []) if item["id"] == normalized_id), None
            )
            connection.name = (customer or {}).get("name") or "Google Ads account"
        connection.status = "active" if connection.customer_id else "pending_selection"
        await self.db.flush()
        return _connection_out(connection)

    async def list_templates(self, *, provider: str | None, vertical: str | None) -> dict[str, Any]:
        await _ensure_seed_templates(self.db)
        statement = select(AdTemplate).where(
            or_(AdTemplate.org_id.is_(None), AdTemplate.org_id == self.scope.organization_id),
            AdTemplate.active.is_(True),
        )
        if provider:
            statement = statement.where(AdTemplate.provider == provider)
        if vertical:
            statement = statement.where(AdTemplate.vertical == vertical)
        rows = (await self.db.execute(statement.order_by(AdTemplate.name))).scalars().all()
        return {"templates": [_template_out(row) for row in rows]}

    async def create_template(self, data: dict[str, Any], *, shared: bool) -> dict[str, Any]:
        if data["provider"] not in AD_PROVIDERS:
            raise InvalidInput("invalid provider")
        if shared:
            _require_agency(self.scope.organization_id)
        template = AdTemplate(
            org_id=None if shared else self.scope.organization_id,
            name=data["name"],
            vertical=data.get("vertical"),
            provider=data["provider"],
            description=data.get("description"),
            structure=data.get("structure") or {},
            active=data.get("active", True),
            is_seed=False,
        )
        self.db.add(template)
        await self.db.flush()
        return _template_out(template)

    async def _template(self, template_id: uuid.UUID) -> AdTemplate:
        template = (
            await self.db.execute(select(AdTemplate).where(AdTemplate.id == template_id))
        ).scalar_one_or_none()
        if template is None:
            raise NotFound("template not found")
        if template.org_id is None:
            _require_agency(self.scope.organization_id)
        elif template.org_id != self.scope.organization_id:
            raise NotFound("template not found")
        return template

    async def update_template(self, template_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        template = await self._template(template_id)
        for field, value in data.items():
            setattr(template, field, value)
        await self.db.flush()
        return _template_out(template)

    async def delete_template(self, template_id: uuid.UUID) -> dict[str, Any]:
        template = await self._template(template_id)
        await self.db.delete(template)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="ad_template_deleted",
            impersonated=self.scope.impersonating,
            target_type="ad_template",
            target_id=str(template_id),
        )
        return {"deleted": True, "id": str(template_id)}

    async def create_launch(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["provider"] not in AD_PROVIDERS:
            raise InvalidInput("invalid provider")
        connection = (
            await self.db.execute(
                select(AdConnection).where(
                    AdConnection.id == data["connection_id"],
                    AdConnection.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if connection is None:
            raise NotFound("connection not found")
        template_id = data.get("template_id")
        if template_id is not None:
            template = (
                await self.db.execute(
                    select(AdTemplate).where(
                        AdTemplate.id == template_id,
                        or_(
                            AdTemplate.org_id.is_(None),
                            AdTemplate.org_id == self.scope.organization_id,
                        ),
                    )
                )
            ).scalar_one_or_none()
            if template is None:
                raise NotFound("template not found")
        launch = AdLaunch(
            org_id=self.scope.organization_id,
            connection_id=data["connection_id"],
            template_id=template_id,
            provider=data["provider"],
            name=data.get("name"),
            status="draft",
            budget_cents=data.get("budget_cents", 0),
            answers=data.get("answers") or {},
            external_ids={},
            meta={"structure": data["structure"]} if data.get("structure") else None,
        )
        self.db.add(launch)
        await self.db.flush()
        try:
            from src.tasks.ads import run_launch_task

            run_launch_task.apply_async(args=[str(launch.id)], countdown=2)
        except Exception as exc:
            logger.warning("could not enqueue ads.run_launch for %s: %s", launch.id, exc)
        return _launch_out(launch)

    async def list_launches(self, *, status: str | None, provider: str | None) -> dict[str, Any]:
        statement = select(AdLaunch).where(AdLaunch.org_id == self.scope.organization_id)
        if status:
            statement = statement.where(AdLaunch.status == status)
        if provider:
            statement = statement.where(AdLaunch.provider == provider)
        rows = (
            (await self.db.execute(statement.order_by(AdLaunch.created_at.desc()))).scalars().all()
        )
        return {"launches": [_launch_out(row) for row in rows]}

    async def _launch(self, launch_id: uuid.UUID) -> AdLaunch:
        launch = (
            await self.db.execute(
                select(AdLaunch).where(
                    AdLaunch.id == launch_id, AdLaunch.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if launch is None:
            raise NotFound("launch not found")
        return launch

    async def get_launch(self, launch_id: uuid.UUID) -> dict[str, Any]:
        return _launch_out(await self._launch(launch_id))

    async def pause_launch(self, launch_id: uuid.UUID) -> dict[str, Any]:
        launch = await self._launch(launch_id)
        if launch.status in ("active", "paused_live"):
            launch.status = "paused_live"
            await self.db.flush()
        return _launch_out(launch)

    async def list_social_accounts(self) -> dict[str, Any]:
        rows = (
            (
                await self.db.execute(
                    select(SocialAccount)
                    .where(SocialAccount.org_id == self.scope.organization_id)
                    .order_by(SocialAccount.active.desc(), SocialAccount.platform)
                )
            )
            .scalars()
            .all()
        )
        base = (settings.postiz_api_url or "").rstrip("/")
        return {
            "accounts": [_account_out(row) for row in rows],
            "configured": postiz_mod.is_configured(),
            "connect_url": f"{base}/launches" if base else None,
        }

    async def sync_social_accounts(
        self, *, client: postiz_mod.PostizClient | None = None, reader=None
    ) -> dict[str, Any]:
        if client is None and (not postiz_mod.is_configured()):
            raise ServiceUnavailable(
                "Postiz is not configured - connect it before syncing accounts."
            )
        kwargs: dict[str, Any] = {}
        if client is not None:
            kwargs["client"] = client
        if reader is not None:
            kwargs["reader"] = reader
        try:
            rows, refused = await social_svc.sync_social_accounts(
                self.db, self.scope.organization_id, **kwargs
            )
        except postiz_mod.PostizError as exc:
            raise BadGateway(f"Postiz sync failed: {exc}") from exc
        return {"accounts": [_account_out(row) for row in rows], "refused": list(refused)}

    async def delete_social_account(self, account_id: uuid.UUID) -> None:
        account = (
            await self.db.execute(
                select(SocialAccount).where(
                    SocialAccount.id == account_id,
                    SocialAccount.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if account is None:
            raise NotFound("account not found")
        await self.db.delete(account)
        await self.db.flush()

    async def list_social_posts(self, status: str | None) -> dict[str, Any]:
        statement = select(SocialPost).where(SocialPost.org_id == self.scope.organization_id)
        if status:
            statement = statement.where(SocialPost.status == status)
        rows = (
            (await self.db.execute(statement.order_by(SocialPost.scheduled_at.desc().nullslast())))
            .scalars()
            .all()
        )
        return {"posts": [_social_out(row) for row in rows]}

    async def create_social_post(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["status"] not in SOCIAL_POST_STATUSES:
            raise InvalidInput("invalid status")
        if data["status"] == "scheduled" and data.get("scheduled_at") is None:
            raise InvalidInput("scheduled post needs scheduled_at")
        try:
            channels = await social_svc.validate_channels(
                self.db, self.scope.organization_id, data.get("channels") or []
            )
        except social_svc.ChannelOwnershipError as exc:
            raise _invalid_channels(exc) from exc
        post = SocialPost(
            org_id=self.scope.organization_id,
            title=data.get("title"),
            body=data.get("body") or "",
            channels=channels,
            media_urls=data.get("media_urls"),
            scheduled_at=data.get("scheduled_at"),
            status=data["status"],
        )
        self.db.add(post)
        await self.db.flush()
        return _social_out(post)

    async def _social_post(self, post_id: uuid.UUID) -> SocialPost:
        post = (
            await self.db.execute(
                select(SocialPost).where(
                    SocialPost.id == post_id, SocialPost.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if post is None:
            raise NotFound("post not found")
        return post

    async def update_social_post(self, post_id: uuid.UUID, data: dict[str, Any]) -> dict[str, Any]:
        post = await self._social_post(post_id)
        if "status" in data and data["status"] not in SOCIAL_POST_STATUSES:
            raise InvalidInput("invalid status")
        resulting_status = data["status"] if "status" in data else post.status
        arms_publish = data.get("status") == "scheduled" or (
            resulting_status == "scheduled" and "scheduled_at" in data
        )
        if "channels" in data or arms_publish:
            incoming = data["channels"] if "channels" in data else post.channels or []
            try:
                validated = await social_svc.validate_channels(
                    self.db, self.scope.organization_id, incoming
                )
            except social_svc.ChannelOwnershipError as exc:
                raise _invalid_channels(exc) from exc
            if "channels" in data:
                data = {**data, "channels": validated}
        for field, value in data.items():
            setattr(post, field, value)
        if post.status == "scheduled" and post.scheduled_at is None:
            raise InvalidInput("scheduled post needs scheduled_at")
        if "channels" in data:
            flag_modified(post, "channels")
        await self.db.flush()
        return _social_out(post)

    async def delete_social_post(self, post_id: uuid.UUID) -> None:
        post = await self._social_post(post_id)
        await self.db.delete(post)
        await self.db.flush()


class AdsOAuth:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _member_exists(self, org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        member = (
            await self.db.execute(
                select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user_id)
            )
        ).scalar_one_or_none()
        return member is not None

    async def meta_callback(self, *, code: str | None, state: str | None, error: str | None) -> str:
        if error:
            logger.warning("ads.meta.callback_error: %s", error)
            return _ads_landing(f"meta=error&reason={error}")
        if not code or not state:
            return _ads_landing("meta=error&reason=missing_code")
        verified = _verify_state(state, "meta")
        if verified is None:
            return _ads_landing("meta=error&reason=bad_state")
        org_id, user_id = verified
        if not await self._member_exists(org_id, user_id):
            return _ads_landing("meta=error&reason=not_a_member")
        try:
            tokens = await meta_oauth.exchange_code(code, meta_oauth.redirect_uri())
            assets = await meta_oauth.list_assets(tokens["access_token"])
        except meta_oauth.MetaOAuthError as exc:
            logger.warning("ads.meta.exchange_failed org=%s %s", org_id, str(exc)[:300])
            return _ads_landing("meta=error&reason=exchange_failed")
        connection = (
            (
                await self.db.execute(
                    select(AdConnection)
                    .where(
                        AdConnection.org_id == org_id,
                        AdConnection.provider == "meta",
                        AdConnection.status == "pending_selection",
                    )
                    .order_by(AdConnection.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        if connection is None:
            connection = AdConnection(org_id=org_id, provider="meta")
            self.db.add(connection)
        connection.access_token = tokens["access_token"]
        expires_at = None
        if tokens.get("expires_in"):
            expires_at = (
                datetime.now(UTC) + timedelta(seconds=int(tokens["expires_in"]))
            ).isoformat()
        connection.meta = {
            "discovered": assets,
            "token_expires_at": expires_at,
            "connected_by": str(user_id),
            "connected_at": datetime.now(UTC).isoformat(),
        }
        flag_modified(connection, "meta")
        selection = meta_oauth.default_selection(assets)
        if selection and selection.get("ad_account_id") and selection.get("page_id"):
            connection.ad_account_id = selection["ad_account_id"]
            connection.page_id = selection["page_id"]
            connection.pixel_id = selection.get("pixel_id")
            account = next(
                (item for item in assets["adaccounts"] if item["id"] == selection["ad_account_id"]),
                None,
            )
            connection.name = (account or {}).get("name") or "Meta ad account"
            connection.status = "active"
        else:
            if selection and selection.get("ad_account_id"):
                connection.ad_account_id = selection["ad_account_id"]
                connection.pixel_id = selection.get("pixel_id")
            connection.name = connection.name or "Meta (finish setup)"
            connection.status = "pending_selection"
        await self.db.flush()
        logger.info(
            "ads.meta.connected org=%s conn=%s status=%s accounts=%d",
            org_id,
            connection.id,
            connection.status,
            len(assets.get("adaccounts", [])),
        )
        return _ads_landing(f"meta=connected&connection={connection.id}&status={connection.status}")

    async def google_callback(
        self, *, code: str | None, state: str | None, error: str | None
    ) -> str:
        if error:
            logger.warning("ads.google.callback_error: %s", error)
            return _ads_landing(f"google=error&reason={error}")
        if not code or not state:
            return _ads_landing("google=error&reason=missing_code")
        verified = _verify_state(state, "google")
        if verified is None:
            return _ads_landing("google=error&reason=bad_state")
        org_id, user_id = verified
        if not await self._member_exists(org_id, user_id):
            return _ads_landing("google=error&reason=not_a_member")
        try:
            tokens = await google_oauth.exchange_code(code, google_oauth.redirect_uri())
            assets = await google_oauth.list_accounts(tokens["access_token"])
        except google_oauth.GoogleOAuthError as exc:
            logger.warning("ads.google.exchange_failed org=%s %s", org_id, str(exc)[:300])
            return _ads_landing("google=error&reason=exchange_failed")
        connection = (
            (
                await self.db.execute(
                    select(AdConnection)
                    .where(
                        AdConnection.org_id == org_id,
                        AdConnection.provider == "google",
                        AdConnection.status == "pending_selection",
                    )
                    .order_by(AdConnection.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        loaded_existing = connection is not None
        if connection is None:
            connection = AdConnection(org_id=org_id, provider="google")
            self.db.add(connection)
        if tokens.get("refresh_token"):
            connection.access_token = tokens["refresh_token"]
        elif loaded_existing:
            await reseal_legacy_token(self.db, connection, "access_token")
        connection.meta = {
            "discovered": assets,
            "connected_by": str(user_id),
            "connected_at": datetime.now(UTC).isoformat(),
        }
        flag_modified(connection, "meta")
        selection = google_oauth.default_selection(assets)
        if selection and selection.get("customer_id"):
            connection.customer_id = selection["customer_id"]
            if selection.get("conversion_action_id"):
                connection.config = {
                    **(connection.config or {}),
                    "conversion_action_id": selection["conversion_action_id"],
                }
            customer = next(
                (item for item in assets["customers"] if item["id"] == selection["customer_id"]),
                None,
            )
            connection.name = (customer or {}).get("name") or "Google Ads account"
            connection.status = "active"
        else:
            connection.name = connection.name or "Google (finish setup)"
            connection.status = "pending_selection"
        await self.db.flush()
        logger.info(
            "ads.google.connected org=%s conn=%s status=%s customers=%d",
            org_id,
            connection.id,
            connection.status,
            len(assets.get("customers", [])),
        )
        return _ads_landing(
            f"google=connected&connection={connection.id}&status={connection.status}"
        )
