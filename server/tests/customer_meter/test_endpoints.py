import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.customer_meter.repository import CustomerMeterRepository
from polar.enums import SubscriptionRecurringInterval
from polar.event.system import SystemEvent
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    AggregationFunction,
    LastAggregation,
    PropertyAggregation,
    UniqueAggregation,
)
from polar.models import (
    Customer,
    CustomerMeter,
    Event,
    Meter,
    Organization,
    ReducerBucket,
    User,
    UserOrganization,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE, get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from polar.version import V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_customer,
    create_event,
    create_meter,
    create_product,
)


@pytest.fixture
async def customer_meter_organization_second(
    save_fixture: SaveFixture,
    organization_second: Organization,
    customer_organization_second: Customer,
) -> CustomerMeter:
    meter = await create_meter(
        save_fixture,
        id=uuid.uuid4(),
        organization=organization_second,
    )
    customer_meter = CustomerMeter(
        customer=customer_organization_second,
        meter=meter,
        consumed_units=Decimal(0),
        credited_units=0,
        balance=Decimal(0),
    )
    await save_fixture(customer_meter)
    return customer_meter


@pytest.fixture
async def customer_meters_with_external_ids(
    save_fixture: SaveFixture, organization: Organization, customer: Customer
) -> tuple[CustomerMeter, CustomerMeter]:
    customer_meters: list[CustomerMeter] = []
    for external_id in ("tool_call", "tokens"):
        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            external_id=external_id,
        )
        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            consumed_units=Decimal(0),
            credited_units=0,
            balance=Decimal(0),
        )
        await save_fixture(customer_meter)
        customer_meters.append(customer_meter)
    return customer_meters[0], customer_meters[1]


@pytest.fixture
async def credited_previous_meter_version(
    save_fixture: SaveFixture, organization: Organization, customer: Customer
) -> tuple[Meter, Meter]:
    """A meter's previous version, which credited the customer, and its live
    version."""
    customer.external_id = "usr_1337"
    await save_fixture(customer)
    previous = await create_meter(
        save_fixture,
        id=uuid.uuid4(),
        organization=organization,
        external_id="tokens",
        is_current=False,
    )
    live = await create_meter(
        save_fixture, id=uuid.uuid4(), organization=organization, external_id="tokens"
    )
    for meter in (previous, live):
        await save_fixture(CustomerMeter(customer=customer, meter=meter))
    await create_event(
        save_fixture,
        organization=organization,
        customer=customer,
        source=EventSource.system,
        name=SystemEvent.meter_credited,
        metadata={"meter_id": str(previous.id), "units": 500, "rollover": True},
    )
    return previous, live


