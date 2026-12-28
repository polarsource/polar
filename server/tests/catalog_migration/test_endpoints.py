import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject, is_organization
from polar.auth.scope import Scope
from polar.enums import SubscriptionProrationBehavior, SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.models import (
    Catalog,
    CatalogMigration,
    Customer,
    CustomerMeter,
    Organization,
    ReducerBucket,
    SubscriptionUpdate,
    User,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.reducer import ReducerKind
from polar.models.subscription import SubscriptionStatus
from polar.postgres import AsyncSession
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE, get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_customer,
    create_meter,
    create_product,
    create_subscription,
)

WRITERS = (
    AuthSubjectFixture(subject="user", scopes={Scope.subscriptions_write}),
    AuthSubjectFixture(subject="organization", scopes={Scope.subscriptions_write}),
)


def _body(
    organization: Organization, auth_subject: AuthSubject[User | Organization]
) -> dict[str, str]:
    if is_organization(auth_subject):
        return {}
    return {"organization_id": str(organization.id)}


@pytest.fixture
async def live_catalog(
    save_fixture: SaveFixture, organization: Organization
) -> Catalog:
    catalog = Catalog(
        organization=organization,
        version_hash="b" * 64,
        status=CatalogStatus.live,
        published_at=utc_now(),
    )
    await save_fixture(catalog)
    return catalog


