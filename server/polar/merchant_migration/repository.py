from collections.abc import AsyncGenerator, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    CursorResult,
    NotNullable,
    Select,
    String,
    and_,
    any_,
    bindparam,
    case,
    delete,
    distinct,
    exists,
    func,
    literal,
    or_,
    select,
    type_coerce,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import aliased, joinedload

from polar.auth.models import (
    AuthSubject,
    Organization,
    User,
    is_organization,
    is_platform,
    is_user,
)
from polar.authz.repository import select_accessible_org_ids
from polar.config import settings
from polar.enums import TaxBehavior
from polar.kit.db.locking import pg_advisory_xact_lock
from polar.kit.pagination import count_subquery
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.models import (
    Customer,
    MerchantMigration,
    MerchantMigrationRecord,
    MerchantMigrationSourcePlatform,
    PaymentMethod,
    Platform,
)
from polar.models.merchant_migration import MERCHANT_MIGRATION_FINISHED_STEPS
from polar.models.merchant_migration_operation import (
    MerchantMigrationOperationSelection,
)
from polar.models.merchant_migration_record import (
    MerchantMigrationCutoverStatus,
    MerchantMigrationRecordStatus,
    MerchantMigrationRecordType,
)

from .canonical import (
    CanonicalDiscount,
    CanonicalPrice,
    CanonicalProduct,
    CanonicalRecord,
    CanonicalSubscription,
    canonical_price_key,
    deserialize,
    earlier_datetime,
    parse_tax_behavior,
    serialize,
    tighter_cap,
)
from .pan_transfer import STEP_STRIPE_COPY, PanStepStatus

type RecordCounts = dict[
    tuple[UUID, MerchantMigrationRecordType, MerchantMigrationRecordStatus], int
]

# (migration, ledger status, record type, canonical blob)
type CanonicalRow = tuple[
    UUID, MerchantMigrationRecordStatus, MerchantMigrationRecordType, dict[str, Any]
]


# The key in ``source_credentials`` that names the source account.
_ACCOUNT_ID_KEYS = {
    MerchantMigrationSourcePlatform.stripe: "stripe_user_id",
    MerchantMigrationSourcePlatform.lemon_squeezy: "store_id",
}


def _is_source_account(
    source_platform: MerchantMigrationSourcePlatform, account_id: str | None
) -> ColumnElement[bool]:
    return and_(
        MerchantMigration.source_platform == source_platform,
        MerchantMigration.source_credentials[_ACCOUNT_ID_KEYS[source_platform]].astext
        == account_id,
    )


