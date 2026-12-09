import typing
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Select,
    String,
    and_,
    case,
    false,
    func,
    literal,
    or_,
    select,
    true,
    update,
)
from sqlalchemy.orm import joinedload, with_polymorphic

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.kit.repository.base import Options
from polar.models import (
    Customer,
    Order,
    Organization,
    OrganizationDomain,
    OrganizationNote,
    OrganizationSSOConnection,
    PayoutAccount,
    Subscription,
    User,
    UserOrganization,
)
from polar.models.discount import (
    Discount,
    DiscountDuration,
    DiscountPercentage,
    DiscountType,
)
from polar.models.order import OrderStatus
from polar.models.organization import (
    CAPABILITY_NAMES,
    STATUS_CAPABILITIES,
    OrganizationStatus,
    SnoozeType,
)
from polar.models.organization_review import OrganizationReview
from polar.models.subscription import SubscriptionStatus
from polar.models.user_organization import OrganizationRole

from .sorting import OrganizationSortProperty

# Maximum orgs the unsnooze cron processes per run. Bounds worst-case
# transaction size when many time-based snoozes expire in the same window.
UNSNOOZE_EXPIRED_BATCH_SIZE = 500

# Maximum orgs the auto-offboard cron processes per run.
OFFBOARD_EXPIRED_BATCH_SIZE = 500

# Maximum orgs the subscription-cancellation cron processes per run.
CANCEL_SUBSCRIPTIONS_BATCH_SIZE = 500

# ``offboarded``, not ``offboarding``: offboarding intentionally keeps renewals
# on during the wind-down, so subscriptions are only cancelled once it completes.
SUBSCRIPTION_CANCELLATION_STATUSES = (
    OrganizationStatus.DENIED,
    OrganizationStatus.BLOCKED,
    OrganizationStatus.OFFBOARDED,
)


def _transition_capabilities_expression(
    previous_statuses: Sequence[OrganizationStatus], status: OrganizationStatus
) -> ColumnElement[typing.Any]:
    def _bool(value: bool) -> ColumnElement[bool]:
        return true() if value else false()

    new_defaults = STATUS_CAPABILITIES[status]
    entries: list[ColumnElement[typing.Any]] = []
    for name in CAPABILITY_NAMES:
        current = Organization.capabilities[name].as_boolean()
        is_previous_default = or_(
            *(
                and_(
                    Organization.status == previous_status,
                    func.coalesce(
                        current,
                        _bool(STATUS_CAPABILITIES[previous_status][name]),
                    )
                    == _bool(STATUS_CAPABILITIES[previous_status][name]),
                )
                for previous_status in previous_statuses
            )
        )
        entries.append(literal(name, String))
        entries.append(
            case((is_previous_default, _bool(new_defaults[name])), else_=current)
        )
    return func.jsonb_build_object(*entries)


