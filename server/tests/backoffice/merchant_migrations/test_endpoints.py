import re
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta

import httpx2
import pytest
import stripe as stripe_lib
from pytest_mock import MockerFixture

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.kit.utils import utc_now
from polar.merchant_migration import card_mapping_import, pan_transfer
from polar.merchant_migration.canonical import (
    CanonicalBenefit,
    CanonicalCollectionMethod,
    CanonicalCustomer,
    CanonicalPrice,
    CanonicalPricingScheme,
    CanonicalProduct,
    CanonicalSubscription,
    CanonicalSubscriptionStatus,
)
from polar.merchant_migration.card_mapping_import import (
    CardMappingImportFile,
    CardMappingImportStatus,
)
from polar.merchant_migration.pan_transfer import (
    PanStepActor,
    PanStepOwner,
    PanStepStatus,
    PanTransferMethod,
    PanTransferStep,
)
from polar.merchant_migration.repository import (
    MerchantMigrationRecordRepository,
    MerchantMigrationRepository,
)
from polar.merchant_migration.tasks import merchant_migration_import_card_mapping
from polar.models import MerchantMigration, Organization
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.merchant_migration import (
    MerchantMigrationSourcePlatform,
    MerchantMigrationStep,
)
from polar.models.merchant_migration_record import MerchantMigrationRecordStatus
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from polar.redis import Redis, get_redis
from tests.fixtures.database import SaveFixture
from tests.merchant_migration._helpers import (
    MAPPING_CSV_HEADER,
    imported_customer,
    pan_step_required_inputs,
)


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession, redis: Redis
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    backoffice_app.dependency_overrides[get_redis] = lambda: redis
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)
        backoffice_app.dependency_overrides.pop(get_redis, None)


async def _create_migration(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    step: MerchantMigrationStep = MerchantMigrationStep.source_setup,
    steps: list[PanTransferStep] | None = None,
    source_platform: MerchantMigrationSourcePlatform = (
        MerchantMigrationSourcePlatform.stripe
    ),
    source_credentials: dict[str, str] | None = None,
) -> MerchantMigration:
    migration = MerchantMigration(
        organization=organization,
        source_platform=source_platform,
        source_credentials=source_credentials or {},
        step=step,
        pan_transfer_steps=steps or [],
    )
    await save_fixture(migration)
    return migration


def _advance_to(key: str) -> list[PanTransferStep]:
    steps = pan_transfer.build(PanTransferMethod.pan_copy)
    while True:
        current = pan_transfer.current(steps)
        assert current is not None
        if current.key == key:
            return steps
        actor = (
            PanStepActor.system
            if current.owner == PanStepOwner.polar_app
            else PanStepActor.ops
        )
        template = pan_transfer._template(PanTransferMethod.pan_copy, current.key)
        steps = pan_transfer.complete(
            PanTransferMethod.pan_copy,
            steps,
            current.key,
            actor=actor,
            inputs=pan_step_required_inputs(template),
        )


async def _post_action(
    client: httpx2.AsyncClient, url: str, data: dict[str, str] | None = None
) -> httpx2.Response:
    """POST the way htmx does, and assert the browser is sent back to the detail
    page — without the `HX-Redirect` header the operator keeps staring at the
    pre-action page."""
    response = await client.post(url, data=data or {}, headers={"HX-Request": "true"})

    assert response.status_code == 200
    assert "merchant-migrations" in response.headers["HX-Redirect"]
    return response


async def _reload(session: AsyncSession, migration: MerchantMigration) -> None:
    """Round-trip the migration through the database.

    Flush first: `refresh` expires the instance, which would throw away the
    request's pending change instead of writing it, and we'd read back the old
    row and think nothing was saved.
    """
    await session.flush()
    await session.refresh(migration)


