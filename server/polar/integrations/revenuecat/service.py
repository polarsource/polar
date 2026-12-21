import dataclasses
from datetime import datetime, timedelta
from uuid import UUID

import structlog

from polar.exceptions import PolarRequestValidationError
from polar.kit.db.locking import pg_advisory_xact_lock
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import (
    Order,
    Refund,
    RevenueCatIntegration,
    RevenueCatSubscription,
    Subscription,
)
from polar.models.revenuecat_integration import RevenueCatIntegrationStatus
from polar.order.repository import OrderRepository
from polar.postgres import AsyncReadSession, AsyncSession
from polar.refund.repository import RefundRepository
from polar.subscription.repository import SubscriptionRepository
from polar.worker import enqueue_job, make_bulk_job_delay_calculator

from .client import (
    ExternalPayment,
    ExternalPurchase,
    ExternalSubscription,
    RevenueCatInvalidCredentials,
    RevenueCatRejected,
)
from .client import client as revenuecat_client
from .mapping import (
    build_order_payment,
    build_purchase,
    build_refund_payment,
    build_subscription,
    get_subscription_state,
    is_fully_refunded,
)
from .repository import (
    RevenueCatIntegrationRepository,
    RevenueCatSubscriptionRepository,
)

log: Logger = structlog.get_logger()


