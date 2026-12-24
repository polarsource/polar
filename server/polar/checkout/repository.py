import typing
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    ColumnExpressionArgument,
    CursorResult,
    Select,
    func,
    null,
    select,
    update,
)
from sqlalchemy.orm import defer, joinedload, raiseload, selectinload

from polar.authz.types import AccessibleOrganizationID
from polar.kit.repository import (
    Options,
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
    SortingClause,
)
from polar.kit.utils import utc_now
from polar.models import (
    Checkout,
    CheckoutProduct,
    Discount,
    Organization,
    Payment,
    Product,
)
from polar.models.checkout import CheckoutStatus
from polar.models.payment import PaymentStatus

from .sorting import CheckoutSortProperty


def expired_pending_anonymization(
    older_than: datetime,
) -> tuple[ColumnExpressionArgument[bool], ...]:
    return (
        Checkout.anonymized_at.is_(None),
        Checkout.status == CheckoutStatus.expired,
        Checkout.created_at < older_than,
    )


class CheckoutRepository(
    RepositorySortingMixin[Checkout, CheckoutSortProperty],
    RepositorySoftDeletionIDMixin[Checkout, UUID],
    RepositorySoftDeletionMixin[Checkout],
    RepositoryBase[Checkout],
):
    model = Checkout

    async def get_confirmed_with_succeeded_payment_ids(
        self, since: datetime, older_than: datetime, *, limit: int
    ) -> tuple[list[UUID], int]:
        statement = (
            select(Checkout.id, func.count().over())
            .where(
                Checkout.deleted_at.is_(None),
                Checkout.status == CheckoutStatus.confirmed,
                Checkout.created_at > since,
                func.coalesce(Checkout.modified_at, Checkout.created_at) < older_than,
                select(Payment.id)
                .where(
                    Payment.checkout_id == Checkout.id,
                    Payment.deleted_at.is_(None),
                    Payment.status == PaymentStatus.succeeded,
                    func.coalesce(Payment.modified_at, Payment.created_at) < older_than,
                )
                .exists(),
            )
            .order_by(Checkout.created_at.asc(), Checkout.id.asc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        rows = result.fetchall()
        return [row[0] for row in rows], rows[0][1] if rows else 0

    @typing.overload
    async def get_by_client_secret(
        self,
        client_secret: str,
        *,
        options: Options = (),
        for_update: typing.Literal[False] = False,
    ) -> Checkout: ...

    @typing.overload
    async def get_by_client_secret(
        self,
        client_secret: str,
        *,
        options: Options = (),
        for_update: typing.Literal[True],
        nowait: bool = False,
    ) -> Checkout | None: ...

    async def get_by_client_secret(
        self,
        client_secret: str,
        *,
        options: Options = (),
        for_update: bool = False,
        nowait: bool = False,
    ) -> Checkout | None:
        statement = (
            self.get_base_statement()
            .where(Checkout.client_secret == client_secret)
            .options(*options)
        )
        if for_update:
            statement = statement.with_for_update(of=Checkout, nowait=nowait)

        return await self.get_one_or_none(statement)

    async def expire_open_checkouts(self) -> list[UUID]:
        statement = (
            update(Checkout)
            .where(
                ~Checkout.is_deleted,
                Checkout.expires_at <= utc_now(),
                Checkout.status == CheckoutStatus.open,
            )
            .values(status=CheckoutStatus.expired)
            .returning(Checkout.id)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def count_expired_pending_anonymization(self, older_than: datetime) -> int:
        statement = select(func.count(Checkout.id)).where(
            *expired_pending_anonymization(older_than)
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def anonymize_expired(self, older_than: datetime, *, batch_size: int) -> int:
        """
        Scrub customer PII from up to `batch_size` expired checkouts, returning
        how many were scrubbed.

        Soft-deleted checkouts are included, since they still hold the PII.
        """
        # Postgres has no `UPDATE ... LIMIT`, so the batch is bounded by a subquery.
        batch_statement = (
            select(Checkout.id)
            .where(*expired_pending_anonymization(older_than))
            .limit(batch_size)
        )
        statement = (
            update(Checkout)
            .where(Checkout.id.in_(batch_statement))
            .values(
                {
                    Checkout.customer_id: null(),
                    Checkout.authorized_customer_id: null(),
                    Checkout.external_customer_id: null(),
                    Checkout.customer_name: null(),
                    Checkout.customer_email: null(),
                    Checkout._customer_ip_address: null(),
                    Checkout.customer_signals: null(),
                    Checkout.customer_billing_name: null(),
                    Checkout.customer_billing_address: null(),
                    Checkout.customer_tax_id: null(),
                    Checkout.customer_metadata: {},
                    Checkout.custom_field_data: {},
                    # Holds the Stripe `cus_` id, which points at the buyer's
                    # name, email and address on Stripe's side.
                    Checkout.payment_processor_metadata: {},
                    # `distinct_id` falls back to the customer's email.
                    # `opened_at` stays: it drives the checkout funnel metrics.
                    Checkout.analytics_metadata: Checkout.analytics_metadata.op("-")(
                        "distinct_id"
                    ),
                    Checkout.anonymized_at: utc_now(),
                }
            )
        )
        result = typing.cast(
            CursorResult[typing.Any], await self.session.execute(statement)
        )
        return result.rowcount

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Checkout]:
        return self.get_base_statement().where(Checkout.organization_id.in_(org_ids))

    def get_eager_options(self) -> Options:
        return (
            joinedload(Checkout.organization).joinedload(Organization.account),
            joinedload(Checkout.customer),
            selectinload(Checkout.product).options(
                selectinload(Product.product_medias),
                selectinload(Product.attached_custom_fields),
            ),
            selectinload(Checkout.checkout_products).options(
                joinedload(CheckoutProduct.product).options(
                    selectinload(Product.product_medias),
                )
            ),
            joinedload(Checkout.subscription),
            joinedload(Checkout.discount),
            joinedload(Checkout.product_price),
        )

    def get_public_eager_options(self) -> Options:
        """
        Options that only load what the `CheckoutPublic` schema serializes.

        `Checkout.product` is always one of `Checkout.checkout_products`, so its
        prices, benefits and medias are loaded once, through `checkout_products`.

        The organization skips its large columns the schema doesn't read, and the
        discount's organization (the same row) only loads the currency it needs.
        """
        return (
            joinedload(Checkout.organization).options(
                defer(Organization.details, raiseload=True),
                defer(Organization.slug_history, raiseload=True),
                defer(Organization.profile_settings, raiseload=True),
                defer(Organization.order_settings, raiseload=True),
                defer(Organization.checkout_settings, raiseload=True),
                defer(Organization.dispute_settings, raiseload=True),
                defer(Organization.legal_entity, raiseload=True),
                defer(Organization.embed_hosts, raiseload=True),
                defer(Organization.internal_notes, raiseload=True),
            ),
            joinedload(Checkout.product).options(
                raiseload(Product.prices),
                raiseload(Product.product_benefits),
                raiseload(Product.product_medias),
                selectinload(Product.attached_custom_fields),
            ),
            selectinload(Checkout.checkout_products).options(
                joinedload(CheckoutProduct.product).options(
                    selectinload(Product.product_medias),
                ),
                joinedload(CheckoutProduct.ad_hoc_prices),
            ),
            joinedload(Checkout.discount).options(
                joinedload(Discount.organization).load_only(
                    Organization.default_presentment_currency, raiseload=True
                ),
                raiseload(Discount.discount_products),
            ),
            joinedload(Checkout.product_price),
        )

    def get_sorting_clause(self, property: CheckoutSortProperty) -> SortingClause:
        match property:
            case CheckoutSortProperty.created_at:
                return Checkout.created_at
            case CheckoutSortProperty.expires_at:
                return Checkout.expires_at
            case CheckoutSortProperty.status:
                return Checkout.status
