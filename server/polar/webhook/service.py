import asyncio
import base64
import datetime
import json
import secrets
from collections.abc import Sequence
from typing import Literal, cast, overload
from uuid import UUID

import structlog
from pydantic import AnyUrl
from sqlalchemy import CursorResult, select, update

from polar.auth.models import AuthSubject, is_platform
from polar.auth.permission import OrganizationPermission
from polar.auth.scope import Scope
from polar.authz.service import (
    assert_organization_permission,
    get_accessible_org_ids,
)
from polar.checkout.eventstream import CheckoutEvent, publish_checkout_event
from polar.checkout.repository import CheckoutRepository
from polar.config import settings
from polar.customer.schemas.state import CustomerState
from polar.email.schemas import EmailAdapter
from polar.email.sender import enqueue_email_template
from polar.exceptions import PolarError, PolarRequestValidationError, ResourceNotFound
from polar.kit.crypto import generate_token
from polar.kit.db.postgres import AsyncReadSession, AsyncSession
from polar.kit.pagination import PaginationParams
from polar.kit.utils import generate_uuid, utc_now
from polar.logging import Logger
from polar.models import (
    Benefit,
    BenefitGrant,
    Checkout,
    Customer,
    CustomerSeat,
    Discount,
    Dispute,
    Member,
    Order,
    Organization,
    Platform,
    Product,
    Refund,
    Subscription,
    User,
    WebhookDelivery,
    WebhookEvent,
)
from polar.models.webhook_endpoint import (
    WebhookEndpoint,
    WebhookEventType,
    WebhookFormat,
)
from polar.organization.resolver import get_payload_organization
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.version import CURRENT_API_VERSION, V2027_01
from polar.webhook.repository import (
    WebhookDeliveryRepository,
    WebhookEndpointRepository,
    WebhookEventRepository,
)
from polar.worker import enqueue_job

from .constants import (
    WEBHOOK_SECRET_KEY_BYTES,
    WEBHOOK_SECRET_PREFIX,
    WEBHOOK_STANDARD_SIGNATURE_CUTOFF,
)
from .eventstream import publish_webhook_event
from .schemas import (
    DeprecatedWebhookEndpointCreateWithSecret,
    PlatformWebhookEndpointCreate,
    PlatformWebhookEndpointUpdate,
    WebhookDeliveryListParams,
    WebhookEndpointCreate,
    WebhookEndpointUpdate,
    validate_hostname,
)
from .webhooks import SkipEvent, UnsupportedTarget, WebhookPayloadTypeAdapter

log: Logger = structlog.get_logger()


def generate_webhook_secret() -> str:
    if utc_now() < WEBHOOK_STANDARD_SIGNATURE_CUTOFF:
        return generate_token(prefix=WEBHOOK_SECRET_PREFIX)
    key = secrets.token_bytes(WEBHOOK_SECRET_KEY_BYTES)
    return f"{WEBHOOK_SECRET_PREFIX}{base64.b64encode(key).decode()}"


class WebhookError(PolarError): ...


class MCPWebhookEndpointReadOnly(WebhookError):
    def __init__(self) -> None:
        super().__init__(
            "This endpoint is an MCP event subscription managed by the MCP client. "
            "It can only be enabled, disabled or deleted.",
            403,
        )


class EventDoesNotExist(WebhookError):
    def __init__(self, event_id: UUID) -> None:
        self.event_id = event_id
        message = f"Event with ID {event_id} does not exist."
        super().__init__(message)


class EventNotSuccessul(WebhookError):
    def __init__(self, event_id: UUID) -> None:
        self.event_id = event_id
        message = f"Event with ID {event_id} is not successful."
        super().__init__(message)


