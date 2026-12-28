from typing import Any, Self
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
import stripe as stripe_lib
from pytest_mock import MockerFixture

import scripts.unbind_customers_awaiting_stripe_copy as script
from polar.kit.db.postgres import AsyncSession
from polar.merchant_migration.repository import MerchantMigrationRepository
from polar.models import Organization
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.worker import JobQueueManager, enqueue_job
from scripts.unbind_customers_awaiting_stripe_copy import (
    MigrationUnbinding,
    unbind_migration_customers,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment_method
from tests.merchant_migration._helpers import awaiting_copy, imported_customer


@pytest.fixture
def stripe_customer_exists(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch.object(
        script, "stripe_customer_exists", AsyncMock(return_value=False)
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("stripe_customer_exists")
class TestUnbindCustomersAwaitingStripeCopy:
    async def test_unbinds_customers_bound_before_the_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until="start_copy",
        )
        bound = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )
        charged = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_2",
            own_stripe_customer_id="cus_ls_2",
            copied_stripe_customer_id="cus_ls_2",
        )
        await create_payment_method(save_fixture, charged)
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_3",
            own_stripe_customer_id="cus_own",
            copied_stripe_customer_id="cus_ls_3",
        )

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_before_stripe_copy() == [migration]

        unbinding = await unbind_migration_customers(session, migration, execute=True)

        assert unbinding is not None
        assert unbinding.unbind == [bound]
        assert unbinding.charged == [charged]
        await session.flush()
        await session.refresh(bound)
        assert bound.stripe_customer_id is None

    async def test_unbinds_customers_of_a_migration_finished_without_copy(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until="start_copy",
        )
        migration.step = MerchantMigrationStep.closed
        await save_fixture(migration)
        bound = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_before_stripe_copy() == [migration]

        unbinding = await unbind_migration_customers(session, migration, execute=True)

        assert unbinding is not None
        assert unbinding.unbind == [bound]
        await session.flush()
        await session.refresh(bound)
        assert bound.stripe_customer_id is None

    async def test_keeps_customers_whose_stripe_customer_exists(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        stripe_customer_exists: AsyncMock,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until="start_copy",
        )
        copied = await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )
        stripe_customer_exists.return_value = True

        unbinding = await unbind_migration_customers(session, migration, execute=True)

        assert unbinding is not None
        assert unbinding.unbind == []
        assert unbinding.on_stripe == [copied]
        stripe_customer_exists.assert_awaited_once_with("cus_ls_1")
        await session.refresh(copied)
        assert copied.stripe_customer_id == "cus_ls_1"

    async def test_ignores_migrations_whose_copy_landed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await awaiting_copy(
            save_fixture,
            organization,
            MerchantMigrationSourcePlatform.lemon_squeezy,
            until="verify_cards",
        )
        await imported_customer(
            save_fixture,
            migration,
            organization,
            source_id="ls_1",
            own_stripe_customer_id="cus_ls_1",
            copied_stripe_customer_id="cus_ls_1",
        )

        repository = MerchantMigrationRepository.from_session(session)
        assert await repository.list_before_stripe_copy() == []
        assert (
            await unbind_migration_customers(session, migration, execute=True) is None
        )


@pytest.mark.anyio
class TestStripeCustomerExists:
    async def test_existing(self, mocker: MockerFixture) -> None:
        mocker.patch.object(
            stripe_lib.Customer,
            "retrieve_async",
            AsyncMock(return_value=stripe_lib.Customer.construct_from({}, "")),
        )
        assert await script.stripe_customer_exists("cus_1") is True

    async def test_deleted(self, mocker: MockerFixture) -> None:
        mocker.patch.object(
            stripe_lib.Customer,
            "retrieve_async",
            AsyncMock(
                return_value=stripe_lib.Customer.construct_from({"deleted": True}, "")
            ),
        )
        assert await script.stripe_customer_exists("cus_1") is False

    async def test_missing(self, mocker: MockerFixture) -> None:
        mocker.patch.object(
            stripe_lib.Customer,
            "retrieve_async",
            AsyncMock(
                side_effect=stripe_lib.InvalidRequestError(
                    "No such customer", "id", code="resource_missing"
                )
            ),
        )
        assert await script.stripe_customer_exists("cus_1") is False

    async def test_other_error_raises(self, mocker: MockerFixture) -> None:
        mocker.patch.object(
            stripe_lib.Customer,
            "retrieve_async",
            AsyncMock(
                side_effect=stripe_lib.InvalidRequestError(
                    "Invalid request", "id", code="parameter_invalid"
                )
            ),
        )
        with pytest.raises(stripe_lib.InvalidRequestError):
            await script.stripe_customer_exists("cus_1")


class _FakeSession:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None: ...

    async def commit(self) -> None:
        self.events.append("commit")


class TestUnbindCustomersAwaitingStripeCopyCommand:
    def test_execute_persists_jobs_before_commit_and_publishes_after(
        self,
    ) -> None:
        events: list[str] = []
        session = _FakeSession(events)
        flushed_actors: list[str] = []
        migration = MagicMock(id=uuid4())

        async def unbind(*args: Any, **kwargs: Any) -> MigrationUnbinding:
            enqueue_job("customer.webhook", "customer.updated", str(uuid4()))
            return MigrationUnbinding(migration.id)

        async def flush_to_database(
            self: JobQueueManager, broker: Any, db_session: Any
        ) -> None:
            assert db_session is session
            events.append("flush_to_database")

        async def flush(
            self: JobQueueManager, broker: Any, redis: Any, db_session: Any | None
        ) -> None:
            events.append("flush")
            flushed_actors.extend(actor for actor, _, _, _ in self._enqueued_jobs)
            self.reset()

        migration_repository = MagicMock()
        migration_repository.from_session.return_value.list_before_stripe_copy = (
            AsyncMock(return_value=[migration])
        )

        with (
            patch.object(
                script,
                "create_async_engine",
                return_value=MagicMock(dispose=AsyncMock()),
            ),
            patch.object(
                script, "create_async_sessionmaker", return_value=lambda: session
            ),
            patch.object(
                script, "create_redis", return_value=MagicMock(aclose=AsyncMock())
            ),
            patch.object(script, "MerchantMigrationRepository", migration_repository),
            patch.object(script, "unbind_migration_customers", unbind),
            patch.object(JobQueueManager, "flush_to_database", flush_to_database),
            patch.object(JobQueueManager, "flush", flush),
        ):
            script.unbind_customers_awaiting_stripe_copy(execute=True)

        assert events[:3] == ["flush_to_database", "commit", "flush"]
        assert flushed_actors == ["customer.webhook"]