@pytest.mark.anyio
class TestListCustomerMeters:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/customer-meters/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_does_not_see_other_organization_customer_meters(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_meter_organization_second: CustomerMeter,
    ) -> None:
        response = await client.get("/v1/customer-meters/")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_meter_id_2027_01(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_meters_with_external_ids: tuple[CustomerMeter, CustomerMeter],
    ) -> None:
        tool_call, _ = customer_meters_with_external_ids

        response = await client.get(
            "/v1/customer-meters/", params={"external_meter_id": "tool_call"}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(tool_call.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_lists_every_meter_version(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
    ) -> None:
        for is_current in (False, True):
            meter = await create_meter(
                save_fixture,
                id=uuid.uuid4(),
                organization=organization,
                external_id="tool_call",
                is_current=is_current,
            )
            await save_fixture(
                CustomerMeter(
                    customer=customer,
                    meter=meter,
                    consumed_units=Decimal(0),
                    credited_units=0,
                    balance=Decimal(0),
                )
            )

        response = await client.get(
            "/v1/customer-meters/", params={"external_meter_id": "tool_call"}
        )

        assert response.status_code == 200
        assert sorted(
            item["meter"]["is_current"] for item in response.json()["items"]
        ) == [False, True]

    @pytest.mark.auth
    async def test_sorts_by_reducer_units_ignoring_stored_columns(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await reducer_service.sync_meter(session, meter)
        usage_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.usage)
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        assert usage_reducer is not None
        assert credit_reducer is not None

        bucket_start = get_reducer_bucket_start(utc_now() - timedelta(hours=2))
        bucket_end = bucket_start + REDUCER_BUCKET_SIZE

        c_low = await create_customer(
            save_fixture, organization=organization, email="low@example.com"
        )
        c_mid = await create_customer(
            save_fixture,
            organization=organization,
            email="mid@example.com",
            external_id="ext_mid",
        )
        c_high = await create_customer(
            save_fixture, organization=organization, email="high@example.com"
        )

        # Stored columns intentionally contradict reducer totals so sorting must
        # come from reset-aware reducer buckets, not customer_meters columns.
        for customer_obj, stored_consumed, stored_credited in [
            (c_low, Decimal(999), Decimal(0)),
            (c_mid, Decimal(500), Decimal(500)),
            (c_high, Decimal(1), Decimal(999)),
        ]:
            await save_fixture(
                CustomerMeter(
                    customer=customer_obj,
                    meter=meter,
                    consumed_units=stored_consumed,
                    credited_units=stored_credited,
                    balance=stored_credited - stored_consumed,
                )
            )

        # Reset c_low at bucket_start so the older pre-reset bucket (1000) is excluded,
        # while a sealed post-reset bucket on c_high (50) is included.
        await create_event(
            save_fixture,
            organization=organization,
            customer=c_low,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=bucket_start,
            metadata={"meter_id": str(meter.id)},
        )

        # Current-window usage: c_low=10, c_mid=30 (by external_id), c_high=50 (sealed)
        for bucket_customer, ext, amount, start, sealed in [
            (c_low, None, Decimal(10), bucket_start, None),
            (
                c_low,
                None,
                Decimal(1000),
                bucket_start - REDUCER_BUCKET_SIZE,
                None,
            ),
            (None, "ext_mid", Decimal(30), bucket_start, None),
            (c_high, None, Decimal(50), bucket_start, bucket_end),
        ]:
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=usage_reducer,
                    customer=bucket_customer,
                    external_customer_id=ext,
                    bucket_start=start,
                    bucket_end=start + REDUCER_BUCKET_SIZE,
                    count=1,
                    sum=amount,
                    min=amount,
                    max=amount,
                    sealed_at=sealed,
                )
            )

        # Current-window credits: c_low=100 (bal +90), c_mid=40 (bal +10), c_high=20 (bal -30)
        # Plus a pre-reset credit bucket on c_low=500 that must be excluded.
        for customer_obj, amount, start, sealed in [
            (c_low, Decimal(100), bucket_start, bucket_end),
            (c_low, Decimal(500), bucket_start - REDUCER_BUCKET_SIZE, None),
            (c_mid, Decimal(40), bucket_start, None),
            (c_high, Decimal(20), bucket_start, None),
        ]:
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=credit_reducer,
                    customer=customer_obj,
                    bucket_start=start,
                    bucket_end=start + REDUCER_BUCKET_SIZE,
                    count=1,
                    sum=amount,
                    min=amount,
                    max=amount,
                    sealed_at=sealed,
                )
            )

        consumed_desc = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(meter.id), "sorting": "-consumed_units"},
        )
        assert consumed_desc.status_code == 200
        assert [i["customer_id"] for i in consumed_desc.json()["items"]] == [
            str(c_high.id),
            str(c_mid.id),
            str(c_low.id),
        ]

        credited_desc = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(meter.id), "sorting": "-credited_units"},
        )
        assert credited_desc.status_code == 200
        assert [i["customer_id"] for i in credited_desc.json()["items"]] == [
            str(c_low.id),
            str(c_mid.id),
            str(c_high.id),
        ]

        balance_asc = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(meter.id), "sorting": "balance"},
        )
        assert balance_asc.status_code == 200
        assert [i["customer_id"] for i in balance_asc.json()["items"]] == [
            str(c_high.id),
            str(c_mid.id),
            str(c_low.id),
        ]

    @pytest.mark.auth
    async def test_sorts_unique_and_last_meters_by_consumed_units(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        bucket_start = get_reducer_bucket_start(utc_now() - timedelta(hours=2))
        bucket_end = bucket_start + REDUCER_BUCKET_SIZE
        c1 = await create_customer(
            save_fixture, organization=organization, email="u1@example.com"
        )
        c2 = await create_customer(
            save_fixture, organization=organization, email="u2@example.com"
        )

        unique_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        await reducer_service.sync_meter(session, unique_meter)
        unique_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(unique_meter.id, ReducerKind.usage)
        assert unique_reducer is not None
        h1, h2 = uuid.uuid4(), uuid.uuid4()
        for customer_obj, hashes in [(c1, [h1]), (c2, [h1, h2])]:
            await save_fixture(CustomerMeter(customer=customer_obj, meter=unique_meter))
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=unique_reducer,
                    customer=customer_obj,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                )
            )

        unique_res = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(unique_meter.id), "sorting": "-consumed_units"},
        )
        assert unique_res.status_code == 200
        assert [i["customer_id"] for i in unique_res.json()["items"]] == [
            str(c2.id),
            str(c1.id),
        ]

        last_meter = await create_meter(
            save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        await reducer_service.sync_meter(session, last_meter)
        last_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(last_meter.id, ReducerKind.usage)
        assert last_reducer is not None
        for customer_obj, last_val in [(c1, 25), (c2, 5)]:
            await save_fixture(CustomerMeter(customer=customer_obj, meter=last_meter))
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=last_reducer,
                    customer=customer_obj,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=Decimal(0),
                    last=last_val,
                    last_at=bucket_start,
                )
            )

        last_res = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(last_meter.id), "sorting": "-consumed_units"},
        )
        assert last_res.status_code == 200
        assert [i["customer_id"] for i in last_res.json()["items"]] == [
            str(c1.id),
            str(c2.id),
        ]

    @pytest.mark.auth
    async def test_default_modified_at_sort_coalesces_null_modified_at(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        meter: Meter,
    ) -> None:
        now = utc_now()
        c_old_null = await create_customer(
            save_fixture, organization=organization, email="old@example.com"
        )
        c_recent_modified = await create_customer(
            save_fixture, organization=organization, email="recent@example.com"
        )
        await save_fixture(
            CustomerMeter(
                customer=c_old_null,
                meter=meter,
                created_at=now - timedelta(hours=2),
                modified_at=None,
            )
        )
        await save_fixture(
            CustomerMeter(
                customer=c_recent_modified,
                meter=meter,
                created_at=now - timedelta(hours=3),
                modified_at=now - timedelta(minutes=5),
            )
        )

        response = await client.get(
            "/v1/customer-meters/",
            params={"meter_id": str(meter.id)},
        )
        assert response.status_code == 200
        assert [i["customer_id"] for i in response.json()["items"]] == [
            str(c_recent_modified.id),
            str(c_old_null.id),
        ]