class WebhookService:
    async def list_endpoints(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        organization_id: Sequence[UUID] | None,
        format: Sequence[WebhookFormat] | None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[WebhookEndpoint], int]:
        repository = WebhookEndpointRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.organization_manage
        )
        statement = repository.get_statement_by_org_ids(org_ids).order_by(
            WebhookEndpoint.created_at.desc()
        )

        if organization_id is not None:
            statement = statement.where(
                WebhookEndpoint.organization_id.in_(organization_id)
            )

        if format is not None:
            statement = statement.where(WebhookEndpoint.format.in_(format))

        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_endpoint(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: UUID,
    ) -> WebhookEndpoint | None:
        repository = WebhookEndpointRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.organization_manage
        )
        statement = repository.get_statement_by_org_ids(org_ids).where(
            WebhookEndpoint.id == id
        )
        return await repository.get_one_or_none(statement)

    async def create_endpoint(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        create_schema: WebhookEndpointCreate,
    ) -> WebhookEndpoint:
        organization = await get_payload_organization(
            session, auth_subject, create_schema
        )
        await assert_organization_permission(
            session,
            auth_subject,
            organization.id,
            OrganizationPermission.organization_manage,
        )
        return await self._create_endpoint(session, organization, create_schema)

    async def list_platform_endpoints(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform],
        pagination: PaginationParams,
    ) -> tuple[Sequence[WebhookEndpoint], int]:
        repository = WebhookEndpointRepository.from_session(session)
        statement = repository.get_statement_by_platform(
            auth_subject.subject.id
        ).order_by(WebhookEndpoint.created_at.desc())
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def get_platform_endpoint(
        self, session: AsyncReadSession, auth_subject: AuthSubject[Platform], id: UUID
    ) -> WebhookEndpoint:
        repository = WebhookEndpointRepository.from_session(session)
        endpoint = await repository.get_by_platform(auth_subject.subject.id, id)
        if endpoint is None:
            raise ResourceNotFound()
        return endpoint

    async def create_platform_endpoint(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform],
        create_schema: PlatformWebhookEndpointCreate,
    ) -> WebhookEndpoint:
        return await self._create_endpoint(session, auth_subject.subject, create_schema)

    async def _create_endpoint(
        self,
        session: AsyncSession,
        owner: Organization | Platform,
        create_schema: WebhookEndpointCreate | PlatformWebhookEndpointCreate,
    ) -> WebhookEndpoint:
        repository = WebhookEndpointRepository.from_session(session)
        secret: str
        secret_generated_at: datetime.datetime | None
        if (
            isinstance(create_schema, DeprecatedWebhookEndpointCreateWithSecret)
            and create_schema.secret is not None
        ):
            secret = create_schema.secret
            # The secret is provided by the user and therefore not generated by us.
            secret_generated_at = None
        else:
            secret = generate_webhook_secret()
            secret_generated_at = utc_now()

        id = WebhookEndpoint.generate_id()
        fields = create_schema.model_dump(
            exclude={"secret", "organization_id"}, by_alias=True
        )
        if isinstance(owner, Platform):
            fields["api_version"] = V2027_01
        endpoint = await repository.create(
            WebhookEndpoint(
                **fields,
                id=id,
                secret_encrypted=await WebhookEndpoint.encrypt_secret(id, secret),
                secret_generated_at=secret_generated_at,
                organization=owner if isinstance(owner, Organization) else None,
                platform=owner if isinstance(owner, Platform) else None,
            ),
            flush=True,
        )

        return endpoint

    async def update_endpoint(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        endpoint: WebhookEndpoint,
        update_schema: WebhookEndpointUpdate | PlatformWebhookEndpointUpdate,
    ) -> WebhookEndpoint:
        await self._authorize_endpoint_write(session, auth_subject, endpoint)
        update_dict = update_schema.model_dump()
        if endpoint.format == WebhookFormat.mcp and update_dict.keys() - {"enabled"}:
            raise MCPWebhookEndpointReadOnly()
        repository = WebhookEndpointRepository.from_session(session)

        is_enabling = update_schema.enabled is True and not endpoint.enabled
        if is_enabling:
            try:
                validate_hostname(AnyUrl(endpoint.url))
            except ValueError as e:
                raise PolarRequestValidationError(
                    [
                        {
                            "type": "value_error",
                            "loc": ("body", "enabled"),
                            "msg": "Cannot enable a webhook endpoint with an invalid URL. Please update the URL first.",
                            "input": update_schema.enabled,
                        }
                    ]
                ) from e

        if "secret" in update_dict:
            update_dict["secret_encrypted"] = await WebhookEndpoint.encrypt_secret(
                endpoint.id, update_dict.pop("secret")
            )
            update_dict["secret_generated_at"] = None

        return await repository.update(
            endpoint,
            update_dict=update_dict,
        )

    async def reset_endpoint_secret(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        endpoint: WebhookEndpoint,
    ) -> WebhookEndpoint:
        await self._authorize_endpoint_write(session, auth_subject, endpoint)
        if endpoint.format == WebhookFormat.mcp:
            raise MCPWebhookEndpointReadOnly()
        repository = WebhookEndpointRepository.from_session(session)
        secret = generate_webhook_secret()
        return await repository.update(
            endpoint,
            update_dict={
                "secret_encrypted": await WebhookEndpoint.encrypt_secret(
                    endpoint.id, secret
                ),
                "secret_generated_at": utc_now(),
            },
        )

    async def delete_endpoint(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        endpoint: WebhookEndpoint,
    ) -> WebhookEndpoint:
        await self._authorize_endpoint_write(session, auth_subject, endpoint)
        repository = WebhookEndpointRepository.from_session(session)
        return await repository.soft_delete(endpoint)

    async def list_deliveries(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        *,
        endpoint_id: Sequence[UUID] | None = None,
        start_timestamp: datetime.datetime | None = None,
        end_timestamp: datetime.datetime | None = None,
        succeeded: bool | None = None,
        query: str | None = None,
        http_code_class: Literal["2xx", "3xx", "4xx", "5xx"] | None = None,
        event_type: Sequence[WebhookEventType] | None = None,
        pagination: PaginationParams,
    ) -> tuple[Sequence[WebhookDelivery], int]:
        repository = WebhookDeliveryRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.organization_manage
        )

        statement = repository.get_statement_by_org_ids(org_ids)
        if endpoint_id is not None:
            endpoint_repository = WebhookEndpointRepository.from_session(session)
            allowed_endpoint_ids = await endpoint_repository.get_accessible_ids(
                org_ids, endpoint_id
            )
            if not allowed_endpoint_ids:
                return [], 0
            statement = statement.where(
                WebhookDelivery.webhook_endpoint_id.in_(allowed_endpoint_ids)
            )

        statement = repository.apply_filters(
            statement,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            succeeded=succeeded,
            query=query,
            http_code_class=http_code_class,
            event_type=event_type,
        )
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def list_platform_deliveries(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform],
        filters: WebhookDeliveryListParams,
        pagination: PaginationParams,
    ) -> tuple[Sequence[WebhookDelivery], int]:
        repository = WebhookDeliveryRepository.from_session(session)
        statement = repository.get_statement_by_platform(
            auth_subject.subject.id, filters.endpoint_id
        )
        statement = repository.apply_filters(
            statement,
            start_timestamp=filters.start_timestamp,
            end_timestamp=filters.end_timestamp,
            succeeded=filters.succeeded,
            query=filters.query,
            http_code_class=filters.http_code_class,
            event_type=filters.event_type,
        )
        return await repository.paginate(
            statement, limit=pagination.limit, page=pagination.page
        )

    async def redeliver_platform_event(
        self, session: AsyncSession, auth_subject: AuthSubject[Platform], id: UUID
    ) -> None:
        repository = WebhookEventRepository.from_session(session)
        event = await repository.get_by_platform(auth_subject.subject.id, id)
        if event is None:
            raise ResourceNotFound()
        enqueue_job("webhook_event.send", webhook_event_id=event.id, redeliver=True)

    async def redeliver_event(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        id: UUID,
    ) -> None:
        repository = WebhookEventRepository.from_session(session)
        org_ids = await get_accessible_org_ids(
            session, auth_subject, permission=OrganizationPermission.organization_manage
        )
        statement = repository.get_statement_by_org_ids(org_ids).where(
            WebhookEvent.id == id
        )
        event = await repository.get_one_or_none(statement)

        if event is None:
            raise ResourceNotFound()

        enqueue_job("webhook_event.send", webhook_event_id=event.id, redeliver=True)

    async def on_event_success(self, session: AsyncSession, id: UUID) -> None:
        """
        Helper to hook into the event success event.

        Useful to trigger logic that might wait for an event to be delivered.
        """
        repository = WebhookEventRepository.from_session(session)
        event = await repository.get_by_id(id, options=repository.get_eager_options())
        if event is None:
            raise EventDoesNotExist(id)

        if not event.succeeded:
            raise EventNotSuccessul(id)

        if event.webhook_endpoint.platform_id is not None:
            return

        if event.webhook_endpoint.format != WebhookFormat.raw:
            return

        if event.payload is None:
            return

        payload = json.loads(event.payload)
        if "data" not in payload:
            return

        if event.type == WebhookEventType.checkout_updated:
            checkout_repository = CheckoutRepository.from_session(session)

            checkout = await checkout_repository.get_by_id(UUID(payload["data"]["id"]))
            assert checkout is not None
            await publish_checkout_event(
                checkout.client_secret,
                CheckoutEvent.webhook_event_delivered,
                {"status": checkout.status},
            )

    async def on_event_failed(self, session: AsyncSession, id: UUID) -> None:
        """
        Helper to hook into the event failed event.

        Detects consecutive failures and disables the endpoint if threshold is exceeded.
        """
        webhook_event_repository = WebhookEventRepository.from_session(session)
        event = await webhook_event_repository.get_by_id(
            id, options=webhook_event_repository.get_eager_options()
        )
        if event is None:
            raise EventDoesNotExist(id)

        if event.succeeded is not False:
            return

        endpoint = event.webhook_endpoint
        if not endpoint.enabled:
            return

        recent_outcomes = (
            await webhook_event_repository.get_recent_outcomes_by_endpoint(
                endpoint.id, limit=settings.WEBHOOK_FAILURE_THRESHOLD
            )
        )

        if len(recent_outcomes) >= settings.WEBHOOK_FAILURE_THRESHOLD and all(
            succeeded is False for succeeded in recent_outcomes
        ):
            webhook_endpoint_repository = WebhookEndpointRepository.from_session(
                session
            )
            if endpoint.format == WebhookFormat.mcp:
                log.warning(
                    "Deleting MCP subscription due to consecutive failures",
                    webhook_endpoint_id=endpoint.id,
                    failure_count=len(recent_outcomes),
                )
                await webhook_endpoint_repository.soft_delete(endpoint)
                return

            log.warning(
                "Disabling webhook endpoint due to consecutive failures",
                webhook_endpoint_id=endpoint.id,
                failure_count=len(recent_outcomes),
            )
            await webhook_endpoint_repository.update(
                endpoint, update_dict={"enabled": False}, flush=True
            )

            # Mark all pending events as skipped
            pending_events = await webhook_event_repository.get_pending_by_endpoint(
                endpoint.id
            )
            for pending_event in pending_events:
                pending_event.skipped = True
                session.add(pending_event)

            if pending_events:
                log.info(
                    "Marked pending events as skipped",
                    webhook_endpoint_id=endpoint.id,
                    count=len(pending_events),
                )

            # Send email to all organization members
            organization_id = endpoint.organization_id
            if organization_id is None:
                return
            user_organizations = await user_organization_service.list_by_org(
                session, organization_id
            )

            if user_organizations:
                # User and Organization are eagerly loaded
                organization = user_organizations[0].organization
                dashboard_url = settings.generate_frontend_url(
                    organization.dashboard_path("/settings/webhooks")
                )

                for user_org in user_organizations:
                    user = user_org.user
                    email = EmailAdapter.validate_python(
                        {
                            "template": "webhook_endpoint_disabled",
                            "props": {
                                "email": user.email,
                                "organization": organization,
                                "webhook_endpoint_url": endpoint.url,
                                "dashboard_url": dashboard_url,
                            },
                        }
                    )

                    enqueue_email_template(
                        email,
                        to_email_addr=user.email,
                        subject=f"Webhook endpoint disabled for {organization.display_name}",
                    )

    async def get_database_clock(self, session: AsyncSession) -> datetime.datetime:
        """Webhook timestamps share the database clock, which orders the events of
        one transaction and compares with what other requests read."""
        return await WebhookEventRepository.from_session(session).get_database_clock()

    async def count_earlier_pending_events(
        self, session: AsyncSession, event: WebhookEvent
    ) -> int:
        repository = WebhookEventRepository.from_session(session)
        return await repository.count_earlier_pending(
            event, max_age=settings.WEBHOOK_FIFO_GUARD_MAX_AGE
        )

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.checkout_created],
        data: Checkout,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.checkout_updated],
        data: Checkout,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.checkout_expired],
        data: Checkout,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_created],
        data: Customer,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_updated],
        data: Customer,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_deleted],
        data: Customer,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_state_changed],
        data: CustomerState,
        *,
        timestamp: datetime.datetime,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_seat_assigned],
        data: CustomerSeat,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_seat_claimed],
        data: CustomerSeat,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.customer_seat_revoked],
        data: CustomerSeat,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.member_created],
        data: Member,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.member_updated],
        data: Member,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.member_deleted],
        data: Member,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.order_created],
        data: Order,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.order_updated],
        data: Order,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.order_paid],
        data: Order,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.order_refunded],
        data: Order,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_created],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_updated],
        data: Subscription,
        *,
        previous_product_name: str | None = None,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_active],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_canceled],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_uncanceled],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_cycled],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_revoked],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_past_due],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_paused],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_resumed],
        data: Subscription,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.subscription_migrated],
        data: Subscription,
        *,
        provider: str,
        provider_subscription_id: str,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.refund_created],
        data: Refund,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.refund_updated],
        data: Refund,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.dispute_created],
        data: Dispute,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.dispute_updated],
        data: Dispute,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.product_created],
        data: Product,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.product_updated],
        data: Product,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.discount_created],
        data: Discount,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.discount_updated],
        data: Discount,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.discount_deleted],
        data: Discount,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.organization_updated],
        data: Organization,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_created],
        data: Benefit,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_updated],
        data: Benefit,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_grant_created],
        data: BenefitGrant,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_grant_updated],
        data: BenefitGrant,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_grant_cycled],
        data: BenefitGrant,
    ) -> list[WebhookEvent]: ...

    @overload
    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: Literal[WebhookEventType.benefit_grant_revoked],
        data: BenefitGrant,
    ) -> list[WebhookEvent]: ...

    async def send(
        self,
        session: AsyncSession,
        target: Organization,
        event: WebhookEventType,
        data: object,
        *,
        timestamp: datetime.datetime | None = None,
        **payload_fields: object,
    ) -> list[WebhookEvent]:
        if timestamp is None:
            timestamp = await self.get_database_clock(session)
        payload = WebhookPayloadTypeAdapter.validate_python(
            {
                "type": event,
                "timestamp": timestamp,
                "organization_id": target.id,
                "external_organization_id": target.external_id,
                "data": data,
                # Set arbitrary version to build a base payload,
                # each endpoint will make a copy and set their own version.
                "api_version": CURRENT_API_VERSION,
                **payload_fields,
            }
        )

        # Publish to eventstream for CLI listeners, regardless of webhook endpoints
        await publish_webhook_event(
            organization_id=target.id,
            payload=payload.get_raw_payload(),
        )

        events: list[WebhookEvent] = []
        repository = WebhookEndpointRepository.from_session(session)
        for endpoint in await repository.get_event_targets(target, event):
            endpoint_payload = payload.model_copy(
                update={
                    "api_version": endpoint.api_version,
                    "event_id": generate_uuid(),
                }
            )
            try:
                payload_data = endpoint_payload.get_payload(endpoint.format, target)
                event_type = WebhookEvent(
                    organization=target,
                    id=endpoint_payload.event_id,
                    created_at=endpoint_payload.timestamp,
                    webhook_endpoint=endpoint,
                    type=event,
                    payload=payload_data,
                    api_version=endpoint_payload.api_version,
                )
                session.add(event_type)
                events.append(event_type)
                await session.flush()
                enqueue_job("webhook_event.send", webhook_event_id=event_type.id)
            except UnsupportedTarget as e:
                # Log the error but do not raise to not fail the whole request
                log.error(e.message)
                continue
            except SkipEvent:
                continue

        return events

    async def archive_events(
        self,
        session: AsyncSession,
        older_than: datetime.datetime,
        batch_size: int = 5000,
    ) -> None:
        log.debug(
            "Archive webhook events", older_than=older_than, batch_size=batch_size
        )

        while True:
            batch_subquery = (
                select(WebhookEvent.id)
                .where(
                    WebhookEvent.created_at < older_than,
                    WebhookEvent.payload.is_not(None),
                )
                .order_by(WebhookEvent.created_at.asc())
                .limit(batch_size)
            )
            statement = (
                update(WebhookEvent)
                .where(WebhookEvent.id.in_(batch_subquery))
                .values(payload=None)
            )

            # https://github.com/sqlalchemy/sqlalchemy/commit/67f62aac5b49b6d048ca39019e5bd123d3c9cfb2
            result = cast(CursorResult[WebhookEvent], await session.execute(statement))
            updated_count = result.rowcount

            await session.commit()

            log.debug("Archived webhook events batch", updated_count=updated_count)

            if updated_count < batch_size:
                break

    async def delete_expired_deliveries(
        self,
        session: AsyncSession,
        older_than: datetime.datetime,
        batch_size: int = 5000,
        sleep_seconds: float = 0.1,
    ) -> int:
        repository = WebhookDeliveryRepository.from_session(session)
        total_deleted = 0

        while True:
            ids = await repository.get_expired_ids(
                older_than=older_than, limit=batch_size
            )
            if not ids:
                break

            total_deleted += await repository.delete_by_ids(ids)
            await session.commit()

            if sleep_seconds > 0:
                await asyncio.sleep(sleep_seconds)

        return total_deleted

    async def _authorize_endpoint_write(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        endpoint: WebhookEndpoint,
    ) -> None:
        if endpoint.organization_id is None:
            if (
                not is_platform(auth_subject)
                or auth_subject.organization_ids is not None
                or Scope.platform_webhooks_write not in auth_subject.scopes
                or endpoint.platform_id != auth_subject.subject.id
            ):
                raise ResourceNotFound()
            return
        await assert_organization_permission(
            session,
            auth_subject,
            endpoint.organization_id,
            OrganizationPermission.organization_manage,
        )


webhook = WebhookService()