@pytest.mark.anyio
class TestList:
    async def test_lists_a_migration_with_its_organization(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)

        response = await backoffice_client.get("/merchant-migrations/")

        assert response.status_code == 200
        assert organization.display_name in response.text

    async def test_needs_ops_view_hides_a_migration_waiting_on_the_merchant(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "needs_ops"}
        )

        assert response.status_code == 200
        assert "No migrations in this view." in response.text

    async def test_overdue_merchant_step_is_active_not_needs_ops(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        steps = _advance_to("start_copy")
        steps[1].started_at = utc_now() - timedelta(days=10)
        await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=steps,
        )

        needs_ops = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "needs_ops"}
        )
        active = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "active"}
        )

        assert "No migrations in this view." in needs_ops.text
        assert organization.display_name in active.text
        assert "10d overdue" in active.text

    async def test_needs_ops_view_shows_an_ops_owned_step(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("authorize_copy"),
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "needs_ops"}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert "Ops action" in response.text

    async def test_completed_view_excludes_running_migrations(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "completed"}
        )

        assert response.status_code == 200
        assert "No migrations in this view." in response.text

    async def test_completed_view_lists_finished_migrations(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.completed
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "completed"}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert "Step 6 of 6" in response.text
        assert "Done" in response.text
        assert "No migrations in this view." not in response.text
        assert "close the migration out" not in response.text

    async def test_active_view_excludes_finished(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.completed
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "active"}
        )

        assert response.status_code == 200
        assert "No migrations in this view." in response.text

    async def test_needs_ops_view_excludes_finished(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.completed
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "needs_ops"}
        )

        assert response.status_code == 200
        assert "No migrations in this view." in response.text

    async def test_search_matches_the_organization_slug(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)
        await _create_migration(save_fixture, organization_second)
        assert organization.slug is not None

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"q": organization.slug.upper()}
        )

        assert response.status_code == 200
        assert organization.display_name in response.text
        assert organization_second.display_name not in response.text

    async def test_filters_by_step(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)
        await _create_migration(
            save_fixture, organization_second, step=MerchantMigrationStep.pre_check
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"step": "pre_check", "source": ""}
        )

        assert response.status_code == 200
        assert organization_second.display_name in response.text
        assert organization.display_name not in response.text

    async def test_filters_by_attention(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)
        await _create_migration(
            save_fixture,
            organization_second,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("authorize_copy"),
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"attention": "ops_action"}
        )

        assert response.status_code == 200
        assert organization_second.display_name in response.text
        assert organization.display_name not in response.text

    async def test_tabs_keep_the_filters(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"source": "stripe"}
        )

        assert "source=stripe&amp;view=completed" in response.text

    @pytest.mark.parametrize(
        ("sorting", "first_is_organization"),
        [("organization", True), ("-organization", False)],
    )
    async def test_sorts_by_organization(
        self,
        sorting: str,
        first_is_organization: bool,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        organization.name = "Aardvark"
        organization_second.name = "Zebra"
        await _create_migration(save_fixture, organization)
        await _create_migration(save_fixture, organization_second)

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"sorting": sorting}
        )

        assert response.status_code == 200
        aardvark_first = response.text.index("Aardvark") < response.text.index("Zebra")
        assert aardvark_first is first_is_organization


async def _stage_monthly_subscription(
    session: AsyncSession,
    migration: MerchantMigration,
    organization: Organization,
    *,
    amount: int,
    status: MerchantMigrationRecordStatus,
) -> None:
    """One product priced monthly plus a subscription on it, so the page has MRR."""
    record_repository = MerchantMigrationRecordRepository.from_session(session)
    product = await record_repository.upsert(
        migration,
        organization,
        CanonicalProduct(
            source_id="prod_1:month",
            product_source_id="prod_1",
            name="Pro",
            recurring_interval="month",
            recurring_interval_count=1,
            prices=[
                CanonicalPrice(
                    source_id="price_1",
                    currency="usd",
                    amount=amount,
                    pricing_scheme=CanonicalPricingScheme.fixed,
                )
            ],
        ),
    )
    await record_repository.update(
        product,
        update_dict={"status": MerchantMigrationRecordStatus.imported},
        flush=True,
    )
    subscription = await record_repository.upsert(
        migration,
        organization,
        CanonicalSubscription(
            source_id="sub_1",
            customer_source_id="cus_1",
            price_source_id="price_1",
            status=CanonicalSubscriptionStatus.active,
            collection_method=CanonicalCollectionMethod.charge_automatically,
            current_period_start=None,
            current_period_end=None,
            trialing=False,
            paused_collection=False,
            line_item_count=1,
            quantity=1,
            payment_method=None,
            currency="usd",
        ),
    )
    await record_repository.update(
        subscription, update_dict={"status": status}, flush=True
    )


