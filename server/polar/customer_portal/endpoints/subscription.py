from typing import Annotated

import structlog
from fastapi import Depends, Query

from polar.exceptions import NotPermitted, ResourceNotFound
from polar.kit.db.postgres import AsyncSession
from polar.kit.pagination import ListResource, PaginationParamsQuery
from polar.kit.sorting import Sorting, SortingGetter
from polar.models import Subscription
from polar.openapi import APITag
from polar.order.service import PaymentFailed
from polar.postgres import get_db_session
from polar.redis import Redis, get_redis
from polar.routing import APIRouter
from polar.subscription import legacy_preview
from polar.subscription.schemas import (
    SubscriptionCancelPreview,
    SubscriptionChangePreview,
    SubscriptionChargePreview,
    SubscriptionID,
    SubscriptionMeterChargePreview,
)
from polar.subscription.service import (
    AlreadyCanceledSubscription,
    SubscriptionNotScheduledToCancel,
)
from polar.subscription.service import subscription as subscription_service

from .. import auth
from ..schemas.subscription import (
    CustomerPortalSubscriptionListParams,
    CustomerSubscription,
    CustomerSubscriptionChange,
    CustomerSubscriptionChangePreview,
    CustomerSubscriptionRevoke,
    CustomerSubscriptionUpdate,
)
from ..service.subscription import (
    CustomerSubscriptionSortProperty,
    PauseResumeNotAllowed,
    PaymentMethodRequired,
    RevokeNotAllowed,
    UpdateSubscriptionPlanNotAllowed,
    UpdateSubscriptionSeatsNotAllowed,
    UpdateSubscriptionUnitsNotAllowed,
)
from ..service.subscription import (
    customer_subscription as customer_subscription_service,
)
from ..utils import get_audit_context

log = structlog.get_logger()

router = APIRouter(prefix="/subscriptions", tags=["subscriptions", APITag.public])

SubscriptionNotFound = {
    "description": "Customer subscription was not found.",
    "model": ResourceNotFound.schema(),
}

ListSorting = Annotated[
    list[Sorting[CustomerSubscriptionSortProperty]],
    Depends(SortingGetter(CustomerSubscriptionSortProperty, ["-started_at"])),
]


@router.get(
    "/", summary="List Subscriptions", response_model=ListResource[CustomerSubscription]
)
async def list(
    filters: Annotated[CustomerPortalSubscriptionListParams, Query()],
    auth_subject: auth.CustomerPortalUnionRead,
    pagination: PaginationParamsQuery,
    sorting: ListSorting,
    session: AsyncSession = Depends(get_db_session),
) -> ListResource[CustomerSubscription]:
    """List subscriptions of the authenticated customer."""
    results, count = await customer_subscription_service.list(
        session,
        auth_subject,
        product_id=filters.product_id,
        active=filters.active,
        query=filters.query,
        pagination=pagination,
        sorting=sorting,
    )

    return ListResource.from_paginated_results(
        [CustomerSubscription.model_validate(result) for result in results],
        count,
        pagination,
    )


@router.get(
    "/{id}",
    summary="Get Subscription",
    response_model=CustomerSubscription,
    responses={404: SubscriptionNotFound},
)
async def get(
    id: SubscriptionID,
    auth_subject: auth.CustomerPortalUnionRead,
    session: AsyncSession = Depends(get_db_session),
) -> Subscription:
    """Get a subscription for the authenticated customer."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id
    )

    if subscription is None:
        raise ResourceNotFound()

    return subscription


@router.get(
    "/{id}/charge-preview",
    summary="Preview Next Charge For Active Subscription",
    response_model=SubscriptionChargePreview,
    responses={404: SubscriptionNotFound},
    tags=[APITag.private],
)
async def get_charge_preview(
    id: SubscriptionID,
    auth_subject: auth.CustomerPortalUnionRead,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> SubscriptionChargePreview:
    """Get current period usage and cost breakdown for a subscription."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id
    )

    if subscription is None:
        raise ResourceNotFound()

    # Allow active/trialing subscriptions, and paused subscriptions scheduled to
    # auto-resume — they still have an upcoming charge when they resume.
    is_resumable_pause = (
        subscription.status == "paused" and subscription.resumes_at is not None
    )
    if subscription.status not in ("active", "trialing") and not is_resumable_pause:
        raise ResourceNotFound()

    # If subscription will end (cancel_at_period_end or ends_at), ensure there's still a charge coming
    if (
        subscription.cancel_at_period_end or subscription.ends_at
    ) and subscription.ended_at:
        raise ResourceNotFound()

    charge_preview = await legacy_preview.to_charge_preview(
        session, await subscription_service.preview_orders(session, redis, subscription)
    )
    if charge_preview is None:
        raise ResourceNotFound()
    return charge_preview


