from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import CursorResult, Select, String, delete, desc, func, or_, select
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import contains_eager, joinedload

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.kit.utils import utc_now
from polar.models import (
    Organization,
    WebhookDelivery,
    WebhookEndpoint,
    WebhookEvent,
)
from polar.models.webhook_endpoint import WebhookEventType, WebhookFormat


class WebhookEventRepository(
    RepositorySoftDeletionIDMixin[WebhookEvent, UUID],
    RepositorySoftDeletionMixin[WebhookEvent],
    RepositoryBase[WebhookEvent],
):
    model = WebhookEvent

    async def get_database_clock(self) -> datetime:
        """The database's wall clock: it moves within a transaction."""
        result = await self.session.execute(select(func.clock_timestamp()))
        return result.scalar_one()

    async def count_undelivered(
        self, older_than: datetime | None = None, newer_than: datetime | None = None
    ) -> int:
        statement = (
            self.get_base_statement()
            .with_only_columns(func.count(WebhookEvent.id))
            .where(
                WebhookEvent.succeeded.is_(None),
                WebhookEvent.payload.is_not(None),
                ~WebhookEvent.skipped,
                ~select(WebhookDelivery.id)
                .where(WebhookDelivery.webhook_event_id == WebhookEvent.id)
                .exists(),
            )
        )
        if older_than is not None:
            statement = statement.where(WebhookEvent.created_at < older_than)
        if newer_than is not None:
            statement = statement.where(WebhookEvent.created_at > newer_than)
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def get_recent_outcomes_by_endpoint(
        self, endpoint_id: UUID, *, limit: int
    ) -> Sequence[bool | None]:
        statement = (
            self.get_base_statement()
            .with_only_columns(WebhookEvent.succeeded)
            .where(
                WebhookEvent.webhook_endpoint_id == endpoint_id,
                WebhookEvent.succeeded.is_not(None),
            )
            .order_by(WebhookEvent.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def get_pending_by_endpoint(
        self, endpoint_id: UUID
    ) -> Sequence[WebhookEvent]:
        """
        Get all pending events for an endpoint.

        Returns events where succeeded is NULL (still being retried).
        """
        statement = self.get_base_statement().where(
            WebhookEvent.webhook_endpoint_id == endpoint_id,
            WebhookEvent.succeeded.is_(None),
            ~WebhookEvent.skipped,
        )
        return await self.get_all(statement)

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[WebhookEvent]:
        return (
            self.get_base_statement()
            .join(
                WebhookEndpoint, WebhookEvent.webhook_endpoint_id == WebhookEndpoint.id
            )
            .options(contains_eager(WebhookEvent.webhook_endpoint))
            .where(
                WebhookEndpoint.organization_id.in_(org_ids),
                ~WebhookEndpoint.is_deleted,
            )
        )

    async def get_by_platform(
        self, platform_id: UUID, event_id: UUID
    ) -> WebhookEvent | None:
        statement = (
            self.get_base_statement()
            .join(WebhookEvent.webhook_endpoint)
            .where(
                WebhookEvent.id == event_id,
                WebhookEndpoint.platform_id == platform_id,
                ~WebhookEndpoint.is_deleted,
            )
        )
        return await self.get_one_or_none(statement)

    async def count_earlier_pending(
        self, event: WebhookEvent, *, max_age: timedelta
    ) -> int:
        # Read the database clock first and bind the result as a parameter:
        # `clock_timestamp()` is volatile, so inlining it in the query keeps
        # Postgres from using the condition as an index bound.
        age_limit = await self.get_database_clock() - max_age
        statement = (
            select(func.count(WebhookEvent.id))
            .join(
                WebhookDelivery,
                WebhookDelivery.webhook_event_id == WebhookEvent.id,
                isouter=True,
            )
            .where(
                ~WebhookEvent.is_deleted,
                ~WebhookEvent.skipped,
                WebhookEvent.webhook_endpoint_id == event.webhook_endpoint_id,
                WebhookEvent.id != event.id,
                WebhookDelivery.id.is_(None),
                WebhookEvent.created_at < event.created_at,
                WebhookEvent.created_at >= age_limit,
            )
        )
        res = await self.session.execute(statement)
        return res.scalar_one()

    def get_eager_options(self) -> Options:
        return (joinedload(WebhookEvent.webhook_endpoint),)


class WebhookDeliveryRepository(
    RepositorySoftDeletionIDMixin[WebhookDelivery, UUID],
    RepositorySoftDeletionMixin[WebhookDelivery],
    RepositoryBase[WebhookDelivery],
):
    model = WebhookDelivery

    async def get_all_by_event(self, event: UUID) -> Sequence[WebhookDelivery]:
        statement = (
            self.get_base_statement()
            .where(WebhookDelivery.webhook_event_id == event)
            .order_by(WebhookDelivery.created_at.asc())
        )
        return await self.get_all(statement)

    async def count_by_event(self, event_id: UUID) -> int:
        statement = select(func.count(WebhookDelivery.id)).where(
            WebhookDelivery.webhook_event_id == event_id,
            ~WebhookDelivery.is_deleted,
        )
        res = await self.session.execute(statement)
        return res.scalar_one()

    async def get_expired_ids(
        self, *, older_than: datetime, limit: int
    ) -> Sequence[UUID]:
        statement = (
            select(WebhookDelivery.id)
            .where(WebhookDelivery.created_at < older_than)
            .order_by(WebhookDelivery.created_at.asc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return result.scalars().all()

    async def count_expired(self, *, older_than: datetime) -> int:
        statement = select(func.count(WebhookDelivery.id)).where(
            WebhookDelivery.created_at < older_than
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def delete_by_ids(self, ids: Sequence[UUID]) -> int:
        statement = delete(WebhookDelivery).where(WebhookDelivery.id.in_(ids))
        result = cast(
            CursorResult[*tuple[Any, ...]], await self.session.execute(statement)
        )
        return result.rowcount

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[WebhookDelivery]:
        return self.get_base_statement().where(
            WebhookDelivery.organization_id.in_(org_ids),
            WebhookDelivery.platform_id.is_(None),
        )

    def get_statement_by_platform(
        self, platform_id: UUID, endpoint_ids: Sequence[UUID] | None
    ) -> Select[WebhookDelivery]:
        statement = self.get_base_statement().where(
            WebhookDelivery.platform_id == platform_id
        )
        if endpoint_ids is not None:
            statement = statement.where(
                WebhookDelivery.webhook_endpoint_id.in_(endpoint_ids)
            )
        return statement

    def apply_filters(
        self,
        statement: Select[WebhookDelivery],
        *,
        start_timestamp: datetime | None,
        end_timestamp: datetime | None,
        succeeded: bool | None,
        query: str | None,
        http_code_class: Literal["2xx", "3xx", "4xx", "5xx"] | None,
        event_type: Sequence[WebhookEventType] | None,
    ) -> Select[WebhookDelivery]:
        statement = statement.options(
            joinedload(WebhookDelivery.webhook_event)
        ).order_by(desc(WebhookDelivery.created_at))

        if start_timestamp is not None:
            statement = statement.where(WebhookDelivery.created_at > start_timestamp)

        if end_timestamp is not None:
            statement = statement.where(WebhookDelivery.created_at < end_timestamp)

        if succeeded is not None:
            statement = statement.where(WebhookDelivery.succeeded == succeeded)

        if query is not None:
            statement = statement.where(
                or_(
                    sql_cast(WebhookDelivery.id, String).ilike(f"%{query}%"),
                    sql_cast(WebhookDelivery.webhook_event_id, String).ilike(
                        f"%{query}%"
                    ),
                    sql_cast(WebhookDelivery.http_code, String).ilike(f"%{query}%"),
                )
            )

        if http_code_class is not None:
            if http_code_class == "2xx":
                statement = statement.where(
                    WebhookDelivery.http_code >= 200,
                    WebhookDelivery.http_code < 300,
                )
            elif http_code_class == "3xx":
                statement = statement.where(
                    WebhookDelivery.http_code >= 300,
                    WebhookDelivery.http_code < 400,
                )
            elif http_code_class == "4xx":
                statement = statement.where(
                    WebhookDelivery.http_code >= 400,
                    WebhookDelivery.http_code < 500,
                )
            elif http_code_class == "5xx":
                statement = statement.where(
                    WebhookDelivery.http_code >= 500,
                    WebhookDelivery.http_code < 600,
                )

        if event_type is not None:
            statement = statement.join(
                WebhookEvent, WebhookDelivery.webhook_event_id == WebhookEvent.id
            ).where(WebhookEvent.type.in_(event_type))

        return statement


class WebhookEndpointRepository(
    RepositorySoftDeletionIDMixin[WebhookEndpoint, UUID],
    RepositorySoftDeletionMixin[WebhookEndpoint],
    RepositoryBase[WebhookEndpoint],
):
    model = WebhookEndpoint

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[WebhookEndpoint]:
        return self.get_base_statement().where(
            WebhookEndpoint.organization_id.in_(org_ids),
            or_(
                WebhookEndpoint.expires_at.is_(None),
                WebhookEndpoint.expires_at > utc_now(),
            ),
        )

    def get_statement_by_platform(self, platform_id: UUID) -> Select[WebhookEndpoint]:
        return self.get_base_statement().where(
            WebhookEndpoint.platform_id == platform_id
        )

    async def get_by_platform(
        self, platform_id: UUID, endpoint_id: UUID
    ) -> WebhookEndpoint | None:
        return await self.get_one_or_none(
            self.get_statement_by_platform(platform_id).where(
                WebhookEndpoint.id == endpoint_id
            )
        )

    async def get_event_targets(
        self, organization: Organization, event: WebhookEventType
    ) -> Sequence[WebhookEndpoint]:
        owners = [WebhookEndpoint.organization_id == organization.id]
        if organization.platform_id is not None:
            owners.append(WebhookEndpoint.platform_id == organization.platform_id)
        statement = self.get_base_statement().where(
            or_(*owners),
            WebhookEndpoint.enabled,
            or_(
                WebhookEndpoint.expires_at.is_(None),
                WebhookEndpoint.expires_at > utc_now(),
            ),
            WebhookEndpoint.events.contains([event]),
        )
        return await self.get_all(statement)

    async def get_mcp_subscription(
        self, organization_id: UUID, url: str, event: WebhookEventType
    ) -> WebhookEndpoint | None:
        statement = self.get_base_statement().where(
            WebhookEndpoint.format == WebhookFormat.mcp,
            WebhookEndpoint.organization_id == organization_id,
            WebhookEndpoint.url == url,
            WebhookEndpoint.events == [event],
        )
        return await self.get_one_or_none(statement)

    async def has_by_organization_id(self, organization_id: UUID) -> bool:
        """Whether the organization has any active webhook endpoint."""
        statement = (
            self.get_base_statement()
            .with_only_columns(WebhookEndpoint.id)
            .where(
                WebhookEndpoint.organization_id == organization_id,
                WebhookEndpoint.format != WebhookFormat.mcp,
            )
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none() is not None

    async def get_accessible_ids(
        self,
        org_ids: set[AccessibleOrganizationID],
        endpoint_ids: Sequence[UUID],
    ) -> Sequence[UUID]:
        statement = (
            self.get_statement_by_org_ids(org_ids)
            .with_only_columns(WebhookEndpoint.id)
            .where(WebhookEndpoint.id.in_(endpoint_ids))
        )
        result = await self.session.execute(statement)
        return result.scalars().all()