@pytest.mark.anyio
class TestMrr:
    async def test_list_shows_the_monthly_total(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        await _stage_monthly_subscription(
            session,
            migration,
            organization,
            amount=2900,
            status=MerchantMigrationRecordStatus.imported,
        )

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "all"}
        )

        assert response.status_code == 200
        assert "$29.00 /mo" in response.text
        assert "100% on Polar" in response.text

    async def test_detail_splits_moved_from_still_to_move(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)
        await _stage_monthly_subscription(
            session,
            migration,
            organization,
            amount=5000,
            status=MerchantMigrationRecordStatus.pending,
        )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "MRR at stake" in response.text
        assert "Still to move" in response.text
        assert "$50.00" in response.text
        assert "0% of the migration" in response.text

    async def test_a_migration_with_no_subscriptions_says_so(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await _create_migration(save_fixture, organization)

        response = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "all"}
        )

        assert response.status_code == 200
        assert "No recurring revenue staged" in response.text


@pytest.mark.anyio
class TestDetail:
    async def test_shows_the_checklist_and_the_ops_action(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("authorize_copy"),
        )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "Accept the incoming copy" in response.text
        assert "Ops action needed" in response.text
        assert "Complete step" in response.text

    async def test_says_the_card_transfer_has_not_started(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.create_catalog
        )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "hasn't started the card transfer yet" in response.text

    async def test_lists_failed_records_with_their_error(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        canonical = CanonicalCustomer(
            source_id="cus_1", email="a@example.com", name="A", country="US"
        )
        migration = await _create_migration(save_fixture, organization)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        record = await record_repository.upsert(migration, organization, canonical)
        await record_repository.update(
            record,
            update_dict={
                "status": MerchantMigrationRecordStatus.failed,
                "error": "Stripe said no",
            },
            flush=True,
        )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "Failed records" in response.text
        assert "Stripe said no" in response.text
        assert canonical.source_id in response.text

    async def test_lists_files_the_source_refused_as_merchant_work(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.completed
        )
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        record = await record_repository.upsert(
            migration,
            organization,
            CanonicalBenefit(
                source_id="1:downloadables:10",
                kind="downloadables",
                description="Sample pack",
                product_source_ids=[],
            ),
        )
        await record_repository.update(
            record,
            update_dict={
                "status": MerchantMigrationRecordStatus.failed,
                "error": "Couldn't copy pack.zip from Lemon Squeezy.",
            },
            flush=True,
        )

        detail = await backoffice_client.get(f"/merchant-migrations/{migration.id}")
        needs_ops = await backoffice_client.get(
            "/merchant-migrations/", params={"view": "needs_ops"}
        )

        assert detail.status_code == 200
        assert "Files the merchant uploads" in detail.text
        assert "Couldn't copy pack.zip" in detail.text
        assert "Failed records" not in detail.text
        assert "Ops action" not in detail.text
        assert "No migrations in this view." in needs_ops.text

    async def test_lists_failed_records_when_refused_files_fill_the_limit(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.backoffice.merchant_migrations.endpoints.FAILED_RECORDS_LIMIT", 1
        )
        migration = await _create_migration(save_fixture, organization)
        record_repository = MerchantMigrationRecordRepository.from_session(session)
        for canonical, error in (
            (
                CanonicalBenefit(
                    source_id="1:downloadables:10",
                    kind="downloadables",
                    description="Sample pack",
                    product_source_ids=[],
                ),
                "Couldn't copy pack.zip from Lemon Squeezy.",
            ),
            (
                CanonicalCustomer(
                    source_id="cus_1", email="a@example.com", name="A", country="US"
                ),
                "Stripe said no",
            ),
        ):
            record = await record_repository.upsert(migration, organization, canonical)
            await record_repository.update(
                record,
                update_dict={
                    "status": MerchantMigrationRecordStatus.failed,
                    "error": error,
                },
                flush=True,
            )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "Failed records" in response.text
        assert "Stripe said no" in response.text
        assert "Files the merchant uploads" in response.text

    async def test_links_the_organization_slug_to_the_organization_page(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(save_fixture, organization)

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        organization_url = f"/organizations/{organization.id}"
        assert re.search(
            rf'<a href="[^"]*{organization_url}" class="link">{organization.slug}</a>',
            response.text,
        )

    async def test_unknown_migration_is_not_found(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.get(
            f"/merchant-migrations/{MerchantMigration.generate_id()}"
        )

        assert response.status_code == 404

    async def test_completed_detail_reads_as_done(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture, organization, step=MerchantMigrationStep.completed
        )

        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")

        assert response.status_code == 200
        assert "Completed" in response.text
        assert "Done" in response.text
        assert "Migration completed" in response.text
        assert "Ops action needed" not in response.text
        assert "close the migration out" not in response.text


@pytest.mark.anyio
class TestClose:
    async def test_queues_the_close(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job = mocker.patch(
            "polar.backoffice.merchant_migrations.endpoints.enqueue_job"
        )
        migration = await _create_migration(save_fixture, organization)

        await _post_action(
            backoffice_client, f"/merchant-migrations/{migration.id}/close"
        )

        enqueue_job.assert_called_once_with(
            "merchant_migration.close", merchant_migration_id=migration.id
        )


@pytest.mark.anyio
class TestPastPurchases:
    async def test_offers_it_on_a_lemon_squeezy_migration_with_its_key(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        stripe = await _create_migration(save_fixture, organization)
        response = await backoffice_client.get(f"/merchant-migrations/{stripe.id}")
        assert "Grant past purchases again" not in response.text

        migration = await _create_migration(
            save_fixture,
            organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            source_credentials={"api_key_encrypted": "key", "store_id": "1"},
        )
        response = await backoffice_client.get(f"/merchant-migrations/{migration.id}")
        assert "Grant past purchases again" in response.text

    async def test_queues_the_grants(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")
        migration = await _create_migration(
            save_fixture,
            organization,
            source_platform=MerchantMigrationSourcePlatform.lemon_squeezy,
            source_credentials={"api_key_encrypted": "key", "store_id": "1"},
        )

        await _post_action(
            backoffice_client, f"/merchant-migrations/{migration.id}/past-purchases"
        )

        enqueue_job.assert_called_once_with(
            "merchant_migration.grant_past_purchases",
            merchant_migration_id=migration.id,
            page=1,
        )


@pytest.mark.anyio
class TestCompleteStep:
    async def test_completes_an_ops_owned_step(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("authorize_copy"),
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/authorize_copy/complete",
        )

        await _reload(session, migration)
        completed = next(
            step
            for step in migration.pan_transfer_steps
            if step.key == "authorize_copy"
        )
        assert completed.status == PanStepStatus.completed
        assert completed.completed_by == PanStepActor.ops
        current = pan_transfer.current(migration.pan_transfer_steps)
        assert current is not None
        assert current.key == "stripe_copy"

    async def test_stores_the_inputs_the_step_collects(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/start_copy/complete",
            {"stripe_migration_request_id": "migreq_123"},
        )

        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "start_copy"
        )
        assert step.inputs == {"stripe_migration_request_id": "migreq_123"}

    async def test_warns_when_completing_on_the_merchants_behalf(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )

        response = await backoffice_client.get(
            f"/merchant-migrations/{migration.id}/steps/start_copy/complete"
        )

        assert response.status_code == 200
        assert "on the merchant's behalf" in response.text

    async def test_a_step_that_is_not_current_is_refused(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )

        response = await backoffice_client.post(
            f"/merchant-migrations/{migration.id}/steps/cutover/complete",
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        await _reload(session, migration)
        cutover = next(
            step for step in migration.pan_transfer_steps if step.key == "cutover"
        )
        assert cutover.status == PanStepStatus.blocked

    async def test_stripe_copy_accepts_customers_without_payment_method(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        for source_id in ("cus_1", "cus_2"):
            await imported_customer(
                save_fixture, migration, organization, source_id=source_id
            )
        get_payment_method = mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method"
        )
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await backoffice_client.post(
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/complete",
            files={
                "payment_method_mapping": (
                    "mapping.csv",
                    (
                        b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                        b"cus_1,,cus_1,\n"
                        b"cus_2,pm_old,cus_2,\n"
                    ),
                    "text/csv",
                )
            },
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert "HX-Redirect" not in response.headers
        assert "Importing in the background" in response.text
        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.status != PanStepStatus.completed

        (job,) = enqueue_job.call_args_list
        assert job.args == ("merchant_migration.import_card_mapping",)
        await merchant_migration_import_card_mapping(**job.kwargs)

        progress = await backoffice_client.get(
            f"/merchant-migrations/card-mappings/imports/{job.kwargs['import_id']}",
            headers={"HX-Request": "true"},
        )
        assert "All 1 files are done." in progress.text
        assert f"/merchant-migrations/{migration.id}" in progress.text
        get_payment_method.assert_not_called()
        session.expunge_all()
        reloaded = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert reloaded is not None
        step = next(
            step for step in reloaded.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.status == PanStepStatus.completed

    async def test_stripe_copy_import_waits_for_a_running_import(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")
        await card_mapping_import.claim_migration(redis, migration.id, uuid.uuid4())

        await backoffice_client.post(
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/complete",
            files={
                "payment_method_mapping": (
                    "mapping.csv",
                    MAPPING_CSV_HEADER + b"cus_1,,cus_1,\n",
                    "text/csv",
                )
            },
            headers={"HX-Request": "true"},
        )
        (job,) = enqueue_job.call_args_list
        await merchant_migration_import_card_mapping(**job.kwargs)

        progress = await backoffice_client.get(
            f"/merchant-migrations/card-mappings/imports/{job.kwargs['import_id']}",
            headers={"HX-Request": "true"},
        )
        assert "Another import of this migration" in progress.text
        session.expunge_all()
        reloaded = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration.id
        )
        assert reloaded is not None
        step = next(
            step for step in reloaded.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.status != PanStepStatus.completed

    async def test_stripe_copy_refuses_another_merchants_mapping(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        response = await backoffice_client.post(
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/complete",
            files={
                "payment_method_mapping": (
                    "mapping.csv",
                    (
                        b"customer_id_old,source_id_old,customer_id_new,source_id_new\n"
                        b"cus_other,pm_old,cus_other,pm_new\n"
                    ),
                    "text/csv",
                )
            },
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert "HX-Redirect" not in response.headers
        assert "belong to this organization" in response.text
        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.status != PanStepStatus.completed

    async def test_unknown_step_is_not_found(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )

        response = await backoffice_client.post(
            f"/merchant-migrations/{migration.id}/steps/not_a_step/complete"
        )

        assert response.status_code == 404


def _mapping_files(
    *files: tuple[str, bytes],
) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [
        ("payment_method_mappings", (name, MAPPING_CSV_HEADER + rows, "text/csv"))
        for name, rows in files
    ]


async def _import_in_background(
    mocker: MockerFixture,
    backoffice_client: httpx2.AsyncClient,
    *files: tuple[str, bytes],
) -> httpx2.Response:
    enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")
    applied = await backoffice_client.post(
        "/merchant-migrations/card-mappings",
        data={"apply": "1"},
        files=_mapping_files(*files),
        headers={"HX-Request": "true"},
    )
    assert applied.status_code == 200
    jobs = list(enqueue_job.call_args_list)
    if not jobs:
        return applied
    for job in jobs:
        assert job.args == ("merchant_migration.import_card_mapping",)
        await merchant_migration_import_card_mapping(**job.kwargs)
    import_id = jobs[0].kwargs["import_id"]
    progress = await backoffice_client.get(
        f"/merchant-migrations/card-mappings/imports/{import_id}",
        headers={"HX-Request": "true"},
    )
    assert progress.status_code == 200
    return progress


@pytest.mark.anyio
class TestUploadCardMappings:
    async def test_previews_each_file_with_its_migration(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        response = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            files=_mapping_files(
                ("ours.csv", b"cus_1,pm_old,cus_1,pm_new\n"),
                ("unknown.csv", b"cus_other,pm_old,cus_other,pm_new\n"),
                ("broken.csv", b"cus_1,pm_old,cus_2,pm_new\n"),
            ),
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert f'value="{migration.id}" selected' in response.text
        assert "Matched" in response.text
        assert "No migration waiting on its Stripe copy" in response.text
        assert "changes the Stripe customer ID" in response.text

    async def test_imports_the_matched_files(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        migrations = []
        for org, customer_id in (
            (organization, "cus_1"),
            (organization_second, "cus_2"),
        ):
            migration = await _create_migration(
                save_fixture,
                org,
                step=MerchantMigrationStep.copy_cards,
                steps=_advance_to("stripe_copy"),
            )
            await imported_customer(save_fixture, migration, org, source_id=customer_id)
            migrations.append(migration)

        migration_ids = [migration.id for migration in migrations]
        session.expunge_all()

        response = await _import_in_background(
            mocker,
            backoffice_client,
            ("first.csv", b"cus_1,,cus_1,\n"),
            ("second.csv", b"cus_2,,cus_2,\n"),
        )

        assert response.status_code == 200
        assert response.text.count("Imported for") == 2
        assert "All 2 files are done." in response.text
        assert "every 2s" not in response.text
        repository = MerchantMigrationRepository.from_session(session)
        for migration_id in migration_ids:
            reloaded = await repository.get_by_id(migration_id)
            assert reloaded is not None
            step = next(
                step
                for step in reloaded.pan_transfer_steps
                if step.key == "stripe_copy"
            )
            assert step.status == PanStepStatus.completed

    async def test_queues_the_import_and_polls_its_progress(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            data={"apply": "1"},
            files=_mapping_files(("mapping.csv", b"cus_1,,cus_1,\n")),
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        enqueue_job.assert_called_once()
        import_id = enqueue_job.call_args.kwargs["import_id"]
        assert f"/card-mappings/imports/{import_id}" in response.text
        assert "every 2s" in response.text
        assert "Waiting to import." in response.text
        await _reload(session, migration)
        current = pan_transfer.current(migration.pan_transfer_steps)
        assert current is not None
        assert current.key == "stripe_copy"

    async def test_reports_a_chosen_migration_that_no_longer_matches(
        self,
        mocker: MockerFixture,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )
        enqueue_job = mocker.patch("polar.merchant_migration.service.enqueue_job")

        response = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            data={"apply": "1", "migration_0": str(uuid.uuid4())},
            files=_mapping_files(("mapping.csv", b"cus_1,,cus_1,\n")),
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert "the chosen migration no longer matches: mapping.csv" in response.text
        enqueue_job.assert_not_called()

    async def test_shows_cards_skipped_for_customers_left_out_as_a_note(
        self, backoffice_client: httpx2.AsyncClient, redis: Redis
    ) -> None:
        file = CardMappingImportFile("mapping.csv", uuid.uuid4(), "Acme")
        import_id = await card_mapping_import.create(redis, [(file, b"")])
        await card_mapping_import.save_file(
            redis,
            import_id,
            0,
            file.with_status(
                CardMappingImportStatus.imported, not_migrated_customers=106
            ),
        )

        response = await backoffice_client.get(
            f"/merchant-migrations/card-mappings/imports/{import_id}",
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert '<div class="text-success">Imported for Acme.</div>' in response.text
        assert "106 cards skipped" in response.text
        assert "text-warning" not in response.text

    async def test_expired_progress(
        self, backoffice_client: httpx2.AsyncClient
    ) -> None:
        response = await backoffice_client.get(
            f"/merchant-migrations/card-mappings/imports/{uuid.uuid4()}",
            headers={"HX-Request": "true"},
        )

        assert response.status_code == 200
        assert "progress has expired" in response.text
        assert "every 2s" not in response.text

    async def test_a_stripe_error_fails_only_its_file(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        migrations = []
        for org, customer_id in (
            (organization, "cus_1"),
            (organization_second, "cus_2"),
        ):
            migration = await _create_migration(
                save_fixture,
                org,
                step=MerchantMigrationStep.copy_cards,
                steps=_advance_to("stripe_copy"),
            )
            await imported_customer(save_fixture, migration, org, source_id=customer_id)
            migrations.append(migration)
        mocker.patch(
            "polar.merchant_migration.cards.stripe_service.get_payment_method",
            side_effect=stripe_lib.APIConnectionError("Stripe is down"),
        )

        response = await _import_in_background(
            mocker,
            backoffice_client,
            ("failing.csv", b"cus_1,pm_old,cus_1,pm_new\n"),
            ("fine.csv", b"cus_2,,cus_2,\n"),
        )

        assert response.status_code == 200
        assert "Stripe is down" in response.text
        assert response.text.count("Imported for") == 1

    async def test_proposes_the_duplicate_file_with_cards(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )

        response = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            files=_mapping_files(
                ("empty.csv", b"cus_1,,cus_1,\n"),
                ("filled.csv", b"cus_1,pm_old,cus_1,pm_new\n"),
            ),
            headers={"HX-Request": "true"},
        )

        empty, filled = response.text.split('title="filled.csv"')
        assert f'value="{migration.id}" selected' not in empty
        assert f'value="{migration.id}" selected' in filled

    async def test_leaves_an_ambiguous_file_for_the_operator(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migrations = []
        for _ in range(2):
            migration = await _create_migration(
                save_fixture,
                organization,
                step=MerchantMigrationStep.copy_cards,
                steps=_advance_to("stripe_copy"),
            )
            migrations.append(migration)
        await imported_customer(
            save_fixture, migrations[0], organization, source_id="cus_1"
        )

        preview = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            files=_mapping_files(("mapping.csv", b"cus_1,,cus_1,\n")),
            headers={"HX-Request": "true"},
        )
        applied = await _import_in_background(
            mocker, backoffice_client, ("mapping.csv", b"cus_1,,cus_1,\n")
        )

        assert "Several migrations match" in preview.text
        assert '<option value="" selected' in preview.text
        assert "Not imported, no migration chosen: mapping.csv" in applied.text
        for migration in migrations:
            await _reload(session, migration)
            step = next(
                step
                for step in migration.pan_transfer_steps
                if step.key == "stripe_copy"
            )
            assert step.status != PanStepStatus.completed

    async def test_imports_a_file_for_a_migration_still_before_its_copy(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )
        await imported_customer(
            save_fixture, migration, organization, source_id="cus_1"
        )
        migration_id = migration.id
        session.expunge_all()

        response = await _import_in_background(
            mocker,
            backoffice_client,
            ("payment_methods_migreq_1UiRJmDG1jUQrXw.csv", b"cus_1,,cus_1,\n"),
        )

        assert response.status_code == 200
        assert "Imported for" in response.text
        reloaded = await MerchantMigrationRepository.from_session(session).get_by_id(
            migration_id
        )
        assert reloaded is not None
        steps = {step.key: step for step in reloaded.pan_transfer_steps}
        assert steps["start_copy"].status == PanStepStatus.completed
        assert steps["start_copy"].inputs == {
            "stripe_migration_request_id": "migreq_1UiRJmDG1jUQrXw"
        }
        assert steps["authorize_copy"].status == PanStepStatus.completed
        assert steps["stripe_copy"].status == PanStepStatus.completed
        current = pan_transfer.current(reloaded.pan_transfer_steps)
        assert current is not None
        assert current.key == "verify_cards"

    async def test_proposes_the_migration_whose_request_id_does_not_conflict(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        other_copy = _advance_to("stripe_copy")
        for step in other_copy:
            if step.key == "start_copy":
                step.inputs = {"stripe_migration_request_id": "migreq_1AAAAAAAAAAAAA"}
        conflicting = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=other_copy,
        )
        waiting = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("start_copy"),
        )
        await imported_customer(
            save_fixture, conflicting, organization, source_id="cus_1"
        )

        response = await backoffice_client.post(
            "/merchant-migrations/card-mappings",
            files=_mapping_files(
                ("payment_methods_migreq_1UiRJmDG1jUQrXw.csv", b"cus_1,,cus_1,\n")
            ),
            headers={"HX-Request": "true"},
        )

        assert f'value="{waiting.id}" selected' in response.text
        assert f'value="{conflicting.id}" selected' not in response.text
        assert "a different request ID is saved" in response.text


@pytest.mark.anyio
class TestAnnotateStep:
    async def test_saves_the_note_and_the_expected_date(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=_advance_to("stripe_copy"),
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/annotate",
            {
                "note": "Stripe is on it.",
                "expected_at": "2026-09-01",
                "in_progress": "on",
            },
        )

        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.note == "Stripe is on it."
        assert step.expected_at is not None
        assert step.expected_at.date().isoformat() == "2026-09-01"
        assert step.status == PanStepStatus.in_progress

    async def test_an_empty_note_clears_the_previous_one(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        steps = pan_transfer.annotate(
            _advance_to("stripe_copy"), "stripe_copy", note="Stale note"
        )
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=steps,
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/annotate",
            {"note": "", "expected_at": ""},
        )

        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.note is None

    async def test_clearing_the_date_drops_the_eta(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        steps = pan_transfer.annotate(
            _advance_to("stripe_copy"),
            "stripe_copy",
            expected_at=utc_now() + timedelta(days=3),
        )
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=steps,
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/annotate",
            {"note": "Stripe can't give a date.", "expected_at": ""},
        )

        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.expected_at is None

    async def test_marking_an_already_running_step_in_progress_is_a_no_op(
        self,
        session: AsyncSession,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        steps = pan_transfer.annotate(
            _advance_to("stripe_copy"), "stripe_copy", in_progress=True
        )
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=steps,
        )

        await _post_action(
            backoffice_client,
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/annotate",
            {"note": "Still waiting", "in_progress": "on"},
        )

        await _reload(session, migration)
        step = next(
            step for step in migration.pan_transfer_steps if step.key == "stripe_copy"
        )
        assert step.status == PanStepStatus.in_progress
        assert step.note == "Still waiting"

    async def test_prefills_the_form_from_the_stored_step(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        steps = pan_transfer.annotate(
            _advance_to("stripe_copy"), "stripe_copy", note="Chasing Stripe"
        )
        migration = await _create_migration(
            save_fixture,
            organization,
            step=MerchantMigrationStep.copy_cards,
            steps=steps,
        )

        response = await backoffice_client.get(
            f"/merchant-migrations/{migration.id}/steps/stripe_copy/annotate"
        )

        assert response.status_code == 200
        assert "Chasing Stripe" in response.text