@router.get(
    "/{id}/meter-charge-preview",
    summary="Preview Usage Charge For Active Subscription",
    response_model=SubscriptionMeterChargePreview,
    responses={404: SubscriptionNotFound},
    tags=[APITag.private],
)
async def get_meter_charge_preview(
    id: SubscriptionID,
    auth_subject: auth.CustomerPortalUnionRead,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> SubscriptionMeterChargePreview:
    """
    Get a preview of the usage charge settled at the end of the current meter cycle.

    Only available when the meter cycle ends before the next subscription invoice;
    otherwise usage is part of the charge preview.
    """
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id
    )

    if subscription is None or not subscription_service.bills_usage_on_meter_cycle(
        subscription
    ):
        raise ResourceNotFound()

    return legacy_preview.to_meter_charge_preview(
        await subscription_service.preview_orders(session, redis, subscription)
    )


@router.get(
    "/{id}/cancel-preview",
    summary="Preview Subscription Cancellation",
    response_model=SubscriptionCancelPreview,
    responses={404: SubscriptionNotFound},
    tags=[APITag.private],
)
async def get_cancel_preview(
    id: SubscriptionID,
    auth_subject: auth.CustomerPortalUnionRead,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> SubscriptionCancelPreview:
    """Preview the effect of cancelling a subscription right now."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id
    )

    if subscription is None:
        raise ResourceNotFound()

    if not subscription.can_cancel(True):
        return SubscriptionCancelPreview(
            stops_collection=False, outstanding_amount=None
        )
    stops_collection = await subscription_service.revoke_stops_collection(
        session, subscription
    )
    return legacy_preview.to_cancel_preview(
        await subscription_service.preview_revoke_orders(
            session, redis, subscription, bill_usage=False
        ),
        stops_collection=stops_collection,
    )


@router.post(
    "/{id}/change-preview",
    summary="Preview Subscription Change",
    response_model=CustomerSubscriptionChangePreview,
    responses={
        403: {
            "description": "Previewing this change is not allowed.",
            "model": AlreadyCanceledSubscription.schema()
            | UpdateSubscriptionPlanNotAllowed.schema()
            | UpdateSubscriptionSeatsNotAllowed.schema()
            | UpdateSubscriptionUnitsNotAllowed.schema(),
        },
        404: SubscriptionNotFound,
    },
    tags=[APITag.private],
)
async def preview_change(
    id: SubscriptionID,
    change: CustomerSubscriptionChange,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> SubscriptionChangePreview:
    """Preview what a subscription change would cost, without applying it."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id
    )

    if subscription is None:
        raise ResourceNotFound()

    return legacy_preview.to_change_preview(
        await customer_subscription_service.preview_orders(
            session, redis, subscription, change=change
        )
    )