class OrganizationRepository(
    RepositorySortingMixin[Organization, OrganizationSortProperty],
    RepositorySoftDeletionIDMixin[Organization, UUID],
    RepositorySoftDeletionMixin[Organization],
    RepositoryBase[Organization],
):
    model = Organization

    @typing.overload
    async def get_by_id(
        self,
        id: UUID,
        *,
        options: Options = (),
        include_deleted: bool = False,
        include_blocked: bool = False,
        for_update: typing.Literal[False] = False,
    ) -> Organization | None: ...

    @typing.overload
    async def get_by_id(
        self,
        id: UUID,
        *,
        options: Options = (),
        include_deleted: bool = False,
        include_blocked: bool = False,
        for_update: typing.Literal[True],
        nowait: bool = False,
    ) -> Organization | None: ...

    async def get_by_id(
        self,
        id: UUID,
        *,
        options: Options = (),
        include_deleted: bool = False,
        include_blocked: bool = False,
        for_update: bool = False,
        nowait: bool = False,
    ) -> Organization | None:
        statement = (
            self.get_base_statement(include_deleted=include_deleted)
            .where(self.model.id == id)
            .options(*options)
        )

        if not include_blocked:
            statement = statement.where(self.model.status != OrganizationStatus.BLOCKED)

        if for_update:
            statement = statement.with_for_update(of=self.model, nowait=nowait)

        return await self.get_one_or_none(statement)

    async def get_by_account(self, account_id: UUID) -> Organization | None:
        """Get the organization that owns the given account."""
        statement = self.get_base_statement().where(
            Organization.account_id == account_id,
            Organization.status != OrganizationStatus.BLOCKED,
        )
        return await self.get_one_or_none(statement)

    async def get_by_id_with_payout_account(
        self,
        id: UUID,
        *,
        include_deleted: bool = False,
        include_blocked: bool = True,
    ) -> Organization | None:
        statement = (
            self.get_base_statement(include_deleted=include_deleted)
            .options(
                joinedload(Organization.payout_account).subqueryload(
                    PayoutAccount.admin
                )
            )
            .where(self.model.id == id)
        )

        if not include_blocked:
            statement = statement.where(self.model.status != OrganizationStatus.BLOCKED)

        return await self.get_one_or_none(statement)

    async def get_by_slug(
        self,
        slug: str,
        include_deleted: bool = False,
        *,
        platform_id: UUID | None = None,
    ) -> Organization | None:
        statement = self.get_base_statement(include_deleted=include_deleted).where(
            Organization.platform_id == platform_id, Organization.slug == slug
        )
        return await self.get_one_or_none(statement)

    async def get_sso_enforced_by_domain(self, domain: str) -> Organization | None:
        statement = (
            self.get_base_statement()
            .join(
                OrganizationDomain,
                OrganizationDomain.organization_id == Organization.id,
            )
            .where(
                OrganizationDomain.domain == domain,
                Organization.platform_id.is_(None),
                OrganizationDomain.verified_at.is_not(None),
                OrganizationDomain.deleted_at.is_(None),
                Organization.sso_enforced.is_(True),
                Organization.feature_settings["sso_enabled"].as_boolean(),
                select(OrganizationSSOConnection.id)
                .where(
                    OrganizationSSOConnection.organization_id == Organization.id,
                    OrganizationSSOConnection.enabled.is_(True),
                    OrganizationSSOConnection.deleted_at.is_(None),
                )
                .exists(),
            )
        )
        return await self.get_one_or_none(statement)

    async def slug_exists(self, slug: str, *, platform_id: UUID | None = None) -> bool:
        """Check if slug is taken or reserved, including by soft-deleted organizations.

        Soft-deleted organizations are included to prevent slug reuse,
        ensuring backoffice links continue to work.
        """
        if (
            await self.get_by_slug(slug, include_deleted=True, platform_id=platform_id)
            is not None
        ):
            return True
        return len(await self.get_all_reserving_slug(slug, platform_id=platform_id)) > 0

    async def get_all_reserving_slug(
        self, slug: str, *, platform_id: UUID | None = None
    ) -> list[Organization]:
        statement = self.get_base_statement(include_deleted=True).where(
            Organization.platform_id == platform_id,
            Organization.slug_history.contains([{"slug": slug}]),
        )
        organizations = await self.get_all(statement)
        return [
            organization
            for organization in organizations
            if organization.reserves_slug(slug)
        ]

    async def has_orders(self, organization_id: UUID) -> bool:
        statement = select(
            select(Order.id).where(Order.organization_id == organization_id).exists()
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def external_id_exists(self, platform_id: UUID, external_id: str) -> bool:
        statement = self.get_base_statement(include_deleted=True).where(
            Organization.platform_id == platform_id,
            Organization.external_id == external_id,
        )
        return await self.get_one_or_none(statement) is not None

    async def get_by_customer(self, customer_id: UUID) -> Organization:
        statement = (
            self.get_base_statement()
            .join(Customer, Customer.organization_id == Organization.id)
            .where(Customer.id == customer_id)
        )
        return await self.get_one(statement)

    async def get_all_by_user(self, user: UUID) -> Sequence[Organization]:
        statement = (
            self.get_base_statement()
            .join(UserOrganization)
            .where(
                UserOrganization.user_id == user,
                ~UserOrganization.is_deleted,
                Organization.status != OrganizationStatus.BLOCKED,
            )
        )
        return await self.get_all(statement)

    async def get_all_by_account(
        self, account: UUID, *, options: Options = ()
    ) -> Sequence[Organization]:
        statement = (
            self.get_base_statement()
            .where(
                Organization.account_id == account,
                Organization.status != OrganizationStatus.BLOCKED,
            )
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_expired_time_based_snoozes(
        self, now: datetime, *, limit: int = UNSNOOZE_EXPIRED_BATCH_SIZE
    ) -> Sequence[Organization]:
        """Snoozed orgs whose TIME_BASED deadline has passed."""
        statement = (
            self.get_base_statement()
            .where(
                Organization.status == OrganizationStatus.SNOOZED,
                Organization.snooze_type == SnoozeType.TIME_BASED,
                Organization.snoozed_until.is_not(None),
                Organization.snoozed_until <= now,
            )
            .order_by(Organization.snoozed_until.asc())
            .limit(limit)
        )
        return await self.get_all(statement)

    async def get_offboarding_past_period(
        self, cutoff: datetime, *, limit: int = OFFBOARD_EXPIRED_BATCH_SIZE
    ) -> Sequence[Organization]:
        """Offboarding orgs past the merchant wind-down floor.

        Floor = when the org entered offboarding (``status_updated_at``,
        falling back to ``created_at``). The last-paid-order / chargeback
        gate is checked per org by the follow-up task, not here: a joined
        ``MAX(orders.created_at)`` timed out the production cron.
        """
        status_entered_at = func.coalesce(
            Organization.status_updated_at, Organization.created_at
        )
        statement = (
            self.get_base_statement()
            .where(
                Organization.status == OrganizationStatus.OFFBOARDING,
                status_entered_at <= cutoff,
            )
            .order_by(status_entered_at.asc())
            .limit(limit)
        )
        return await self.get_all(statement)

    async def get_status_cancellation_expired(
        self, cutoff: datetime, *, limit: int = CANCEL_SUBSCRIPTIONS_BATCH_SIZE
    ) -> Sequence[Organization]:
        """Orgs denied, blocked, or offboarded past the cutoff that still have a
        cancelable (billable or paused) subscription.

        The ``EXISTS`` gate makes the scan idempotent: once an org's
        subscriptions are all cancelled it drops out and is not re-enqueued.
        Falls back to ``created_at`` when ``status_updated_at`` is unset, so a
        terminal org with a legacy null timestamp is still wound down.
        """
        has_cancelable_subscription = (
            select(Subscription.id)
            .where(
                Subscription.organization_id == Organization.id,
                Subscription.status.in_(SubscriptionStatus.cancelable_statuses()),
                Subscription.ended_at.is_(None),
                Subscription.deleted_at.is_(None),
            )
            .correlate(Organization)
            .exists()
        )
        status_entered_at = func.coalesce(
            Organization.status_updated_at, Organization.created_at
        )
        statement = (
            self.get_base_statement()
            .where(
                Organization.status.in_(SUBSCRIPTION_CANCELLATION_STATUSES),
                status_entered_at <= cutoff,
                has_cancelable_subscription,
            )
            .order_by(status_entered_at.asc())
            .limit(limit)
        )
        return await self.get_all(statement)

    async def get_last_paid_order_at(self, organization_id: UUID) -> datetime | None:
        """Most recent paid (not fully refunded) order date for an org.

        Chargeback-risk anchor for a single organization — used by the
        per-org auto-offboard task and the backoffice remaining-window UI.
        """
        statement = select(func.max(Order.created_at)).where(
            Order.organization_id == organization_id,
            Order.status.in_(OrderStatus.paid_statuses()),
            Order.deleted_at.is_(None),
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    def get_sorting_clause(self, property: OrganizationSortProperty) -> SortingClause:
        match property:
            case OrganizationSortProperty.created_at:
                return self.model.created_at
            case OrganizationSortProperty.slug:
                return self.model.slug
            case OrganizationSortProperty.organization_name:
                return self.model.name
            case OrganizationSortProperty.next_review_threshold:
                return self.model.next_review_threshold
            case OrganizationSortProperty.days_in_status:
                # Calculate days since status was last updated
                return (
                    func.extract(
                        "epoch",
                        func.now()
                        - func.coalesce(
                            self.model.status_updated_at, self.model.modified_at
                        ),
                    )
                    / 86400
                )

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID], *, include_blocked: bool = False
    ) -> Select[Organization]:
        statement = self.get_base_statement().where(Organization.id.in_(org_ids))
        if not include_blocked:
            statement = statement.where(
                Organization.status != OrganizationStatus.BLOCKED
            )
        return statement

    async def get_owner_user(self, organization: Organization) -> User | None:
        """Get the owner of the organization."""
        statement = (
            select(User)
            .join(UserOrganization, UserOrganization.user_id == User.id)
            .where(
                UserOrganization.organization_id == organization.id,
                UserOrganization.role == OrganizationRole.owner,
                ~UserOrganization.is_deleted,
                ~User.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        return result.unique().scalar_one_or_none()

    async def count_paid_orders_by_organization(self, organization_id: UUID) -> int:
        """Count paid or in-flight orders for all customers of this organization.

        Excludes $0 orders (e.g. free products or fully discounted orders)
        so that test accounts with only free activity can self-serve delete.

        Also excludes ``void`` (never collected) and ``draft`` (never finalized)
        orders, which carry ``total_amount > 0`` but are not paid by any
        definition in the codebase (``OrderStatus.paid_statuses()`` nor
        ``Order.paid``). ``pending`` is kept so an in-flight payment that later
        settles does not land on a soft-deleted org.
        """
        statement = (
            select(func.count(Order.id))
            .join(Customer, Order.customer_id == Customer.id)
            .where(
                Order.organization_id == organization_id,
                ~Customer.is_deleted,
                Order.total_amount > 0,
                Order.status.in_(
                    [
                        OrderStatus.paid,
                        OrderStatus.refunded,
                        OrderStatus.partially_refunded,
                        OrderStatus.pending,
                    ]
                ),
            )
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def count_paid_active_subscriptions_by_organization(
        self, organization_id: UUID
    ) -> int:
        """Count active subscriptions that involve real payments.

        Excludes free subscriptions (amount == 0) when they are inherently
        free or permanently free via a forever discount. Subscriptions made
        temporarily free by a once/repeating discount are still counted,
        since they will become paid when the discount expires.
        """
        discount = with_polymorphic(Discount, [DiscountPercentage])
        statement = (
            select(func.count(Subscription.id))
            .join(Customer, Subscription.customer_id == Customer.id)
            .outerjoin(discount, Subscription.discount_id == discount.id)
            .where(
                Subscription.organization_id == organization_id,
                ~Customer.is_deleted,
                Subscription.status.in_(SubscriptionStatus.active_statuses()),
                ~(
                    (Subscription.amount == 0)
                    & (
                        Subscription.discount_id.is_(None)
                        | (
                            (discount.type == DiscountType.percentage)
                            & (discount.DiscountPercentage.basis_points == 10000)
                            & (discount.duration == DiscountDuration.forever)
                        )
                    )
                ),
            )
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def confirm_review_atomic(
        self,
        organization_id: UUID,
        *,
        next_review_threshold: int | None,
        min_threshold: int,
        now: datetime,
    ) -> Organization | None:
        """Atomically transition a REVIEW or SNOOZED organization to ACTIVE.

        Returns the updated ``Organization`` (also merged into the session's
        identity map via ``populate_existing``), or ``None`` if the row was
        no longer in a confirmable state — typically because another worker
        already won the race and flipped the org back to ACTIVE.

        When ``next_review_threshold`` is ``None``, the threshold is doubled
        server-side from the current row (floored at ``min_threshold``) so
        that N concurrent confirms doubling at once cannot collapse onto a
        shared stale snapshot.

        Capabilities move to the ACTIVE defaults, except manual overrides,
        as in `Organization.set_status`.
        """
        threshold_expr = (
            func.greatest(Organization.next_review_threshold * 2, min_threshold)
            if next_review_threshold is None
            else next_review_threshold
        )

        stmt = (
            update(Organization)
            .where(
                Organization.id == organization_id,
                Organization.status.in_(
                    [OrganizationStatus.REVIEW, OrganizationStatus.SNOOZED]
                ),
            )
            .values(
                status=OrganizationStatus.ACTIVE,
                status_updated_at=now,
                capabilities=_transition_capabilities_expression(
                    [OrganizationStatus.REVIEW, OrganizationStatus.SNOOZED],
                    OrganizationStatus.ACTIVE,
                ),
                next_review_threshold=threshold_expr,
                initially_reviewed_at=func.coalesce(
                    Organization.initially_reviewed_at, now
                ),
            )
            .returning(Organization)
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def increment_customer_invoice_next_number(
        self, organization_id: UUID
    ) -> int:
        """
        Atomically increment customer_invoice_next_number and return the value
        before increment.
        """
        stmt = (
            update(Organization)
            .where(Organization.id == organization_id)
            .values(
                customer_invoice_next_number=Organization.customer_invoice_next_number
                + 1
            )
            .returning(Organization.customer_invoice_next_number)
        )
        result = await self.session.execute(stmt)
        next_number = result.scalar_one()
        return next_number - 1

    async def remove_payout_account(
        self, organization_id: UUID, payout_account_id: UUID
    ) -> None:
        stmt = (
            update(Organization)
            .where(
                Organization.id == organization_id,
                Organization.payout_account_id == payout_account_id,
            )
            .values(payout_account_id=None)
        )
        await self.session.execute(stmt)

    async def get_all_by_payout_account(
        self, payout_account: UUID
    ) -> Sequence[Organization]:
        statement = self.get_base_statement().where(
            Organization.payout_account_id == payout_account,
        )
        return await self.get_all(statement)

    async def get_all_by_owner_user(self, user_id: UUID) -> Sequence[Organization]:
        statement = (
            self.get_base_statement()
            .join(
                UserOrganization,
                UserOrganization.organization_id == Organization.id,
            )
            .where(
                UserOrganization.user_id == user_id,
                UserOrganization.role == OrganizationRole.owner,
                ~UserOrganization.is_deleted,
            )
        )
        return await self.get_all(statement)

    async def get_ids_with_feature(
        self, organization_ids: set[UUID], feature: str
    ) -> set[UUID]:
        statement = select(Organization.id).where(
            Organization.id.in_(organization_ids),
            Organization.feature_settings[feature].as_boolean().is_(True),
        )
        result = await self.session.execute(statement)
        return set(result.scalars().all())


class OrganizationNoteRepository(RepositoryBase[OrganizationNote]):
    model = OrganizationNote

    async def list_by_organization(
        self, organization_id: UUID
    ) -> Sequence[OrganizationNote]:
        statement = (
            self.get_base_statement()
            .where(OrganizationNote.organization_id == organization_id)
            .options(joinedload(OrganizationNote.author))
            .order_by(OrganizationNote.created_at.desc())
        )
        return await self.get_all(statement)


class OrganizationReviewRepository(RepositoryBase[OrganizationReview]):
    model = OrganizationReview

    async def get_by_organization(
        self, organization_id: UUID
    ) -> OrganizationReview | None:
        statement = self.get_base_statement().where(
            OrganizationReview.organization_id == organization_id,
            ~OrganizationReview.is_deleted,
        )
        return await self.get_one_or_none(statement)