@pytest.mark.anyio
class TestGetCustomerMeter:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/customer-meters/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_customer_meter(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer_meter_organization_second: CustomerMeter,
    ) -> None:
        response = await client.get(
            f"/v1/customer-meters/{customer_meter_organization_second.id}"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestCreditCustomerMeter:
    @pytest.mark.api_version(V2027_01)
    async def test_anonymous_2027_01(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(uuid.uuid4()),
                "meter_id": str(uuid.uuid4()),
                "units": 100,
            },
        )

        assert response.status_code == 401

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_meter_from_other_accessible_organization(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        user_organization: UserOrganization,
        organization_second: Organization,
        customer: Customer,
        customer_meter_organization_second: CustomerMeter,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(customer_meter_organization_second.meter_id),
                "units": 100,
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "meter_id"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        await session.flush()

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 100,
                "rollover": True,
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["source"] == "system"
        assert json["name"] == SystemEvent.meter_credited
        assert json["customer_id"] == str(customer.id)
        assert json["customer"]["id"] == str(customer.id)
        assert json["metadata"] == {
            "meter_id": str(meter.id),
            "units": 100,
            "rollover": True,
            "reason": "manual",
        }

        repository = CustomerMeterRepository.from_session(session)
        customer_meter = await repository.get_by_customer_and_meter(
            customer.id, meter.id
        )
        assert customer_meter is not None

        list_response = await client.get(
            "/v1/customer-meters/",
            params={"customer_id": str(customer.id), "meter_id": str(meter.id)},
        )
        assert list_response.status_code == 200
        assert list_response.json()["items"][0]["balance"] == 100

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_credits_existing_customer_meter(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        customer_meter = CustomerMeter(customer=customer, meter=meter)
        await save_fixture(customer_meter)
        enqueue_job_mock = mocker.patch("polar.customer_meter.service.enqueue_job")

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 100,
            },
        )

        assert response.status_code == 201
        enqueue_job_mock.assert_called_once_with("customer.state_changed", customer.id)

        list_response = await client.get(
            "/v1/customer-meters/",
            params={"customer_id": str(customer.id), "meter_id": str(meter.id)},
        )
        assert list_response.status_code == 200
        assert list_response.json()["items"][0]["id"] == str(customer_meter.id)
        assert list_response.json()["items"][0]["balance"] == 100

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    @pytest.mark.parametrize(
        "fields",
        [
            {"customer_id", "external_customer_id", "meter_id"},
            {"customer_id", "meter_id", "external_meter_id"},
        ],
    )
    async def test_polar_and_external_ids(
        self,
        fields: set[str],
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        body = {
            "customer_id": str(customer.id),
            "external_customer_id": "usr_1337",
            "meter_id": str(meter.id),
            "external_meter_id": "tool_call",
        }

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "units": 100,
                **{key: value for key, value in body.items() if key in fields},
            },
        )

        assert response.status_code == 422
        assert {
            error["loc"][-1]
            for error in response.json()["detail"]
            if error["type"] == "extra_forbidden"
        } == fields - {"external_customer_id", "external_meter_id"}

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_valid_external_ids(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        customer_meters_with_external_ids: tuple[CustomerMeter, CustomerMeter],
    ) -> None:
        customer.external_id = "usr_1337"
        await save_fixture(customer)
        tool_call_customer_meter, _ = customer_meters_with_external_ids

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "external_customer_id": "usr_1337",
                "external_meter_id": "tool_call",
                "units": 100,
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert json["customer_id"] == str(customer.id)
        assert json["metadata"]["meter_id"] == str(tool_call_customer_meter.meter_id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_credits_the_previous_meter_version_until_moved(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        credited_previous_meter_version: tuple[Meter, Meter],
    ) -> None:
        previous, _ = credited_previous_meter_version

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "external_customer_id": "usr_1337",
                "external_meter_id": "tokens",
                "units": 100,
            },
        )

        assert response.status_code == 201
        assert response.json()["metadata"]["meter_id"] == str(previous.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_credits_the_live_meter_version_once_moved(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        credited_previous_meter_version: tuple[Meter, Meter],
    ) -> None:
        previous, live = credited_previous_meter_version
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            metadata={"meter_id": str(previous.id), "to_meter_id": str(live.id)},
        )

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "external_customer_id": "usr_1337",
                "external_meter_id": "tokens",
                "units": 100,
            },
        )

        assert response.status_code == 201
        assert response.json()["metadata"]["meter_id"] == str(live.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_credits_the_live_meter_version_when_previous_is_archived(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        credited_previous_meter_version: tuple[Meter, Meter],
    ) -> None:
        previous, live = credited_previous_meter_version
        previous.archived_at = utc_now()
        await save_fixture(previous)

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "external_customer_id": "usr_1337",
                "external_meter_id": "tokens",
                "units": 100,
            },
        )

        assert response.status_code == 201
        assert response.json()["metadata"]["meter_id"] == str(live.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_credits_the_meter_version_a_subscription_bills(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        credited_previous_meter_version: tuple[Meter, Meter],
    ) -> None:
        _, live = credited_previous_meter_version
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(live, Decimal(100), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "external_customer_id": "usr_1337",
                "external_meter_id": "tokens",
                "units": 100,
            },
        )

        assert response.status_code == 201
        assert response.json()["metadata"]["meter_id"] == str(live.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_meter_id_of_another_version(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        credited_previous_meter_version: tuple[Meter, Meter],
    ) -> None:
        previous, live = credited_previous_meter_version

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(live.id),
                "units": 100,
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "meter_id"]
        assert str(previous.id) in error["msg"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_replay(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        payload = {
            "customer_id": str(customer.id),
            "meter_id": str(meter.id),
            "units": 100,
            "external_id": "credit_1",
        }

        first = await client.post("/v1/customer-meters/credits", json=payload)
        second = await client.post("/v1/customer-meters/credits", json=payload)

        assert first.status_code == 201
        assert second.status_code == 201
        assert second.json()["id"] == first.json()["id"]

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_conflict(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        payload = {
            "customer_id": str(customer.id),
            "meter_id": str(meter.id),
            "units": 100,
            "external_id": "credit_1",
        }

        first = await client.post("/v1/customer-meters/credits", json=payload)
        second = await client.post(
            "/v1/customer-meters/credits", json={**payload, "units": 200}
        )

        assert first.status_code == 201
        assert second.status_code == 409
        assert second.json()["error"] == "CustomerMeterCreditExternalIDConflict"

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_used_by_user_event(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            name=SystemEvent.meter_credited,
            external_id="credit_1",
            metadata={"meter_id": str(meter.id), "units": 100, "rollover": False},
        )

        response = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 100,
                "external_id": "credit_1",
            },
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CustomerMeterCreditExternalIDConflict"


class TestReverseCustomerMeterCredit:
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_reverses_unused_units(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        # Backdated so the stored balance isn't refreshed by the usage below.
        four_hours_ago = utc_now() - timedelta(hours=4)
        credit = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=four_hours_ago,
            ingested_at=four_hours_ago,
            metadata={
                "meter_id": str(meter.id),
                "units": 5,
                "rollover": False,
                "reason": "manual",
            },
        )
        await reducer_service.handle_system_event(session, credit)
        await save_fixture(
            CustomerMeter(
                customer=customer,
                meter=meter,
                activated_at=four_hours_ago,
                credited_units=5,
                balance=Decimal(5),
                last_balanced_event=credit,
            )
        )
        credit_id = credit.id
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                parent_id=parent_id,
                timestamp=four_hours_ago + timedelta(minutes=1),
                ingested_at=four_hours_ago + timedelta(minutes=1),
            )
            for parent_id in (credit_id, None, None)
        ]
        await reducer_service.rollup(session, redis, organization.id, events)

        response = await client.post(f"/v1/customer-meters/credits/{credit_id}/reverse")

        assert response.status_code == 201
        json = response.json()
        assert json["parent_id"] == str(credit_id)
        assert json["metadata"]["units"] == -2
        assert "reversed_event_id" not in json["metadata"]
        reversal = await session.get(Event, uuid.UUID(json["id"]))
        assert reversal is not None
        assert reversal.root_id == credit.root_id

        list_response = await client.get(
            "/v1/customer-meters/",
            params={"customer_id": str(customer.id), "meter_id": str(meter.id)},
        )
        assert list_response.status_code == 200
        assert list_response.json()["items"][0]["balance"] == 0

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_already_reversed(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        credit = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 5,
            },
        )
        await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 5,
            },
        )
        url = f"/v1/customer-meters/credits/{credit.json()['id']}/reverse"

        assert (await client.post(url)).status_code == 201
        response = await client.post(url)
        assert response.status_code == 409
        assert response.json()["detail"] == "These credits have already been reversed."

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_used_credit_with_unused_rollover_credit(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credits = []
        for rollover in (False, True):
            credit = await client.post(
                "/v1/customer-meters/credits",
                json={
                    "customer_id": str(customer.id),
                    "meter_id": str(meter.id),
                    "units": 5,
                    "rollover": rollover,
                },
            )
            credits.append(credit.json()["id"])
        events = [
            await create_event(
                save_fixture, organization=organization, customer=customer
            )
            for _ in range(5)
        ]
        await reducer_service.rollup(session, redis, organization.id, events)
        non_rollover_url, rollover_url = (
            f"/v1/customer-meters/credits/{credit_id}/reverse" for credit_id in credits
        )

        response = await client.post(non_rollover_url)
        assert response.status_code == 409
        assert response.json()["detail"] == "These credits have already been used."

        response = await client.post(rollover_url)
        assert response.status_code == 201
        assert response.json()["metadata"]["units"] == -5

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_unused_units_with_decimals(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credit = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 5,
                "rollover": True,
            },
        )
        benefit_credit = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={
                "meter_id": str(meter.id),
                "units": 0.5,
                "rollover": True,
                "reason": "benefit",
            },
        )
        await reducer_service.handle_system_event(session, benefit_credit)
        events = [
            await create_event(
                save_fixture, organization=organization, customer=customer
            )
            for _ in range(4)
        ]
        await reducer_service.rollup(session, redis, organization.id, events)

        response = await client.post(
            f"/v1/customer-meters/credits/{credit.json()['id']}/reverse"
        )
        assert response.status_code == 201
        reversal = response.json()
        assert reversal["metadata"]["units"] == -1.5

        response = await client.post(
            f"/v1/customer-meters/credits/{reversal['id']}/reverse"
        )
        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_benefit_credit(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        credit = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            metadata={
                "meter_id": str(meter.id),
                "units": 5,
                "rollover": False,
                "reason": "benefit",
            },
        )

        response = await client.post(f"/v1/customer-meters/credits/{credit.id}/reverse")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_previous_period(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        credit = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 5,
            },
        )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=utc_now() + timedelta(seconds=1),
            metadata={"meter_id": str(meter.id)},
        )

        response = await client.post(
            f"/v1/customer-meters/credits/{credit.json()['id']}/reverse"
        )

        assert response.status_code == 409

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_already_invoiced_from_the_reducer(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credit_reducer = await ReducerRepository.from_session(
            session
        ).get_by_meter_and_kind(meter.id, ReducerKind.credit)
        assert credit_reducer is not None

        now = utc_now()
        credit = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=now,
            ingested_at=now,
            metadata={
                "meter_id": str(meter.id),
                "units": 5,
                "rollover": False,
                "reason": "manual",
            },
        )
        bucket_start = get_reducer_bucket_start(now)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=credit_reducer,
                customer_id=customer.id,
                bucket_start=bucket_start,
                bucket_end=bucket_start + REDUCER_BUCKET_SIZE,
                count=1,
                sum=Decimal(5),
                min=Decimal(5),
                max=Decimal(5),
                sealed_at=now,
                billed_at=now,
            )
        )

        response = await client.post(f"/v1/customer-meters/credits/{credit.id}/reverse")
        assert response.status_code == 409

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_counts_reducer_usage(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)

        credit = await client.post(
            "/v1/customer-meters/credits",
            json={
                "customer_id": str(customer.id),
                "meter_id": str(meter.id),
                "units": 5,
            },
        )
        now = utc_now()
        await reducer_service.rollup(
            session,
            redis,
            organization.id,
            [
                Event(
                    name=METER_TEST_EVENT,
                    source=EventSource.user,
                    timestamp=now,
                    organization_id=organization.id,
                    customer_id=customer.id,
                    user_metadata={"tokens": 1},
                )
                for _ in range(3)
            ],
        )

        response = await client.post(
            f"/v1/customer-meters/credits/{credit.json()['id']}/reverse"
        )
        assert response.status_code == 201
        assert response.json()["metadata"]["units"] == -2