@router.patch(
    "/{id}",
    summary="Update Subscription",
    response_model=CustomerSubscription,
    responses={
        200: {"description": "Customer subscription updated."},
        402: {
            "description": "Payment required to apply the subscription update.",
            "model": PaymentFailed.schema(),
        },
        403: {
            "description": (
                "Customer subscription is already canceled "
                "or will be at the end of the period, "
                "the user lacks billing permissions, "
                "or pausing/resuming is not enabled for the organization."
            ),
            "model": AlreadyCanceledSubscription.schema()
            | PauseResumeNotAllowed.schema()
            | UpdateSubscriptionPlanNotAllowed.schema()
            | UpdateSubscriptionSeatsNotAllowed.schema()
            | UpdateSubscriptionUnitsNotAllowed.schema(),
        },
        404: SubscriptionNotFound,
        409: {
            "description": (
                "The subscription has no payment method to charge, "
                "or is not scheduled to be canceled."
            ),
            "model": PaymentMethodRequired.schema()
            | SubscriptionNotScheduledToCancel.schema(),
        },
    },
)
async def update(
    id: SubscriptionID,
    subscription_update: CustomerSubscriptionUpdate,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Subscription:
    """Update a subscription of the authenticated customer."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id, for_update=True
    )

    if subscription is None:
        raise ResourceNotFound()

    log.info(
        "customer_portal.subscription.update",
        subscription_id=id,
        updated_fields=sorted(subscription_update.model_fields_set),
        updates=subscription_update.model_dump(
            include={
                "product_id",
                "cancel_at_period_end",
                "cancellation_reason",
                "pause_at_period_end",
                "resume",
            },
            exclude_unset=True,
        ),
        **get_audit_context(auth_subject),
    )
    return await customer_subscription_service.update(
        session, subscription, updates=subscription_update
    )


@router.delete(
    "/{id}",
    summary="Cancel Subscription",
    response_model=CustomerSubscription,
    responses={
        200: {"description": "Customer subscription is canceled."},
        403: {
            "description": (
                "Customer subscription is already canceled "
                "or will be at the end of the period, "
                "or the user lacks billing permissions."
            ),
            "model": AlreadyCanceledSubscription.schema(),
        },
        404: SubscriptionNotFound,
    },
)
async def cancel(
    id: SubscriptionID,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Subscription:
    """Cancel a subscription of the authenticated customer."""
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id, for_update=True
    )

    if subscription is None:
        raise ResourceNotFound()

    log.info(
        "customer_portal.subscription.cancel",
        subscription_id=id,
        **get_audit_context(auth_subject),
    )
    return await customer_subscription_service.cancel(session, subscription)


# TODO(api-vNext): fold this into DELETE /{id} as a hard-revoke to mirror the
# merchant API. Kept as a separate private endpoint for now because the public
# DELETE cancels at period end and has external usage we can't break mid-version.
@router.post(
    "/{id}/revoke",
    summary="Revoke Subscription",
    response_model=CustomerSubscription,
    responses={
        200: {"description": "Customer subscription is revoked."},
        403: {
            "description": (
                "Customer subscription is already canceled "
                "or the user lacks billing permissions."
            ),
            "model": AlreadyCanceledSubscription.schema() | NotPermitted.schema(),
        },
        409: {
            "description": "This subscription cannot be revoked in its current state.",
            "model": RevokeNotAllowed.schema(),
        },
        404: SubscriptionNotFound,
    },
    tags=[APITag.private],
)
async def revoke(
    id: SubscriptionID,
    revoke: CustomerSubscriptionRevoke,
    auth_subject: auth.CustomerPortalUnionBillingWrite,
    session: AsyncSession = Depends(get_db_session),
) -> Subscription:
    """Revoke a subscription immediately, stopping any further payment attempts.

    Only allowed while the subscription is past-due and the organization has no
    benefit revocation grace period.
    """
    subscription = await customer_subscription_service.get_by_id(
        session, auth_subject, id, for_update=True
    )

    if subscription is None:
        raise ResourceNotFound()

    log.info(
        "customer_portal.subscription.revoke",
        subscription_id=id,
        **get_audit_context(auth_subject),
    )
    return await customer_subscription_service.revoke(
        session,
        subscription,
        reason=revoke.cancellation_reason,
        comment=revoke.cancellation_comment,
    )