class RevenueCatService:
    async def get(
        self, session: AsyncReadSession, organization_id: UUID
    ) -> RevenueCatIntegration | None:
        repository = RevenueCatIntegrationRepository.from_session(session)
        return await repository.get_by_organization(organization_id)

    async def connect(
        self, session: AsyncSession, organization_id: UUID, api_key: str
    ) -> RevenueCatIntegration:
        try:
            await revenuecat_client.verify_api_key(api_key)
        except RevenueCatInvalidCredentials as e:
            raise PolarRequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", "api_key"),
                        "msg": e.message,
                        "input": None,
                    }
                ]
            ) from e

        await pg_advisory_xact_lock(session, "revenuecat_connect", organization_id)
        repository = RevenueCatIntegrationRepository.from_session(session)
        integration = await repository.get_by_organization(organization_id)
        if integration is None:
            id = RevenueCatIntegration.generate_id()
            return await repository.create(
                RevenueCatIntegration(
                    id=id,
                    organization_id=organization_id,
                    api_key_encrypted=await RevenueCatIntegration.encrypt_api_key(
                        id, api_key
                    ),
                ),
                flush=True,
            )

        integration = await repository.update(
            integration,
            update_dict={
                "api_key_encrypted": await RevenueCatIntegration.encrypt_api_key(
                    integration.id, api_key
                ),
                "status": RevenueCatIntegrationStatus.active,
                "last_error": None,
                "last_error_at": None,
            },
        )
        await self._enqueue_tracked_subscriptions(session, integration)
        return integration

    async def disconnect(
        self, session: AsyncSession, integration: RevenueCatIntegration
    ) -> None:
        repository = RevenueCatIntegrationRepository.from_session(session)
        await repository.delete(integration)

    async def enqueue_subscription(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        if await self._is_active(session, subscription.organization_id):
            enqueue_job("revenuecat.sync_subscription", subscription.id)

    async def enqueue_order(self, session: AsyncSession, order: Order) -> None:
        if await self._is_active(session, order.organization_id):
            enqueue_job("revenuecat.sync_order", order.id, utc_now().isoformat())

    async def enqueue_refund(
        self, session: AsyncSession, refund: Refund, order: Order
    ) -> None:
        if await self._is_active(session, order.organization_id):
            enqueue_job("revenuecat.sync_refund", refund.id)

    async def sync_subscription(
        self, session: AsyncSession, subscription_id: UUID
    ) -> None:
        await self._sync_subscription(session, subscription_id, payment=None)

    async def sync_order(
        self, session: AsyncSession, order_id: UUID, paid_at: datetime
    ) -> None:
        repository = OrderRepository.from_session(session)
        order = await repository.get_by_id(
            order_id, options=repository.get_eager_options()
        )
        if order is None:
            return

        payment = build_order_payment(order, paid_at)
        if order.subscription_id is not None:
            await self._sync_subscription(
                session, order.subscription_id, payment=payment, paid=True
            )
            return

        integration = await self._get_active(session, order.organization_id)
        app_user_id = order.customer.external_id
        if integration is None or app_user_id is None or order.product_id is None:
            return
        await self._report(
            session,
            integration,
            purchase=build_purchase(
                order, app_user_id=app_user_id, refunded=is_fully_refunded(order)
            ),
            payment=payment,
        )

    async def sync_refund(self, session: AsyncSession, refund_id: UUID) -> None:
        repository = RefundRepository.from_session(session)
        order_repository = OrderRepository.from_session(session)
        refund = await repository.get_by_id(
            refund_id,
            options=repository.get_eager_options(
                order_options=order_repository.get_eager_options()
            ),
        )
        if refund is None or refund.order is None:
            return

        order = refund.order
        integration = await self._get_active(session, order.organization_id)
        # RevenueCat never heard of orders older than the integration.
        if integration is None or order.created_at < integration.created_at:
            return

        payment = build_refund_payment(refund, order)
        if order.subscription_id is not None:
            subscription_repository = RevenueCatSubscriptionRepository.from_session(
                session
            )
            if await subscription_repository.get_by_subscription(order.subscription_id):
                await self._report(session, integration, purchase=None, payment=payment)
            return

        app_user_id = order.customer.external_id
        if app_user_id is None or order.product_id is None:
            return
        refunded = refund.revoke_benefits or is_fully_refunded(order)
        await self._report(
            session,
            integration,
            purchase=build_purchase(order, app_user_id=app_user_id, refunded=True)
            if refunded
            else None,
            payment=payment,
        )

    async def _sync_subscription(
        self,
        session: AsyncSession,
        subscription_id: UUID,
        *,
        payment: ExternalPayment | None,
        paid: bool = False,
    ) -> None:
        # Held until the commit, so that two jobs can't report the same period from
        # different states, and the subscription is read after the previous report.
        await pg_advisory_xact_lock(session, "revenuecat_subscription", subscription_id)

        repository = SubscriptionRepository.from_session(session)
        subscription = await repository.get_by_id(
            subscription_id, options=repository.get_eager_options()
        )
        if subscription is None:
            return
        integration = await self._get_active(session, subscription.organization_id)
        if integration is None:
            return

        reported_repository = RevenueCatSubscriptionRepository.from_session(session)
        reported = await reported_repository.get_by_subscription(subscription_id)
        app_user_id = (
            reported.app_user_id
            if reported is not None
            else subscription.customer.external_id
        )
        if app_user_id is None:
            return

        now = utc_now()
        state = get_subscription_state(subscription, reported, now)
        if state is None:
            return
        # Wait for the first payment, so RevenueCat gets the purchase and its price
        # together. A trial has none.
        if reported is None and not paid and state.status != "trialing":
            return

        if reported is not None and state.matches(reported):
            if payment is not None:
                await self._report(session, integration, purchase=None, payment=payment)
            return

        # RevenueCat ignores updates that aren't strictly later than the last one.
        reported_at = (
            now
            if reported is None
            else max(now, reported.reported_at + timedelta(milliseconds=1))
        )
        if not await self._report(
            session,
            integration,
            purchase=build_subscription(
                subscription, state, app_user_id=app_user_id, reported_at=reported_at
            ),
            payment=payment,
        ):
            return

        values = {**dataclasses.asdict(state), "reported_at": reported_at}
        if reported is None:
            await reported_repository.create(
                RevenueCatSubscription(
                    integration_id=integration.id,
                    subscription_id=subscription.id,
                    app_user_id=app_user_id,
                    **values,
                )
            )
        else:
            await reported_repository.update(reported, update_dict=values)

    async def _report(
        self,
        session: AsyncSession,
        integration: RevenueCatIntegration,
        *,
        purchase: ExternalSubscription | ExternalPurchase | None,
        payment: ExternalPayment | None,
    ) -> bool:
        """Return whether RevenueCat accepted the report. Errors worth retrying are
        raised, the others are shown to the merchant on the integration."""
        api_key = await integration.get_api_key()
        try:
            await revenuecat_client.report(api_key, purchase=purchase, payment=payment)
        except (RevenueCatInvalidCredentials, RevenueCatRejected) as e:
            log.warning(
                "revenuecat.report_rejected",
                integration_id=integration.id,
                organization_id=integration.organization_id,
                error=type(e).__name__,
            )
            update_dict = {"last_error": e.message, "last_error_at": utc_now()}
            if isinstance(e, RevenueCatInvalidCredentials):
                update_dict["status"] = RevenueCatIntegrationStatus.invalid_credentials
            repository = RevenueCatIntegrationRepository.from_session(session)
            await repository.update(integration, update_dict=update_dict)
            return False
        return True

    async def _enqueue_tracked_subscriptions(
        self, session: AsyncSession, integration: RevenueCatIntegration
    ) -> None:
        repository = RevenueCatSubscriptionRepository.from_session(session)
        subscription_ids = await repository.list_subscription_ids(integration.id)
        calculate_delay = make_bulk_job_delay_calculator(len(subscription_ids))
        for index, subscription_id in enumerate(subscription_ids):
            enqueue_job(
                "revenuecat.sync_subscription",
                subscription_id,
                delay=calculate_delay(index),
            )

    async def _get_active(
        self, session: AsyncSession, organization_id: UUID
    ) -> RevenueCatIntegration | None:
        repository = RevenueCatIntegrationRepository.from_session(session)
        return await repository.get_active_by_organization(organization_id)

    async def _is_active(self, session: AsyncSession, organization_id: UUID) -> bool:
        return await self._get_active(session, organization_id) is not None


revenuecat = RevenueCatService()