@pytest.fixture
async def subscription_on_archived_version(
    save_fixture: SaveFixture, organization: Organization, customer: Customer
) -> None:
    archived = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        external_id="pro",
        is_current=False,
    )
    await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=SubscriptionRecurringInterval.month,
        external_id="pro",
    )
    await create_active_subscription(save_fixture, product=archived, customer=customer)


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "user_organization", "live_catalog")
class TestCreate:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/catalogs/migrations/", json={})

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="user", scopes={Scope.products_write}))
    async def test_without_subscriptions_write(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/catalogs/migrations/", json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 403

    @pytest.mark.auth(*WRITERS)
    async def test_config_as_code_disabled(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "config_as_code_enabled": False,
        }
        await save_fixture(organization)

        response = await client.post(
            "/v1/catalogs/migrations/", json=_body(organization, auth_subject)
        )

        assert response.status_code == 403

    @pytest.mark.auth(*WRITERS)
    async def test_no_live_catalog(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        live_catalog.status = CatalogStatus.archived
        await save_fixture(live_catalog)

        for dry_run in (True, False):
            response = await client.post(
                "/v1/catalogs/migrations/",
                json={**_body(organization, auth_subject), "dry_run": dry_run},
            )

            assert response.status_code == 409

    @pytest.mark.auth(*WRITERS)
    @pytest.mark.usefixtures("subscription_on_archived_version")
    async def test_dry_run(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        organization: Organization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        enqueue_job = mocker.patch("polar.catalog_migration.service.enqueue_job")

        response = await client.post(
            "/v1/catalogs/migrations/",
            json={**_body(organization, auth_subject), "dry_run": True},
        )

        assert response.status_code == 200
        assert response.json() == {
            "dry_run": True,
            "subscriptions_count": 1,
            "scheduled_subscriptions_count": 0,
            "canceling_subscriptions_count": 0,
            "changing_subscriptions_count": 0,
            "past_due_subscriptions_count": 0,
            "paused_subscriptions_count": 0,
            "customers_count": 0,
        }
        enqueue_job.assert_not_called()

    @pytest.mark.auth(*WRITERS)
    async def test_dry_run_left_alone(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            is_current=False,
        )
        live = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        other = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="team",
        )
        await create_active_subscription(
            save_fixture, product=archived, customer=customer, cancel_at_period_end=True
        )
        for product in (live, live, other):
            subscription = await create_active_subscription(
                save_fixture, product=archived, customer=customer
            )
            await save_fixture(
                SubscriptionUpdate(
                    subscription=subscription,
                    product=product,
                    applies_at=subscription.current_period_end,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                )
            )

        response = await client.post(
            "/v1/catalogs/migrations/",
            json={**_body(organization, auth_subject), "dry_run": True},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["subscriptions_count"] == 0
        assert json["scheduled_subscriptions_count"] == 2
        assert json["canceling_subscriptions_count"] == 1
        assert json["changing_subscriptions_count"] == 1

    @pytest.mark.auth(*WRITERS)
    @pytest.mark.usefixtures("subscription_on_archived_version")
    async def test_dry_run_other_customers(
        self,
        client: AsyncClient,
        organization: Organization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        response = await client.post(
            "/v1/catalogs/migrations/",
            json={
                **_body(organization, auth_subject),
                "dry_run": True,
                "customer_ids": [str(uuid.uuid4())],
            },
        )

        assert response.status_code == 200
        assert response.json()["subscriptions_count"] == 0

    @pytest.mark.auth(*WRITERS)
    async def test_start(
        self,
        client: AsyncClient,
        mocker: MockerFixture,
        organization: Organization,
        live_catalog: Catalog,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        enqueue_job = mocker.patch("polar.catalog_migration.service.enqueue_job")

        response = await client.post(
            "/v1/catalogs/migrations/", json=_body(organization, auth_subject)
        )

        assert response.status_code == 201
        json = response.json()
        assert json["organization_id"] == str(organization.id)
        assert json["catalog_id"] == str(live_catalog.id)
        assert json["status"] == "running"
        assert json["customer_ids"] is None
        enqueue_job.assert_called_once_with(
            "catalog_migration.run", migration_id=uuid.UUID(json["id"])
        )

        for dry_run in (True, False):
            response = await client.post(
                "/v1/catalogs/migrations/",
                json={**_body(organization, auth_subject), "dry_run": dry_run},
            )
            assert response.status_code == 409


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "live_catalog")
class TestOutdated:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user", scopes={Scope.catalogs_read}),
        AuthSubjectFixture(subject="organization", scopes={Scope.catalogs_read}),
    )
    @pytest.mark.usefixtures("user_organization", "subscription_on_archived_version")
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        response = await client.get(
            "/v1/catalogs/outdated", params=_body(organization, auth_subject)
        )

        assert response.status_code == 200
        json = response.json()
        assert {key: value for key, value in json.items() if key != "items"} == {
            "subscriptions_count": 1,
            "scheduled_subscriptions_count": 0,
            "canceling_subscriptions_count": 0,
            "changing_subscriptions_count": 0,
            "past_due_subscriptions_count": 0,
            "paused_subscriptions_count": 0,
            "customers_count": 0,
        }
        [item] = json["items"]
        assert item["resource"] == "product"
        assert item["external_id"] == "pro"
        assert item["subscriptions_count"] == 1
        assert item["customers_count"] == 0

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization", "subscription_on_archived_version")
    async def test_row_per_product(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Basic",
            external_id="basic",
            is_current=False,
        )
        live = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Basic",
            external_id="basic",
        )
        for cancel_at_period_end in (False, True):
            await create_active_subscription(
                save_fixture,
                product=archived,
                customer=customer,
                cancel_at_period_end=cancel_at_period_end,
            )

        response = await client.get(
            "/v1/catalogs/outdated", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["subscriptions_count"] == 2
        assert json["canceling_subscriptions_count"] == 1
        basic, pro = json["items"]
        assert basic["external_id"] == "basic"
        assert basic["live_item_id"] == str(live.id)
        assert basic["subscriptions_count"] == 1
        assert basic["canceling_subscriptions_count"] == 1
        assert pro["external_id"] == "pro"
        assert pro["subscriptions_count"] == 1
        assert pro["canceling_subscriptions_count"] == 0

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization")
    async def test_not_migrating(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        archived, live, removed = [
            await create_product(
                save_fixture,
                organization=organization,
                recurring_interval=SubscriptionRecurringInterval.month,
                external_id=external_id,
                is_current=is_current,
            )
            for external_id, is_current in (
                ("pro", False),
                ("pro", True),
                ("legacy", False),
            )
        ]
        subscriptions = {
            (product.id, status): await create_subscription(
                save_fixture, product=product, customer=customer, status=status
            )
            for product in (archived, live, removed)
            for status in (
                SubscriptionStatus.past_due,
                SubscriptionStatus.paused,
                SubscriptionStatus.canceled,
            )
        }

        response = await client.get(
            "/v1/catalogs/outdated", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["subscriptions_count"] == 0
        assert json["past_due_subscriptions_count"] == 1
        assert json["paused_subscriptions_count"] == 1
        [item] = json["items"]
        assert item["external_id"] == "pro"
        assert item["past_due_subscriptions_count"] == 1
        assert item["paused_subscriptions_count"] == 1

        for outcome, expected in (
            ("past_due", {(archived.id, SubscriptionStatus.past_due)}),
            ("paused", {(archived.id, SubscriptionStatus.paused)}),
            ("switch_at_renewal", set()),
        ):
            response = await client.get(
                "/v1/catalogs/outdated/subscriptions",
                params={"organization_id": str(organization.id), "outcome": outcome},
            )
            assert {item["id"] for item in response.json()["items"]} == {
                str(subscriptions[key].id) for key in expected
            }

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization", "subscription_on_archived_version")
    async def test_migration_running(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
    ) -> None:
        await save_fixture(
            CatalogMigration(organization=organization, catalog=live_catalog)
        )

        response = await client.get(
            "/v1/catalogs/outdated", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        assert response.json()["subscriptions_count"] == 1

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization")
    async def test_customers_with_credits_to_move(
        self,
        session: AsyncSession,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        retired = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
            is_current=False,
        )
        await reducer_service.sync_meter(session, retired)
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(retired.id, ReducerKind.credit)
        assert credit_reducer is not None
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
        )
        with_credits, moved, subscribed, granted = [
            await create_customer(
                save_fixture, organization=organization, email=f"{name}@example.com"
            )
            for name in ("credits", "moved", "subscribed", "granted")
        ]
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(retired, Decimal(1), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=subscribed
        )
        credits_benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(retired.id), "units": 100, "rollover": False},
        )
        granted_subscription = await create_active_subscription(
            save_fixture,
            product=await create_product(
                save_fixture,
                organization=organization,
                recurring_interval=SubscriptionRecurringInterval.month,
            ),
            customer=granted,
        )
        await create_benefit_grant(
            save_fixture,
            granted,
            credits_benefit,
            granted=True,
            subscription=granted_subscription,
        )
        bucket_start = get_reducer_bucket_start(utc_now() - timedelta(hours=2))
        bucket_end = bucket_start + REDUCER_BUCKET_SIZE
        for customer, balance in (
            (with_credits, 300),
            (moved, 0),
            (subscribed, 100),
            (granted, 100),
        ):
            await save_fixture(CustomerMeter(customer=customer, meter=retired))
            if balance > 0:
                await save_fixture(
                    ReducerBucket(
                        organization=organization,
                        reducer=credit_reducer,
                        customer=customer,
                        bucket_start=bucket_start,
                        bucket_end=bucket_end,
                        count=1,
                        sum=Decimal(balance),
                        min=Decimal(balance),
                        max=Decimal(balance),
                    )
                )

        response = await client.get(
            "/v1/catalogs/outdated",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["customers_count"] == 1
        [item] = [item for item in json["items"] if item["resource"] == "meter"]
        assert item["external_id"] == "tokens"
        assert item["customers_count"] == 1
        assert item["subscriptions_count"] == 0

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/catalogs/outdated",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 422


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "live_catalog")
class TestOutdatedSubscriptions:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user", scopes={Scope.catalogs_read}),
        AuthSubjectFixture(subject="organization", scopes={Scope.catalogs_read}),
    )
    @pytest.mark.usefixtures("user_organization", "subscription_on_archived_version")
    async def test_valid(
        self,
        client: AsyncClient,
        organization: Organization,
        customer: Customer,
        auth_subject: AuthSubject[User | Organization],
    ) -> None:
        response = await client.get(
            "/v1/catalogs/outdated/subscriptions",
            params=_body(organization, auth_subject),
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"] == {"total_count": 1, "max_page": 1}
        [item] = json["items"]
        assert item["customer"]["id"] == str(customer.id)

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization", "subscription_on_archived_version")
    async def test_by_outcome(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="basic",
            is_current=False,
        )
        live = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="basic",
        )
        other = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="team",
        )
        canceling = await create_active_subscription(
            save_fixture, product=archived, customer=customer, cancel_at_period_end=True
        )
        updated: dict[uuid.UUID, list[str]] = {}
        for product in (live, live, other):
            subscription = await create_active_subscription(
                save_fixture, product=archived, customer=customer
            )
            await save_fixture(
                SubscriptionUpdate(
                    subscription=subscription,
                    product=product,
                    applies_at=subscription.current_period_end,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                )
            )
            updated.setdefault(product.id, []).append(str(subscription.id))

        async def list_ids(*outcomes: str) -> list[str]:
            response = await client.get(
                "/v1/catalogs/outdated/subscriptions",
                params={"organization_id": str(organization.id), "outcome": outcomes},
            )
            assert response.status_code == 200
            return sorted(item["id"] for item in response.json()["items"])

        assert await list_ids("canceling") == [str(canceling.id)]
        assert await list_ids("already_switching") == sorted(updated[live.id])
        assert await list_ids("changing") == updated[other.id]
        assert await list_ids("canceling", "changing") == sorted(
            [str(canceling.id), *updated[other.id]]
        )
        assert len(await list_ids("switch_at_renewal")) == 1
        assert len(await list_ids()) == 5

        response = await client.get(
            "/v1/catalogs/outdated/subscriptions",
            params={
                "organization_id": str(organization.id),
                "outcome": "already_switching",
                "limit": 1,
                "page": 2,
            },
        )
        json = response.json()
        assert len(json["items"]) == 1
        assert json["pagination"] == {"total_count": 2, "max_page": 2}

    @pytest.mark.auth
    async def test_not_member(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/catalogs/outdated/subscriptions",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 422


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled")
class TestList:
    @pytest.mark.auth
    async def test_not_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
    ) -> None:
        await save_fixture(
            CatalogMigration(organization=organization, catalog=live_catalog)
        )

        response = await client.get("/v1/catalogs/migrations/")

        assert response.status_code == 200
        assert response.json()["items"] == []

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization")
    async def test_newest_first(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
    ) -> None:
        completed = CatalogMigration(
            organization=organization,
            catalog=live_catalog,
            created_at=utc_now() - timedelta(days=1),
            completed_at=utc_now(),
        )
        await save_fixture(completed)
        running = CatalogMigration(organization=organization, catalog=live_catalog)
        await save_fixture(running)

        response = await client.get(
            "/v1/catalogs/migrations/",
            params={"organization_id": str(organization.id)},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 2
        assert [item["id"] for item in json["items"]] == [
            str(running.id),
            str(completed.id),
        ]
        assert [item["status"] for item in json["items"]] == ["running", "completed"]

        response = await client.get(
            "/v1/catalogs/migrations/", params={"organization_id": str(uuid.uuid4())}
        )

        assert response.json()["items"] == []


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled")
class TestGet:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/catalogs/migrations/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_member(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
    ) -> None:
        migration = CatalogMigration(organization=organization, catalog=live_catalog)
        await save_fixture(migration)

        response = await client.get(f"/v1/catalogs/migrations/{migration.id}")

        assert response.status_code == 404

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization")
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        live_catalog: Catalog,
    ) -> None:
        migration = CatalogMigration(
            organization=organization,
            catalog=live_catalog,
            subscriptions_count=3,
            customers_count=1,
            completed_at=utc_now(),
        )
        await save_fixture(migration)

        response = await client.get(f"/v1/catalogs/migrations/{migration.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["status"] == "completed"
        assert json["subscriptions_count"] == 3
        assert json["customers_count"] == 1

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization")
    async def test_switch_counts(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
        live_catalog: Catalog,
    ) -> None:
        migration = CatalogMigration(organization=organization, catalog=live_catalog)
        await save_fixture(migration)
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            is_current=False,
        )
        live = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )

        async def schedule(
            *, applied: bool = False, deleted: bool = False, canceling: bool = False
        ) -> None:
            subscription = await create_active_subscription(
                save_fixture,
                product=archived,
                customer=customer,
                cancel_at_period_end=canceling,
            )
            await save_fixture(
                SubscriptionUpdate(
                    subscription=subscription,
                    product=live,
                    applies_at=subscription.current_period_end,
                    proration_behavior=SubscriptionProrationBehavior.next_period,
                    catalog_migration_id=migration.id,
                    applied_at=utc_now() if applied else None,
                    deleted_at=utc_now() if deleted else None,
                )
            )

        await schedule()
        await schedule()
        await schedule(applied=True)
        await schedule(deleted=True)
        await schedule(canceling=True)

        response = await client.get(f"/v1/catalogs/migrations/{migration.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["switched_subscriptions_count"] == 1
        assert json["pending_subscriptions_count"] == 2