class MerchantMigrationRepository(
    RepositorySoftDeletionIDMixin[MerchantMigration, UUID],
    RepositorySoftDeletionMixin[MerchantMigration],
    RepositoryBase[MerchantMigration],
):
    model = MerchantMigration

    async def lock_source_account(
        self, source_platform: MerchantMigrationSourcePlatform, account_id: str
    ) -> None:
        await pg_advisory_xact_lock(
            self.session,
            f"merchant_migration.{source_platform.value}_account",
            account_id,
        )

    async def source_account_exists(
        self,
        source_platform: MerchantMigrationSourcePlatform,
        account_id: str,
        *,
        exclude_organization_id: UUID,
    ) -> bool:
        """Another organization already migrates this source account."""
        statement = select(
            self.get_base_statement()
            .where(
                _is_source_account(source_platform, account_id),
                MerchantMigration.organization_id != exclude_organization_id,
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    async def stripe_copy_completed_earlier(self, migration: MerchantMigration) -> bool:
        """Another migration of the same source account in the organization already
        finished its Stripe copy."""
        account_id = migration.source_credentials.get(
            _ACCOUNT_ID_KEYS[migration.source_platform]
        )
        statement = select(
            self.get_base_statement()
            .where(
                MerchantMigration.organization_id == migration.organization_id,
                MerchantMigration.id != migration.id,
                _is_source_account(migration.source_platform, account_id),
                type_coerce(MerchantMigration.pan_transfer_steps, JSONB).contains(
                    [{"key": STEP_STRIPE_COPY, "status": PanStepStatus.completed}]
                ),
            )
            .exists()
        )
        return bool(await self.session.scalar(statement))

    def get_readable_statement(
        self, auth_subject: AuthSubject[Platform | User | Organization]
    ) -> Select[MerchantMigration]:
        statement = self.get_base_statement()
        if is_platform(auth_subject) or is_user(auth_subject):
            statement = statement.where(
                MerchantMigration.organization_id.in_(
                    select_accessible_org_ids(auth_subject)
                )
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                MerchantMigration.organization_id == auth_subject.subject.id
            )
        return statement

    async def refresh_for_update(self, migration: MerchantMigration) -> None:
        """Re-read under a row lock, so a background write can't overwrite what
        ops changed while it was working. Not `get_by_id(for_update=True)`: that
        takes the lock but keeps the stale attributes already in the session."""
        await self.session.refresh(migration, with_for_update={"of": MerchantMigration})

    async def list_idle_ids(self, idle_since: datetime) -> Sequence[UUID]:
        statement = (
            select(MerchantMigration.id)
            .where(
                MerchantMigration.deleted_at.is_(None),
                MerchantMigration.step.not_in(MERCHANT_MIGRATION_FINISHED_STEPS),
                func.coalesce(
                    MerchantMigration.modified_at, MerchantMigration.created_at
                )
                < idle_since,
            )
            .order_by(MerchantMigration.created_at)
        )
        return (await self.session.scalars(statement)).all()

    def get_ops_statement(self) -> Select[MerchantMigration]:
        """Every migration across every organization, newest first.

        Deliberately unscoped: the backoffice watches all migrations at once and
        is gated on admin instead.
        """
        return (
            self.get_base_statement()
            .options(joinedload(MerchantMigration.organization))
            .order_by(MerchantMigration.created_at.desc())
        )

    async def list_awaiting_stripe_copy(self) -> Sequence[MerchantMigration]:
        """Open migrations whose Stripe copy step hasn't completed yet, newest
        first, including those still on an earlier step: a merchant can forget
        to enter the copy request while Stripe runs it anyway."""
        steps = type_coerce(MerchantMigration.pan_transfer_steps, JSONB)
        statement = self.get_ops_statement().where(
            MerchantMigration.step.not_in(MERCHANT_MIGRATION_FINISHED_STEPS),
            steps.contains([{"key": STEP_STRIPE_COPY}]),
            ~steps.contains(
                [{"key": STEP_STRIPE_COPY, "status": PanStepStatus.completed}]
            ),
        )
        return await self.get_all(statement)

    async def list_before_stripe_copy(self) -> Sequence[MerchantMigration]:
        """Migrations whose Stripe copy hasn't completed, including those that
        haven't started their card-transfer checklist and those finished
        without it."""
        steps = type_coerce(MerchantMigration.pan_transfer_steps, JSONB)
        statement = self.get_base_statement().where(
            ~steps.contains(
                [{"key": STEP_STRIPE_COPY, "status": PanStepStatus.completed}]
            ),
        )
        return await self.get_all(statement)

    async def get_ops_by_id(
        self, id: UUID, *, for_update: bool = False
    ) -> MerchantMigration | None:
        """One migration, unscoped the same way the ops listing is.

        ``for_update`` serializes concurrent ops actions on the same migration.
        It drops the organization join, because `FOR UPDATE` can't be applied
        across an outer join — no mutation path renders the organization.
        """
        if for_update:
            return await self.get_by_id(id, for_update=True)
        return await self.get_one_or_none(
            self.get_ops_statement().where(MerchantMigration.id == id)
        )


def _copied_stripe_customer_id() -> ColumnElement[str | None]:
    """Mirrors `CanonicalCustomer.copied_stripe_customer_id`."""
    source_id = MerchantMigrationRecord.source_id
    return func.coalesce(
        MerchantMigrationRecord.canonical["stripe_customer_id"].astext,
        case((source_id.startswith("cus_", autoescape=True), source_id)),
    )


def _merged_prices(
    current: CanonicalProduct, incoming: CanonicalProduct
) -> list[CanonicalPrice]:
    prices = {canonical_price_key(price): price for price in current.prices}
    prices.update({canonical_price_key(price): price for price in incoming.prices})
    return list(prices.values())


class MerchantMigrationRecordRepository(
    RepositorySoftDeletionIDMixin[MerchantMigrationRecord, UUID],
    RepositorySoftDeletionMixin[MerchantMigrationRecord],
    RepositoryBase[MerchantMigrationRecord],
):
    model = MerchantMigrationRecord

    async def lock_imported_product_prices(self, product_id: UUID) -> None:
        await pg_advisory_xact_lock(
            self.session, "merchant_migration.imported_price", product_id
        )

    async def get_subscriptions_imported_from_other_sources(
        self,
        organization_id: UUID,
        subscription_ids: Collection[UUID],
        source_id: str,
    ) -> set[UUID]:
        """Of these Polar subscriptions, the ones a migration created from a
        source subscription other than ``source_id``. Deleted records count:
        they still say where the subscription came from."""
        statement = select(MerchantMigrationRecord.target_id).where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.subscription,
            MerchantMigrationRecord.target_id.in_(subscription_ids),
            MerchantMigrationRecord.source_id != source_id,
        )
        result = await self.session.execute(statement)
        return {target_id for target_id in result.scalars() if target_id is not None}

    async def get_moved_subscription_source(
        self, subscription_id: UUID
    ) -> MerchantMigrationSourcePlatform | None:
        """The platform the subscription switched from, or None if it didn't
        switch."""
        statement = (
            self.get_base_statement()
            .join(
                MerchantMigration,
                onclause=MerchantMigration.id
                == MerchantMigrationRecord.merchant_migration_id,
            )
            .where(
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
                MerchantMigrationRecord.target_id == subscription_id,
                MerchantMigrationRecord.cutover_status
                == MerchantMigrationCutoverStatus.moved,
                MerchantMigration.deleted_at.is_(None),
            )
            .with_only_columns(MerchantMigration.source_platform)
            .limit(1)
        )
        return await self.session.scalar(statement)

    async def get_by_source(
        self,
        *,
        organization_id: UUID,
        type: MerchantMigrationRecordType,
        source_id: str,
    ) -> MerchantMigrationRecord | None:
        statement = self.get_base_statement().where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == type,
            MerchantMigrationRecord.source_id == source_id,
        )
        return await self.get_one_or_none(statement)

    async def get_imported_target_ids(
        self,
        *,
        organization_id: UUID,
        type: MerchantMigrationRecordType,
        source_ids: Collection[str],
    ) -> dict[str, UUID]:
        statement = select(
            MerchantMigrationRecord.source_id, MerchantMigrationRecord.target_id
        ).where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == type,
            MerchantMigrationRecord.source_id.in_(source_ids),
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.imported,
            MerchantMigrationRecord.deleted_at.is_(None),
        )
        result = await self.session.execute(statement)
        return {
            source_id: target_id
            for source_id, target_id in result.all()
            if target_id is not None
        }

    async def set_subscription_tax_behavior(
        self, migration_id: UUID, tax_behavior: TaxBehavior
    ) -> int:
        """Set the tax behavior on every subscription the cutover hasn't moved,
        returning how many changed.

        One statement, so the `moved` check and the write happen per row under
        the row lock: a subscription the switch moves concurrently is skipped,
        never rewritten.
        """
        statement = (
            update(MerchantMigrationRecord)
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
                MerchantMigrationRecord.deleted_at.is_(None),
                or_(
                    MerchantMigrationRecord.cutover_status.is_(None),
                    MerchantMigrationRecord.cutover_status
                    != MerchantMigrationCutoverStatus.moved,
                ),
                MerchantMigrationRecord.canonical[
                    "tax_behavior"
                ].astext.is_distinct_from(tax_behavior.value),
            )
            .values(
                canonical=MerchantMigrationRecord.canonical.op("||")(
                    literal({"tax_behavior": tax_behavior.value}, JSONB)
                )
            )
            .execution_options(synchronize_session=False)
        )
        result = cast(
            CursorResult[*tuple[Any, ...]], await self.session.execute(statement)
        )
        return result.rowcount

    async def list_by_migration(
        self, migration_id: UUID
    ) -> Sequence[MerchantMigrationRecord]:
        # Stable order so in-memory pagination stays consistent as import updates
        # record statuses (which would otherwise reshuffle the scan order).
        statement = (
            self.get_base_statement()
            .where(MerchantMigrationRecord.merchant_migration_id == migration_id)
            .order_by(
                MerchantMigrationRecord.created_at,
                MerchantMigrationRecord.id,
            )
        )
        return await self.get_all(statement)

    async def list_benefits(
        self, organization_id: UUID, store_id: str
    ) -> Sequence[MerchantMigrationRecord]:
        """The store's benefits, those an earlier migration created included.
        Their source ids start with the store id."""
        statement = (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.benefit,
                MerchantMigrationRecord.source_id.startswith(
                    f"{store_id}:", autoescape=True
                ),
            )
            .order_by(MerchantMigrationRecord.created_at, MerchantMigrationRecord.id)
        )
        return await self.get_all(statement)

    async def get_failed_benefit_source_ids(
        self, organization_id: UUID, store_id: str
    ) -> set[str]:
        """The store's benefits whose files the source refused to serve."""
        statement = (
            self.get_base_statement()
            .with_only_columns(MerchantMigrationRecord.source_id)
            .where(
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.benefit,
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.failed,
                MerchantMigrationRecord.source_id.startswith(
                    f"{store_id}:", autoescape=True
                ),
            )
        )
        result = await self.session.execute(statement)
        return set(result.scalars().all())

    async def stream_imported_customer_source_ids(
        self, migration_id: UUID
    ) -> AsyncGenerator[str]:
        statement = (
            self.get_base_statement()
            .with_only_columns(MerchantMigrationRecord.source_id)
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
                MerchantMigrationRecord.status
                == MerchantMigrationRecordStatus.imported,
            )
            .order_by(
                MerchantMigrationRecord.created_at,
                MerchantMigrationRecord.id,
            )
        )
        results = await self.session.stream_scalars(
            statement,
            execution_options={"yield_per": settings.DATABASE_STREAM_YIELD_PER},
        )
        try:
            async for source_id in results:
                yield source_id
        finally:
            await results.close()

    async def stream_customer_source_ids_to_copy(
        self, migration_id: UUID
    ) -> AsyncGenerator[str]:
        """Stripe customers whose cards Stripe Copy still has to move.

        The customers this migration imported, plus the ones behind pending
        subscriptions it took over from an earlier migration of the account,
        less those whose every pending switchable subscription here already has
        its card on Polar. Copying those again would only duplicate the card.
        """
        covered = await self.payment_method_coverage(migration_id, exact=True)
        customer_source_id = MerchantMigrationRecord.canonical.op("->>")(
            "customer_source_id"
        )
        results = await self.session.stream(
            self._switchable_subscriptions_statement(migration_id)
            .where(
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.pending
            )
            .with_only_columns(MerchantMigrationRecord.id, customer_source_id),
            execution_options={"yield_per": settings.DATABASE_STREAM_YIELD_PER},
        )
        to_copy: dict[str, None] = {}
        has_card: set[str] = set()
        try:
            async for record_id, source_id in results:
                if record_id in covered:
                    has_card.add(source_id)
                else:
                    to_copy[source_id] = None
        finally:
            await results.close()
        fully_covered = has_card - to_copy.keys()

        async for source_id in self.stream_imported_customer_source_ids(migration_id):
            if source_id in fully_covered:
                continue
            to_copy.pop(source_id, None)
            yield source_id
        for source_id in to_copy:
            yield source_id

    async def count_by_type_and_status(
        self, migration_ids: Sequence[UUID]
    ) -> RecordCounts:
        """Tally the ledger for several migrations in one query, so a listing can
        show progress per row without a query each."""
        if not migration_ids:
            return {}
        statement = (
            select(
                MerchantMigrationRecord.merchant_migration_id,
                MerchantMigrationRecord.type,
                MerchantMigrationRecord.status,
                func.count().label("count"),
            )
            .where(
                MerchantMigrationRecord.merchant_migration_id.in_(migration_ids),
                MerchantMigrationRecord.deleted_at.is_(None),
            )
            .group_by(
                MerchantMigrationRecord.merchant_migration_id,
                MerchantMigrationRecord.type,
                MerchantMigrationRecord.status,
            )
        )
        result = await self.session.execute(statement)
        return {
            (migration_id, type, status): count
            for migration_id, type, status, count in result.all()
        }

    async def count_failed(self, migration_ids: Sequence[UUID]) -> dict[UUID, int]:
        """Failed rows per migration, the only tally the ops queue triages on.

        Narrower than ``count_by_type_and_status`` on purpose: the listing needs
        one number per row, not a 20-cell breakdown of a table that only grows.
        Benefits are left out: a file the source refused is the merchant's to
        upload, and their benefits step lists it.
        """
        if not migration_ids:
            return {}
        statement = (
            select(
                MerchantMigrationRecord.merchant_migration_id,
                func.count(),
            )
            .where(
                MerchantMigrationRecord.merchant_migration_id.in_(migration_ids),
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.failed,
                MerchantMigrationRecord.type != MerchantMigrationRecordType.benefit,
                MerchantMigrationRecord.deleted_at.is_(None),
            )
            .group_by(MerchantMigrationRecord.merchant_migration_id)
        )
        result = await self.session.execute(statement)
        return {migration_id: count for migration_id, count in result.all()}

    async def _list_canonicals(
        self,
        type: MerchantMigrationRecordType,
        *scope: ColumnElement[bool],
    ) -> Sequence[CanonicalRow]:
        statement = select(
            MerchantMigrationRecord.merchant_migration_id,
            MerchantMigrationRecord.status,
            MerchantMigrationRecord.type,
            MerchantMigrationRecord.canonical,
        ).where(
            *scope,
            MerchantMigrationRecord.type == type,
            MerchantMigrationRecord.deleted_at.is_(None),
        )
        result = await self.session.execute(statement)
        return [
            (migration_id, status, type, canonical)
            for migration_id, status, type, canonical in result.all()
        ]

    async def list_product_canonicals(
        self, organization_ids: Sequence[UUID]
    ) -> Sequence[CanonicalRow]:
        """Products carry the prices subscriptions are charged at.

        Scoped by organization rather than migration: the ledger is keyed per
        org, so a re-run's subscriptions are priced by product rows staged under
        an earlier migration. A merchant has tens of products, so reading all of
        theirs is cheap.
        """
        if not organization_ids:
            return []
        return await self._list_canonicals(
            MerchantMigrationRecordType.product,
            MerchantMigrationRecord.organization_id.in_(organization_ids),
        )

    async def list_subscription_canonicals(
        self, migration_ids: Sequence[UUID]
    ) -> Sequence[CanonicalRow]:
        """The volume side: one row per migrated subscription, so callers should
        pass only the migrations they are about to render."""
        if not migration_ids:
            return []
        return await self._list_canonicals(
            MerchantMigrationRecordType.subscription,
            MerchantMigrationRecord.merchant_migration_id.in_(migration_ids),
        )

    async def list_by_migration_and_status(
        self,
        migration_id: UUID,
        status: MerchantMigrationRecordStatus,
        *,
        limit: int,
    ) -> Sequence[MerchantMigrationRecord]:
        statement = (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.status == status,
            )
            .order_by(
                MerchantMigrationRecord.type,
                MerchantMigrationRecord.created_at,
                MerchantMigrationRecord.id,
            )
            .limit(limit)
        )
        return await self.get_all(statement)

    async def get_imported_customer_ids_by_copied_stripe_id(
        self, organization_id: UUID, stripe_customer_ids: Collection[str]
    ) -> dict[str, UUID]:
        ids = bindparam(
            "stripe_customer_ids", list(stripe_customer_ids), type_=ARRAY(String)
        )
        copied_id = _copied_stripe_customer_id()
        statement = (
            self.get_base_statement()
            .with_only_columns(
                NotNullable(copied_id), NotNullable(MerchantMigrationRecord.target_id)
            )
            .where(
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
                MerchantMigrationRecord.status
                == MerchantMigrationRecordStatus.imported,
                MerchantMigrationRecord.target_id.is_not(None),
                copied_id == any_(ids),
            )
        )
        result = await self.session.execute(statement)
        return {copied: target_id for copied, target_id in result.all()}

    async def get_extracted_copied_stripe_customer_ids(
        self, organization_id: UUID, stripe_customer_ids: Collection[str]
    ) -> set[str]:
        """The copied Stripe customers a migration extracted, imported or not."""
        ids = bindparam(
            "stripe_customer_ids", list(stripe_customer_ids), type_=ARRAY(String)
        )
        copied_id = _copied_stripe_customer_id()
        statement = (
            self.get_base_statement()
            .with_only_columns(NotNullable(copied_id))
            .where(
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
                copied_id == any_(ids),
            )
            .distinct()
        )
        result = await self.session.execute(statement)
        return set(result.scalars().all())

    async def get_imported_customer_copied_stripe_ids(
        self, migration_id: UUID
    ) -> dict[UUID, str]:
        copied_id = _copied_stripe_customer_id()
        statement = (
            self.get_base_statement()
            .with_only_columns(
                NotNullable(MerchantMigrationRecord.target_id), NotNullable(copied_id)
            )
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
                MerchantMigrationRecord.status
                == MerchantMigrationRecordStatus.imported,
                MerchantMigrationRecord.target_id.is_not(None),
                copied_id.is_not(None),
            )
        )
        result = await self.session.execute(statement)
        return {target_id: copied for target_id, copied in result.all()}

    async def get_staged_copied_stripe_customer_ids(
        self, organization_id: UUID, customer_id: UUID
    ) -> set[str]:
        """The copied Stripe customers open migrations imported this customer
        from."""
        copied_id = _copied_stripe_customer_id()
        statement = (
            self.get_base_statement()
            .with_only_columns(NotNullable(copied_id))
            .join(MerchantMigrationRecord.merchant_migration)
            .where(
                MerchantMigration.step.not_in(MERCHANT_MIGRATION_FINISHED_STEPS),
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.target_id == customer_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
                MerchantMigrationRecord.status
                == MerchantMigrationRecordStatus.imported,
                copied_id.is_not(None),
            )
        )
        result = await self.session.scalars(statement)
        return set(result.all())

    async def get_imported_customer_dependency(
        self, organization_id: UUID, customer_source_id: str
    ) -> MerchantMigrationRecord | None:
        statement = self.get_base_statement().where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.customer,
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.imported,
            MerchantMigrationRecord.target_id.is_not(None),
            MerchantMigrationRecord.source_id == customer_source_id,
        )
        return await self.get_one_or_none(statement)

    async def get_imported_product_dependency(
        self,
        organization_id: UUID,
        price_source_id: str,
        currency: str | None = None,
    ) -> MerchantMigrationRecord | None:
        """The imported product holding a price. With ``currency``, the one
        holding it in that currency: a copy in an older store currency can sit
        on an `:archived` sibling the price's own row doesn't share."""
        statement = self._product_by_price_statement(
            organization_id, price_source_id, currency
        ).where(
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.imported,
            MerchantMigrationRecord.target_id.is_not(None),
        )
        return await self.get_one_or_none(statement)

    async def get_product_by_price(
        self, organization_id: UUID, price_source_id: str
    ) -> MerchantMigrationRecord | None:
        """The staged product holding a price, whether or not it was imported."""
        return await self.get_one_or_none(
            self._product_by_price_statement(organization_id, price_source_id)
        )

    def _product_by_price_statement(
        self,
        organization_id: UUID,
        price_source_id: str,
        currency: str | None = None,
    ) -> Select[MerchantMigrationRecord]:
        price = (
            func.jsonb_build_object("source_id", price_source_id)
            if currency is None
            else func.jsonb_build_object(
                "source_id", price_source_id, "currency", currency.lower()
            )
        )
        # A price can sit on its product's row and on an `:archived` sibling an
        # earlier run staged; the oldest row wins.
        return (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.organization_id == organization_id,
                MerchantMigrationRecord.type == MerchantMigrationRecordType.product,
                MerchantMigrationRecord.canonical["prices"].op("@>")(
                    func.jsonb_build_array(price)
                ),
            )
            .order_by(MerchantMigrationRecord.created_at, MerchantMigrationRecord.id)
            .limit(1)
        )

    async def get_imported_discount_dependency(
        self, organization_id: UUID, discount_source_id: str
    ) -> MerchantMigrationRecord | None:
        statement = self.get_base_statement().where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.discount,
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.imported,
            MerchantMigrationRecord.target_id.is_not(None),
            MerchantMigrationRecord.source_id == discount_source_id,
        )
        return await self.get_one_or_none(statement)

    async def list_discount_records(
        self, organization_id: UUID, source_ids: Sequence[str]
    ) -> Sequence[MerchantMigrationRecord]:
        if not source_ids:
            return []
        statement = self.get_base_statement().where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type == MerchantMigrationRecordType.discount,
            MerchantMigrationRecord.source_id.in_(source_ids),
        )
        return await self.get_all(statement)

    async def list_imported_catalog_dependencies(
        self, organization_id: UUID, *, include_skipped: bool = False
    ) -> Sequence[MerchantMigrationRecord]:
        imported = and_(
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.imported,
            MerchantMigrationRecord.target_id.is_not(None),
        )
        statement = self.get_base_statement().where(
            MerchantMigrationRecord.organization_id == organization_id,
            MerchantMigrationRecord.type.in_(
                (
                    MerchantMigrationRecordType.customer,
                    MerchantMigrationRecordType.product,
                    MerchantMigrationRecordType.discount,
                )
            ),
            or_(
                imported,
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.skipped,
            )
            if include_skipped
            else imported,
        )
        return await self.get_all(statement)

    def _switchable_subscriptions_statement(
        self, migration_id: UUID
    ) -> Select[MerchantMigrationRecord]:
        """Subscriptions whose dependencies are ready for card checks and cutover.

        Ordered so a batched pass and a chained one see the same sequence.
        """
        CustomerRecord = aliased(MerchantMigrationRecord)
        ProductRecord = aliased(MerchantMigrationRecord)
        DiscountRecord = aliased(MerchantMigrationRecord)
        EarlierDiscount = aliased(MerchantMigrationRecord)
        no_discount = and_(
            or_(
                MerchantMigrationRecord.canonical["discount_source_ids"].is_(None),
                func.jsonb_array_length(
                    MerchantMigrationRecord.canonical["discount_source_ids"]
                )
                == 0,
            ),
            func.coalesce(
                MerchantMigrationRecord.canonical["has_discount"].astext, "false"
            )
            != "true",
        )
        kept_idx = (
            select(
                func.generate_series(
                    0,
                    func.jsonb_array_length(
                        MerchantMigrationRecord.canonical["discount_source_ids"]
                    )
                    - 1,
                ).label("idx")
            )
            .correlate(MerchantMigrationRecord)
            .lateral("kept_discount_idx")
        )
        earlier_idx = (
            select(func.generate_series(0, kept_idx.c.idx - 1).label("idx"))
            .correlate(kept_idx)
            .lateral("earlier_discount_idx")
        )
        kept_source_id = func.jsonb_array_element_text(
            MerchantMigrationRecord.canonical["discount_source_ids"], kept_idx.c.idx
        )
        earlier_source_id = func.jsonb_array_element_text(
            MerchantMigrationRecord.canonical["discount_source_ids"],
            earlier_idx.c.idx,
        )
        earlier_importable = exists(
            select(1)
            .select_from(earlier_idx)
            .join(
                EarlierDiscount,
                and_(
                    EarlierDiscount.source_id == earlier_source_id,
                    EarlierDiscount.organization_id
                    == MerchantMigrationRecord.organization_id,
                    EarlierDiscount.type == MerchantMigrationRecordType.discount,
                    EarlierDiscount.status.in_(
                        (
                            MerchantMigrationRecordStatus.pending,
                            MerchantMigrationRecordStatus.imported,
                        )
                    ),
                    EarlierDiscount.deleted_at.is_(None),
                ),
            )
        )
        discount_imported = exists(
            select(1)
            .select_from(kept_idx)
            .join(
                DiscountRecord,
                and_(
                    DiscountRecord.source_id == kept_source_id,
                    DiscountRecord.organization_id
                    == MerchantMigrationRecord.organization_id,
                    DiscountRecord.type == MerchantMigrationRecordType.discount,
                    DiscountRecord.status == MerchantMigrationRecordStatus.imported,
                    DiscountRecord.target_id.is_not(None),
                    DiscountRecord.deleted_at.is_(None),
                ),
            )
            .where(~earlier_importable)
        )
        pending_ready = and_(
            MerchantMigrationRecord.status == MerchantMigrationRecordStatus.pending,
            exists().where(
                CustomerRecord.organization_id
                == MerchantMigrationRecord.organization_id,
                CustomerRecord.type == MerchantMigrationRecordType.customer,
                CustomerRecord.status == MerchantMigrationRecordStatus.imported,
                CustomerRecord.target_id.is_not(None),
                CustomerRecord.source_id
                == MerchantMigrationRecord.canonical.op("->>")("customer_source_id"),
                CustomerRecord.deleted_at.is_(None),
            ),
            exists().where(
                ProductRecord.organization_id
                == MerchantMigrationRecord.organization_id,
                ProductRecord.type == MerchantMigrationRecordType.product,
                ProductRecord.status == MerchantMigrationRecordStatus.imported,
                ProductRecord.target_id.is_not(None),
                ProductRecord.canonical["prices"].op("@>")(
                    func.jsonb_build_array(
                        func.jsonb_build_object(
                            "source_id",
                            MerchantMigrationRecord.canonical.op("->>")(
                                "price_source_id"
                            ),
                        )
                    )
                ),
                ProductRecord.deleted_at.is_(None),
            ),
            or_(no_discount, discount_imported),
        )
        return (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
                or_(
                    MerchantMigrationRecord.status
                    == MerchantMigrationRecordStatus.imported,
                    pending_ready,
                ),
            )
            .order_by(
                MerchantMigrationRecord.created_at,
                MerchantMigrationRecord.id,
            )
        )

    async def list_imported_subscriptions(
        self, migration_id: UUID, *, offset: int, limit: int
    ) -> Sequence[MerchantMigrationRecord]:
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .offset(offset)
            .limit(limit)
        )
        return await self.get_all(statement)

    async def stream_imported_subscriptions(
        self, migration_id: UUID
    ) -> AsyncGenerator[MerchantMigrationRecord]:
        statement = (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
            )
            .order_by(
                MerchantMigrationRecord.created_at,
                MerchantMigrationRecord.id,
            )
        )
        async for record in self.stream(statement):
            yield record

    def _selection_filter(
        self, selection: MerchantMigrationOperationSelection | None
    ) -> list[ColumnElement[bool]]:
        """Narrow the imported subscriptions to the ones the merchant picked.

        Empty (or absent) selection means every imported subscription, matching
        the opt-out shape the import already uses.
        """
        if selection is None:
            return []
        if selection.record_ids is not None:
            return [MerchantMigrationRecord.id.in_(selection.record_ids)]
        if selection.exclude_record_ids is not None:
            return [MerchantMigrationRecord.id.not_in(selection.exclude_record_ids)]
        return []

    async def get_next_cutover_candidate(
        self,
        migration_id: UUID,
        selection: MerchantMigrationOperationSelection | None = None,
    ) -> MerchantMigrationRecord | None:
        """Claim the next subscription the cutover hasn't settled yet.

        Locked and skipping locked rows, so a second run started by an impatient
        merchant works alongside the first instead of moving the same
        subscription twice.
        """
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .where(
                MerchantMigrationRecord.cutover_status.is_(None),
                *self._selection_filter(selection),
            )
            .limit(1)
            .with_for_update(of=MerchantMigrationRecord, skip_locked=True)
        )
        return await self.get_one_or_none(statement)

    async def has_pending_cutover_candidates(
        self,
        migration_id: UUID,
        selection: MerchantMigrationOperationSelection | None = None,
    ) -> bool:
        """Whether any subscription in the selection still awaits cutover.

        Unlike ``get_next_cutover_candidate``, this does not skip locked rows —
        used to tell an empty claim from work another worker is holding."""
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .where(
                MerchantMigrationRecord.cutover_status.is_(None),
                *self._selection_filter(selection),
            )
            .limit(1)
        )
        return await self.get_one_or_none(statement) is not None

    async def count_cutover_statuses(
        self,
        migration_id: UUID,
        selection: MerchantMigrationOperationSelection | None = None,
    ) -> dict[MerchantMigrationCutoverStatus | None, int]:
        """How the cutover has settled the imported subscriptions so far, with
        ``None`` counting the ones it hasn't reached."""
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .where(*self._selection_filter(selection))
            .with_only_columns(
                MerchantMigrationRecord.cutover_status,
                func.count(MerchantMigrationRecord.id),
            )
            .order_by(None)
            .group_by(MerchantMigrationRecord.cutover_status)
        )
        result = await self.session.execute(statement)
        return {status: count for status, count in result.all()}

    async def copied_cards(
        self, migration_id: UUID, *, exact: bool = False, pending_only: bool = False
    ) -> dict[UUID, dict[str, Any]]:
        """The card each switchable subscription record would renew with, as its
        stored metadata: the customer's default card when it is one of them."""
        statement = self._payment_method_coverage_statement(
            migration_id, exact=exact
        ).with_only_columns(
            MerchantMigrationRecord.id,
            PaymentMethod.id == Customer.default_payment_method_id,
            PaymentMethod.method_metadata,
        )
        if pending_only:
            statement = statement.where(
                MerchantMigrationRecord.cutover_status.is_(None)
            )
        result = await self.session.execute(statement)
        cards: dict[UUID, dict[str, Any]] = {}
        for record_id, is_default, method_metadata in result.all():
            if is_default or record_id not in cards:
                cards[record_id] = method_metadata
        return cards

    async def payment_method_coverage(
        self, migration_id: UUID, *, exact: bool = False
    ) -> set[UUID]:
        """Switchable subscription record ids whose Polar customer has a card."""
        result = await self.session.execute(
            self._payment_method_coverage_statement(migration_id, exact=exact)
        )
        return {row[0] for row in result.all()}

    async def every_switchable_subscription_has_a_card(
        self, migration_id: UUID, *, exact: bool = False
    ) -> bool:
        """False when there is nothing to switch."""
        switchable = count_subquery(
            self._switchable_subscriptions_statement(migration_id)
        )
        covered = self._payment_method_coverage_statement(
            migration_id, exact=exact
        ).subquery()
        switchable_count = await self.session.scalar(
            select(func.count()).select_from(switchable)
        )
        covered_count = await self.session.scalar(
            select(func.count(distinct(covered.c.id))).select_from(covered)
        )
        return bool(switchable_count) and covered_count == switchable_count

    def _payment_method_coverage_statement(
        self, migration_id: UUID, *, exact: bool
    ) -> Select[UUID]:
        CustomerRecord = aliased(MerchantMigrationRecord)
        payment_method_filters = [
            PaymentMethod.customer_id == Customer.id,
            PaymentMethod.deleted_at.is_(None),
            PaymentMethod.type == "card",
        ]
        if exact:
            payment_method_filters.append(
                or_(
                    PaymentMethod.processor_id
                    == MerchantMigrationRecord.canonical["payment_method"].op("->>")(
                        "source_id"
                    ),
                    PaymentMethod.id == Customer.default_payment_method_id,
                )
            )
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .join(
                CustomerRecord,
                and_(
                    CustomerRecord.organization_id
                    == MerchantMigrationRecord.organization_id,
                    CustomerRecord.type == MerchantMigrationRecordType.customer,
                    CustomerRecord.status == MerchantMigrationRecordStatus.imported,
                    CustomerRecord.target_id.is_not(None),
                    CustomerRecord.source_id
                    == MerchantMigrationRecord.canonical.op("->>")(
                        "customer_source_id"
                    ),
                    CustomerRecord.deleted_at.is_(None),
                ),
            )
            .join(
                Customer,
                and_(
                    Customer.id == CustomerRecord.target_id,
                    Customer.deleted_at.is_(None),
                ),
            )
            .join(
                PaymentMethod,
                and_(*payment_method_filters),
            )
            .with_only_columns(MerchantMigrationRecord.id)
            .order_by(None)
        )
        return statement

    async def reset_cutover(
        self,
        migration_id: UUID,
        selection: MerchantMigrationOperationSelection | None = None,
    ) -> None:
        """Clear the settled-but-not-moved outcomes in the selection so a retry
        looks at them again. What moved stays moved."""
        statement = (
            self._switchable_subscriptions_statement(migration_id)
            .where(
                MerchantMigrationRecord.cutover_status.in_(
                    (
                        MerchantMigrationCutoverStatus.skipped,
                        MerchantMigrationCutoverStatus.failed,
                    )
                ),
                *self._selection_filter(selection),
            )
            .order_by(None)
        )
        for record in await self.get_all(statement):
            await self.update(
                record, update_dict={"cutover_status": None, "cutover_error": None}
            )

    async def pending_subscription_tax_behaviors(
        self, migration_id: UUID
    ) -> dict[str, TaxBehavior]:
        tax_behavior = MerchantMigrationRecord.canonical["tax_behavior"].astext
        statement = (
            self.get_base_statement()
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.pending,
                MerchantMigrationRecord.type
                == MerchantMigrationRecordType.subscription,
            )
            .with_only_columns(MerchantMigrationRecord.source_id, tax_behavior)
            .order_by(None)
            .with_for_update(of=MerchantMigrationRecord)
        )
        return {
            source_id: behavior
            for source_id, raw in (await self.session.execute(statement)).all()
            if (behavior := parse_tax_behavior(raw)) is not None
        }

    async def delete_pending(self, migration_id: UUID) -> None:
        await self.session.execute(
            delete(MerchantMigrationRecord).where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.pending,
            )
        )

    async def delete_pending_batch(self, migration_id: UUID, *, batch_size: int) -> int:
        # Postgres has no `DELETE ... LIMIT`, so the batch is bounded by a subquery.
        batch = (
            select(MerchantMigrationRecord.id)
            .where(
                MerchantMigrationRecord.merchant_migration_id == migration_id,
                MerchantMigrationRecord.status == MerchantMigrationRecordStatus.pending,
            )
            .limit(batch_size)
        )
        result = cast(
            CursorResult[*tuple[Any, ...]],
            await self.session.execute(
                delete(MerchantMigrationRecord).where(
                    MerchantMigrationRecord.id.in_(batch)
                )
            ),
        )
        return result.rowcount

    def _restore_subscription_tax(
        self,
        record: CanonicalRecord,
        *,
        existing: MerchantMigrationRecord | None,
        preserved_tax_behavior: Mapping[str, TaxBehavior] | None,
    ) -> CanonicalRecord:
        if (
            not isinstance(record, CanonicalSubscription)
            or record.tax_behavior is not None
        ):
            return record
        preserved = None
        if (
            existing is not None
            and existing.status == MerchantMigrationRecordStatus.pending
        ):
            preserved = parse_tax_behavior(existing.canonical.get("tax_behavior"))
        if preserved is None and preserved_tax_behavior is not None:
            preserved = preserved_tax_behavior.get(record.source_id)
        return (
            replace(record, tax_behavior=preserved) if preserved is not None else record
        )

    async def upsert(
        self,
        merchant_migration: MerchantMigration,
        organization: Organization,
        record: CanonicalRecord,
        *,
        merge_product_prices: bool = False,
        preserved_tax_behavior: Mapping[str, TaxBehavior] | None = None,
    ) -> MerchantMigrationRecord:
        """Idempotently stage a record, keyed per org by (type, source_id). A
        re-run refreshes a still-pending row; imported/skipped/failed rows are
        left as-is so a prior run's results aren't re-imported."""
        existing = await self.get_by_source(
            organization_id=organization.id,
            type=record.type,
            source_id=record.source_id,
        )
        if isinstance(record, CanonicalProduct):
            reconciled = await self._reconcile_archived_sibling(
                merchant_migration, organization, record, existing
            )
            if isinstance(reconciled, MerchantMigrationRecord):
                return reconciled
            record = reconciled
        return await self._stage(
            merchant_migration,
            organization,
            record,
            existing,
            merge_product_prices=merge_product_prices,
            preserved_tax_behavior=preserved_tax_behavior,
        )

    async def _stage(
        self,
        merchant_migration: MerchantMigration,
        organization: Organization,
        record: CanonicalRecord,
        existing: MerchantMigrationRecord | None,
        *,
        merge_product_prices: bool,
        preserved_tax_behavior: Mapping[str, TaxBehavior] | None = None,
    ) -> MerchantMigrationRecord:
        record = self._restore_subscription_tax(
            record,
            existing=existing,
            preserved_tax_behavior=preserved_tax_behavior,
        )
        canonical = serialize(record)
        if existing is not None:
            if existing.status == MerchantMigrationRecordStatus.pending:
                if (
                    merge_product_prices
                    and existing.merchant_migration_id == merchant_migration.id
                    and isinstance(record, CanonicalProduct)
                ):
                    current = deserialize(existing.type, existing.canonical)
                    if isinstance(current, CanonicalProduct):
                        record = replace(record, prices=_merged_prices(current, record))
                        canonical = serialize(record)
                if (
                    existing.merchant_migration_id == merchant_migration.id
                    and isinstance(record, CanonicalDiscount)
                ):
                    current = deserialize(existing.type, existing.canonical)
                    if isinstance(current, CanonicalDiscount):
                        record = self._merge_discount_code(current, record)
                        canonical = serialize(record)
                return await self.update(
                    existing,
                    update_dict={
                        "canonical": canonical,
                        "merchant_migration_id": merchant_migration.id,
                    },
                    flush=True,
                )
            return existing
        return await self.create(
            MerchantMigrationRecord(
                merchant_migration=merchant_migration,
                organization=organization,
                type=record.type,
                source_id=record.source_id,
                canonical=canonical,
            ),
            flush=True,
        )

    async def _reconcile_archived_sibling(
        self,
        merchant_migration: MerchantMigration,
        organization: Organization,
        product: CanonicalProduct,
        existing: MerchantMigrationRecord | None,
    ) -> CanonicalProduct | MerchantMigrationRecord:
        """Prices a product's row didn't hold used to stage on a `:archived`
        sibling row, which imported as a second Polar product. They stage on the
        row itself now. Returns the product to stage, or the row to return when
        there's nothing left to stage.

        An imported row takes the prices it doesn't hold yet, and the switch
        adds each new amount to its Polar product. A skipped row stays as it is. A pending
        sibling folds into its product's row. An imported one keeps the inactive
        prices it holds, so a row that's still pending doesn't take them twice.
        """
        sibling = await self.get_by_source(
            organization_id=organization.id,
            type=MerchantMigrationRecordType.product,
            source_id=f"{product.source_id}:archived",
        )
        if existing is not None and existing.status != (
            MerchantMigrationRecordStatus.pending
        ):
            if existing.status == MerchantMigrationRecordStatus.imported:
                await self._add_prices_to_imported(existing, product, sibling)
            return existing
        if sibling is None:
            return product
        held = deserialize(sibling.type, sibling.canonical)
        assert isinstance(held, CanonicalProduct)
        if sibling.status == MerchantMigrationRecordStatus.imported:
            held_keys = {canonical_price_key(price) for price in held.prices}
            prices = [
                price
                for price in product.prices
                if price.active or canonical_price_key(price) not in held_keys
            ]
            if not prices:
                return existing or sibling
            return replace(product, prices=prices)
        if sibling.status != MerchantMigrationRecordStatus.pending:
            return product
        await self.soft_delete(sibling, flush=True)
        stopped = replace(
            held, prices=[replace(price, active=False) for price in held.prices]
        )
        return replace(product, prices=_merged_prices(stopped, product))

    async def _add_prices_to_imported(
        self,
        imported: MerchantMigrationRecord,
        product: CanonicalProduct,
        sibling: MerchantMigrationRecord | None,
    ) -> None:
        """A price the source added since, like the one Lemon Squeezy creates
        when a subscriber changes plan, or a price copied into an older store
        currency. It joins as an inactive price: Polar keeps selling what it
        sells, and the new amount only bills the subscribers moved onto it."""
        current = deserialize(imported.type, imported.canonical)
        assert isinstance(current, CanonicalProduct)
        incoming = list(product.prices)
        if sibling is not None and sibling.status == (
            MerchantMigrationRecordStatus.pending
        ):
            held = deserialize(sibling.type, sibling.canonical)
            assert isinstance(held, CanonicalProduct)
            incoming.extend(held.prices)
            await self.soft_delete(sibling, flush=True)
        keys = {canonical_price_key(price) for price in current.prices}
        added: list[CanonicalPrice] = []
        for price in incoming:
            key = canonical_price_key(price)
            if key in keys:
                continue
            keys.add(key)
            added.append(replace(price, active=False, is_default=False))
        if added:
            await self.update(
                imported,
                update_dict={
                    "canonical": serialize(
                        replace(current, prices=[*current.prices, *added])
                    )
                },
                flush=True,
            )

    @staticmethod
    def _merge_discount_code(
        current: CanonicalDiscount, incoming: CanonicalDiscount
    ) -> CanonicalDiscount:
        """Attach the first Polar-valid promotion code, preferring one that can
        still be redeemed. Extra usable codes are counted so the precheck can warn.

        Coupons are extracted before their promotion codes, so a coupon record
        starts the code set over: a staged code's cap may be stale until its own
        record arrives, and keeping it would make the pick depend on order."""
        if incoming.code is None:
            return incoming
        if current.code is None:
            return replace(
                current,
                code=incoming.code,
                max_redemptions=incoming.max_redemptions,
                ends_at=earlier_datetime(current.ends_at, incoming.ends_at),
            )
        if current.code != incoming.code:
            if incoming.max_redemptions == 0:
                return current
            if current.max_redemptions == 0:
                return replace(incoming, extra_codes=current.extra_codes)
            return replace(current, extra_codes=current.extra_codes + 1)
        return replace(
            current,
            max_redemptions=tighter_cap(
                incoming.max_redemptions, current.max_redemptions
            ),
            ends_at=earlier_datetime(incoming.ends_at, current.ends_at),
        )
