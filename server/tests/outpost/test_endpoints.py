import json
import typing
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from logfire._internal.forwarding import ForwardExportRequestResponse
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from opentelemetry.proto.common.v1.common_pb2 import AnyValue
from pytest_mock import MockerFixture
from sqlalchemy import event as sqlalchemy_event

from polar.auth.models import AuthSubject, Platform
from polar.auth.scope import Scope
from polar.enums import SubscriptionRecurringInterval
from polar.event.system import SystemEvent
from polar.kit.utils import utc_now
from polar.meter.aggregation import (
    LastAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import (
    Customer,
    Meter,
    Organization,
    ReducerBucket,
    StagedEvent,
)
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.outpost.schemas import encode_unique_hashes, to_epoch_microseconds
from polar.outpost.service import SYNCED_LOOKBACK
from polar.outpost.service import outpost as outpost_service
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import get_reducer_bucket_start
from polar.reducer.service import reducer as reducer_service
from tests.fixtures import AuthSubjectFixture, SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_customer,
    create_event,
    create_member,
    create_meter,
    create_product,
    create_reducer,
)


async def _append_change(
    redis: Redis, organization: Organization, event: dict[str, typing.Any]
) -> None:
    await redis.xadd(
        f"outpost:changes:{organization.id}",
        {"event": json.dumps(event, default=str)},
    )


async def _get_changes(
    client: httpx2.AsyncClient, cursor: str | None = None, **params: typing.Any
) -> dict[str, typing.Any]:
    response = await client.get(
        "/v1/outpost/changes",
        params={**({"cursor": cursor} if cursor is not None else {}), **params},
    )
    assert response.status_code == 200
    return response.json()


async def _save_synced_bucket(
    save_fixture: SaveFixture,
    organization: Organization,
    reducer: typing.Any,
    external_customer_id: str,
    value: int,
) -> datetime:
    bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
    bucket_end = bucket_start + timedelta(minutes=5)
    await save_fixture(
        ReducerBucket(
            organization=organization,
            reducer=reducer,
            external_customer_id=external_customer_id,
            bucket_start=bucket_start,
            bucket_end=bucket_end,
            count=1,
            sum=Decimal(value),
            min=Decimal(value),
            max=Decimal(value),
            synced_at=bucket_end,
        )
    )
    return bucket_end


@pytest.mark.anyio
class TestChanges:
    async def test_anonymous(self, client: httpx2.AsyncClient) -> None:
        response = await client.get("/v1/outpost/changes")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_without_cursor(
        self, client: httpx2.AsyncClient, redis: Redis, organization: Organization
    ) -> None:
        await _append_change(redis, organization, {"type": "configuration"})

        changes = await _get_changes(client)

        assert changes["changes"] == []
        assert changes["has_more"] is False
        # The changes before the first cursor are not served: the client starts over.
        assert changes["reset"] is True
        assert changes["configuration_changed"] is True
        assert changes["next_poll_in"] == 30
        assert (await _get_changes(client, changes["cursor"]))["changes"] == []

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_idle_poll_reads_no_reducer(
        self, mocker: MockerFixture, client: httpx2.AsyncClient
    ) -> None:
        cursor = (await _get_changes(client))["cursor"]
        get_reducers = mocker.spy(
            ReducerRepository, "get_all_active_by_organization_and_kinds"
        )

        changes = await _get_changes(client, cursor)

        assert changes["changes"] == []
        get_reducers.assert_not_called()

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_changes_since_cursor(
        self,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        external_id = customer_external_id.external_id
        assert external_id is not None
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_end = await _save_synced_bucket(
            save_fixture, organization, reducer, external_id, 4
        )
        cursor = (await _get_changes(client))["cursor"]
        event = {
            "type": "reducer_bucket",
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": external_id,
        }
        for _ in range(3):
            await _append_change(redis, organization, event)
        get_meter_usage = mocker.spy(outpost_service, "_get_meter_usage")

        changes = await _get_changes(client, cursor)

        get_meter_usage.assert_called_once()
        [change] = changes["changes"]
        assert isinstance(change.pop("version"), int)
        assert change == {
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": external_id,
            "customer_exists": True,
            "is_billed": False,
            "cold_until": to_epoch_microseconds(bucket_end),
            "count": 1,
            "sum": 4.0,
            "min": 4.0,
            "max": 4.0,
            "unique_hashes": None,
            "last": None,
            "last_at": None,
        }
        assert changes["has_more"] is False
        assert (await _get_changes(client, changes["cursor"]))["changes"] == []

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_change_cold_usage(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        customer = customer_external_id
        external_id = customer.external_id
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        cold_until = start + timedelta(minutes=10)
        for (
            bucket_start,
            bucket_customer,
            external_customer_id,
            synced,
            sealed,
            value,
        ) in (
            (start, None, external_id, True, False, 3),
            (start + timedelta(minutes=5), None, external_id, True, False, 4),
            # Partial: a late event before its bucket got synced.
            (cold_until, None, external_id, False, False, 5),
            (start - timedelta(minutes=5), None, external_id, True, True, 6),
            # Another identity of the customer.
            (start, customer, None, True, False, 7),
        ):
            bucket_end = bucket_start + timedelta(minutes=5)
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer=bucket_customer,
                    external_customer_id=external_customer_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=Decimal(value),
                    min=Decimal(value),
                    max=Decimal(value),
                    synced_at=bucket_end if synced else None,
                    sealed_at=bucket_end if sealed else None,
                )
            )
        cursor = (await _get_changes(client))["cursor"]
        await _append_change(
            redis,
            organization,
            {
                "type": "reducer_bucket",
                "reducer_id": reducer.id,
                "customer_id": None,
                "external_customer_id": external_id,
            },
        )

        [change] = (await _get_changes(client, cursor))["changes"]

        assert isinstance(change.pop("version"), int)
        assert change == {
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": external_id,
            "customer_exists": True,
            "is_billed": False,
            "cold_until": to_epoch_microseconds(cold_until),
            "count": 2,
            "sum": 7.0,
            "min": 3.0,
            "max": 4.0,
            "unique_hashes": None,
            "last": None,
            "last_at": None,
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_meter_changes(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[visitors]
        )
        customer_a = await create_customer(
            save_fixture,
            organization=organization,
            email="cust-a@example.com",
            external_id="cust-a",
        )
        customer_b = await create_customer(
            save_fixture,
            organization=organization,
            email="cust-b@example.com",
            external_id="cust-b",
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        h_carol = hash_unique_value("carol")
        h_dave = hash_unique_value("dave")
        assert h_alice is not None
        assert h_bob is not None
        assert h_carol is not None
        assert h_dave is not None

        start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        cold_until = start + timedelta(minutes=10)
        for bucket_start, ext_id, sealed, hashes in (
            # Sealed bucket must be excluded
            (start - timedelta(minutes=5), "cust-a", True, [h_dave]),
            # Two synced unsealed buckets with overlapping hash
            (start, "cust-a", False, sorted([h_alice, h_bob])),
            (start + timedelta(minutes=5), "cust-a", False, sorted([h_bob, h_carol])),
            # Second customer
            (start, "cust-b", False, [h_dave]),
        ):
            bucket_end = bucket_start + timedelta(minutes=5)
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id=ext_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                    synced_at=bucket_end,
                    sealed_at=bucket_end if sealed else None,
                )
            )

        cursor = (await _get_changes(client))["cursor"]
        for ext_id in ("cust-a", "cust-b"):
            await _append_change(
                redis,
                organization,
                {
                    "type": "reducer_bucket",
                    "reducer_id": str(reducer.id),
                    "customer_id": None,
                    "external_customer_id": ext_id,
                },
            )

        response = await _get_changes(client, cursor)
        assert response["has_more"] is False
        changes_by_customer = {
            change["external_customer_id"]: change for change in response["changes"]
        }
        assert set(changes_by_customer) == {
            customer_a.external_id,
            customer_b.external_id,
        }
        change_a = changes_by_customer[customer_a.external_id]
        assert isinstance(change_a.pop("version"), int)
        assert change_a == {
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": customer_a.external_id,
            "customer_exists": True,
            "is_billed": False,
            "cold_until": to_epoch_microseconds(cold_until),
            "count": 4,
            "sum": 0.0,
            "min": None,
            "max": None,
            "unique_hashes": encode_unique_hashes(sorted([h_alice, h_bob, h_carol])),
            "last": None,
            "last_at": None,
        }

        change_b = changes_by_customer[customer_b.external_id]
        assert isinstance(change_b.pop("version"), int)
        assert change_b == {
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": customer_b.external_id,
            "customer_exists": True,
            "is_billed": False,
            "cold_until": to_epoch_microseconds(start + timedelta(minutes=5)),
            "count": 1,
            "sum": 0.0,
            "min": None,
            "max": None,
            "unique_hashes": encode_unique_hashes([h_dave]),
            "last": None,
            "last_at": None,
        }
        assert (await _get_changes(client, response["cursor"]))["changes"] == []

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_meter_changes_byte_budget_pagination(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[visitors]
        )
        customer_a = await create_customer(
            save_fixture,
            organization=organization,
            email="cust-a@example.com",
            external_id="cust-a",
        )
        customer_b = await create_customer(
            save_fixture,
            organization=organization,
            email="cust-b@example.com",
            external_id="cust-b",
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        assert h_alice is not None
        assert h_bob is not None

        start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        bucket_end = start + timedelta(minutes=5)
        for ext_id, hashes in (("cust-a", [h_alice]), ("cust-b", [h_bob])):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id=ext_id,
                    bucket_start=start,
                    bucket_end=bucket_end,
                    count=len(hashes),
                    sum=Decimal(0),
                    hashes=hashes,
                    synced_at=bucket_end,
                )
            )

        cursor = (await _get_changes(client))["cursor"]
        for ext_id in ("cust-a", "cust-b"):
            await _append_change(
                redis,
                organization,
                {
                    "type": "reducer_bucket",
                    "reducer_id": str(reducer.id),
                    "customer_id": None,
                    "external_customer_id": ext_id,
                },
            )

        mocker.patch("polar.outpost.service.CHANGES_MAX_PAYLOAD_BYTES", 270)
        mocker.patch("polar.outpost.service.CHANGES_BATCH_SIZE", 1)
        cold_usage_spy = mocker.spy(reducer_service, "get_cold_usage")

        page1 = await _get_changes(client, cursor)
        assert cold_usage_spy.call_count == 1
        assert page1["has_more"] is True
        [change_a] = page1["changes"]
        assert change_a["external_customer_id"] == customer_a.external_id
        assert change_a["unique_hashes"] == encode_unique_hashes([h_alice])

        page2 = await _get_changes(client, page1["cursor"])
        assert page2["has_more"] is False
        [change_b] = page2["changes"]
        assert change_b["external_customer_id"] == customer_b.external_id
        assert change_b["unique_hashes"] == encode_unique_hashes([h_bob])
        assert (await _get_changes(client, page2["cursor"]))["changes"] == []

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_change_split_half_synced(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        external_id = customer_external_id.external_id
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        split_at = start + timedelta(minutes=7)
        # A seal split the second slot and only its first part is synced: the cold usage
        # stops at the slot's start, since clients count whole slots.
        for bucket_start, bucket_end, synced, value in (
            (start, start + timedelta(minutes=5), True, 3),
            (start + timedelta(minutes=5), split_at, True, 4),
            (split_at, start + timedelta(minutes=10), False, 5),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id=external_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=Decimal(value),
                    min=Decimal(value),
                    max=Decimal(value),
                    synced_at=bucket_end if synced else None,
                )
            )
        cursor = (await _get_changes(client))["cursor"]
        await _append_change(
            redis,
            organization,
            {
                "type": "reducer_bucket",
                "reducer_id": reducer.id,
                "customer_id": None,
                "external_customer_id": external_id,
            },
        )

        [change] = (await _get_changes(client, cursor))["changes"]

        assert change["cold_until"] == to_epoch_microseconds(
            start + timedelta(minutes=5)
        )
        assert change["count"] == 1
        assert change["sum"] == 3.0

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_change_synced_across_lookback(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        external_id = customer_external_id.external_id
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        # The bucket the lookback starts in, on the clock the snapshot reads.
        bucket_start = get_reducer_bucket_start(
            await reducer_service.get_database_now(session) - SYNCED_LOOKBACK
        )
        bucket_end = bucket_start + timedelta(minutes=5)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id=external_id,
                bucket_start=bucket_start,
                bucket_end=bucket_end,
                count=1,
                sum=Decimal(3),
                min=Decimal(3),
                max=Decimal(3),
                synced_at=bucket_end,
            )
        )
        cursor = (await _get_changes(client))["cursor"]
        await _append_change(
            redis,
            organization,
            {
                "type": "reducer_bucket",
                "reducer_id": reducer.id,
                "customer_id": None,
                "external_customer_id": external_id,
            },
        )

        [change] = (await _get_changes(client, cursor))["changes"]

        assert change["cold_until"] == to_epoch_microseconds(bucket_end)
        assert change["count"] == 1

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_queries_do_not_grow_with_the_changes(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        external_ids = ["alice", "bob", "carol"]
        for value, external_id in enumerate(external_ids, start=1):
            await create_customer(
                save_fixture,
                organization=organization,
                external_id=external_id,
                email=f"{external_id}@example.com",
            )
            await _save_synced_bucket(
                save_fixture, organization, reducer, external_id, value
            )
        queries = 0

        def count_query(*args: typing.Any) -> None:
            nonlocal queries
            queries += 1

        bind = session.sync_session.bind
        assert bind is not None
        cursor = (await _get_changes(client))["cursor"]
        pages = []
        for page in (external_ids[:1], external_ids):
            for external_id in page:
                await _append_change(
                    redis,
                    organization,
                    {
                        "type": "reducer_bucket",
                        "reducer_id": str(reducer.id),
                        "customer_id": None,
                        "external_customer_id": external_id,
                    },
                )
            queries = 0
            sqlalchemy_event.listen(bind, "before_cursor_execute", count_query)
            try:
                changes = await _get_changes(client, cursor)
            finally:
                sqlalchemy_event.remove(bind, "before_cursor_execute", count_query)
            cursor = changes["cursor"]
            pages.append((changes["changes"], queries))

        [(_, one), (changes, three)] = pages
        assert three == one
        assert {
            change["external_customer_id"]: change["sum"] for change in changes
        } == {"alice": 1.0, "bob": 2.0, "carol": 3.0}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_credit_change_for_each_identity(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        customer = customer_external_id
        reducer = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        bucket_start = get_reducer_bucket_start(utc_now())
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                customer=customer,
                bucket_start=bucket_start,
                bucket_end=bucket_start + timedelta(minutes=5),
                count=1,
                sum=Decimal(10),
                min=Decimal(10),
                max=Decimal(10),
            )
        )
        cursor = (await _get_changes(client))["cursor"]
        await _append_change(
            redis,
            organization,
            {
                "type": "reducer_bucket",
                "reducer_id": str(reducer.id),
                "customer_id": str(customer.id),
                "external_customer_id": None,
            },
        )

        changes = await _get_changes(client, cursor)

        assert {
            (change["customer_id"], change["external_customer_id"])
            for change in changes["changes"]
        } == {
            (str(customer.id), None),
            (None, customer.external_id),
            (str(customer.id), customer.external_id),
        }
        assert all(
            (change["count"], change["sum"], change["min"], change["max"])
            == (0, 10.0, None, None)
            for change in changes["changes"]
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_limit(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        cursor = (await _get_changes(client))["cursor"]
        for external_id in ("alice", "bob"):
            await _append_change(
                redis,
                organization,
                {
                    "type": "reducer_bucket",
                    "reducer_id": str(reducer.id),
                    "customer_id": None,
                    "external_customer_id": external_id,
                },
            )

        first = await _get_changes(client, cursor, limit=1)
        second = await _get_changes(client, first["cursor"], limit=1)

        assert first["has_more"] is True
        assert [c["external_customer_id"] for c in first["changes"]] == ["alice"]
        assert second["has_more"] is False
        assert [c["external_customer_id"] for c in second["changes"]] == ["bob"]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_changed(
        self, client: httpx2.AsyncClient, redis: Redis, organization: Organization
    ) -> None:
        cursor = (await _get_changes(client))["cursor"]
        await _append_change(redis, organization, {"type": "configuration"})

        changes = await _get_changes(client, cursor)

        assert changes["configuration_changed"] is True
        assert changes["changes"] == []

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_reset_when_the_cursor_is_too_old(
        self, client: httpx2.AsyncClient, redis: Redis, organization: Organization
    ) -> None:
        await _append_change(redis, organization, {"type": "configuration"})

        changes = await _get_changes(client, "1-0")

        assert changes["reset"] is True
        # The new cursor is past the configuration change: the reset reports it.
        assert changes["configuration_changed"] is True
        assert (await _get_changes(client, changes["cursor"]))["reset"] is False

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_reset_when_the_cursor_is_ahead_of_the_clock(
        self, client: httpx2.AsyncClient, redis: Redis, organization: Organization
    ) -> None:
        seconds, _ = await redis.time()
        await _append_change(redis, organization, {"type": "configuration"})

        changes = await _get_changes(client, f"{(seconds + 60) * 1000}-0")

        assert changes["reset"] is True
        assert changes["configuration_changed"] is True
        assert (await _get_changes(client, changes["cursor"]))["reset"] is False

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize(
        "cursor",
        ["not-a-cursor", f"{2**64}-0", f"0-{2**64}"],
    )
    async def test_invalid_cursor(
        self, client: httpx2.AsyncClient, cursor: str
    ) -> None:
        response = await client.get("/v1/outpost/changes", params={"cursor": cursor})

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_benefit_grant_changes(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        redis: Redis,
        organization: Organization,
        customer_external_id: Customer,
    ) -> None:
        customer = customer_external_id
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="pro"
        )
        await create_benefit_grant(save_fixture, customer, benefit, granted=True)
        cursor = (await _get_changes(client))["cursor"]
        for customer_id, external_customer_id in [
            (None, customer.external_id),
            (None, customer.external_id),
            (None, "unknown"),
        ]:
            await _append_change(
                redis,
                organization,
                {
                    "type": "benefit_grants",
                    "customer_id": customer_id,
                    "external_customer_id": external_customer_id,
                },
            )

        changes = await _get_changes(client, cursor)

        assert changes["changes"] == []
        assert all(
            isinstance(grants.pop("version"), int) for grants in changes["grants"]
        )
        assert changes["grants"] == [
            {
                "customer_id": None,
                "external_customer_id": customer.external_id,
                "customer_exists": True,
                "benefits": [
                    {
                        "id": str(benefit.id),
                        "external_id": "pro",
                        "member_id": None,
                        "external_member_id": None,
                    }
                ],
            },
            {
                "customer_id": None,
                "external_customer_id": "unknown",
                "customer_exists": False,
                "benefits": [],
            },
        ]
        assert (await _get_changes(client, changes["cursor"]))["grants"] == []


@pytest.mark.anyio
class TestRequests:
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_configuration(
        self,
        client: httpx2.AsyncClient,
        auth_subject: AuthSubject[Platform],
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        endpoint = "/v1/outpost/configuration"
        assert (await client.get(endpoint)).status_code == 403
        auth_subject.organization_ids = frozenset(
            {organization.id, organization_second.id}
        )
        assert (await client.get(endpoint)).status_code == 403
        auth_subject.organization_ids = frozenset({organization_second.id})
        assert (await client.get(endpoint)).status_code == 403
        auth_subject.organization_ids = frozenset({organization.id})
        response = await client.get(endpoint)
        assert response.status_code == 200
        assert response.json()["organization_id"] == str(organization.id)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="anonymous"),
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="customer"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_unauthorized_subject(self, client: httpx2.AsyncClient) -> None:
        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.customer_meters_read, Scope.benefits_read},
        ),
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.events_write, Scope.benefits_read},
        ),
        AuthSubjectFixture(
            subject="organization",
            scopes={Scope.events_write, Scope.customer_meters_read},
        ),
    )
    async def test_insufficient_scope(self, client: httpx2.AsyncClient) -> None:
        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"

    @pytest.mark.auth(
        AuthSubjectFixture(
            subject="organization",
            scopes={
                Scope.events_write,
                Scope.customer_meters_read,
                Scope.benefits_read,
            },
        )
    )
    async def test_scopes(self, client: httpx2.AsyncClient) -> None:
        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        await create_reducer(save_fixture, organization=organization, meters=[visitors])

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        configuration = response.json()
        assert configuration["organization_id"] == str(organization.id)
        [payload] = configuration["reducers"]
        assert payload["id"] == str(reducer.id)
        assert payload["meters"] == [
            {"id": str(meter.id), "external_id": None, "is_current": True}
        ]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_meter_versions(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        versions = [
            await create_meter(
                save_fixture,
                organization=organization,
                id=uuid.uuid4(),
                external_id="api_calls",
                is_current=is_current,
            )
            for is_current in (False, True)
        ]
        reducers = [
            await create_reducer(
                save_fixture, organization=organization, meters=[meter]
            )
            for meter in versions
        ]

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        assert {
            payload["id"]: payload["meters"] for payload in response.json()["reducers"]
        } == {
            str(reducer.id): [
                {"id": str(meter.id), "external_id": "api_calls", "is_current": current}
            ]
            for reducer, meter, current in zip(
                reducers, versions, (False, True), strict=True
            )
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_benefits(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        older, current = [
            await create_benefit(
                save_fixture,
                organization=organization,
                external_id="reduced_fees",
                is_current=is_current,
            )
            for is_current in (False, True)
        ]
        older.user_metadata = {"fees_percent": 5}
        current.user_metadata = {"fees_percent": 3}
        await save_fixture(older)
        await save_fixture(current)
        deleted = await create_benefit(save_fixture, organization=organization)
        deleted.set_deleted_at()
        await save_fixture(deleted)
        await create_benefit(save_fixture, organization=organization_second)

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        assert response.json()["benefits"] == [
            {
                "id": str(older.id),
                "external_id": "reduced_fees",
                "metadata": {"fees_percent": 5},
            },
            {
                "id": str(current.id),
                "external_id": "reduced_fees",
                "metadata": {"fees_percent": 3},
            },
        ]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_includes_unique_when_enabled(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        organization.feature_settings = {
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        unique_reducer = await create_reducer(
            save_fixture, organization=organization, meters=[visitors]
        )

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        configuration = response.json()
        assert {r["id"] for r in configuration["reducers"]} == {
            str(reducer.id),
            str(unique_reducer.id),
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_includes_last_reducers(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        seats = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Seats",
            aggregation=LastAggregation(property="seats"),
        )
        last_reducer = await create_reducer(
            save_fixture, organization=organization, meters=[seats]
        )

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        aggregations = {r["id"]: r["aggregation"] for r in response.json()["reducers"]}
        assert set(aggregations) == {str(reducer.id), str(last_reducer.id)}
        assert aggregations[str(last_reducer.id)] == {
            "func": "last",
            "property": "seats",
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_configuration_every_kind(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducers = {
            kind: await create_reducer(
                save_fixture, organization=organization, meters=[meter], kind=kind
            )
            for kind in ReducerKind
        }

        response = await client.get("/v1/outpost/configuration")

        assert response.status_code == 200
        payloads = response.json()["reducers"]
        assert {payload["kind"]: payload["id"] for payload in payloads} == {
            kind: str(reducer.id) for kind, reducer in reducers.items()
        }
        for payload in payloads:
            assert [meter_payload["id"] for meter_payload in payload["meters"]] == [
                str(meter.id)
            ]
            assert payload["filter"] == meter.filter.model_dump(mode="json")
            assert payload["aggregation"] == meter.aggregation.model_dump(mode="json")

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize("customer_key", ["customer_id", "external_customer_id"])
    async def test_meter_usage(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
        customer_key: str,
    ) -> None:
        customer = customer_external_id
        assert customer.external_id is not None
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_end = await _save_synced_bucket(
            save_fixture, organization, reducer, customer.external_id, 4
        )

        customer_value = {
            "customer_id": str(customer.id),
            "external_customer_id": customer.external_id,
        }[customer_key]

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), customer_key: customer_value}
                ]
            },
        )

        assert response.status_code == 200
        payloads = {
            (payload["customer_id"], payload["external_customer_id"]): payload
            for payload in response.json()
        }
        assert payloads.keys() == {
            (str(customer.id), None),
            (None, customer.external_id),
            (str(customer.id), customer.external_id),
        }
        assert all(p["reducer_id"] == str(reducer.id) for p in payloads.values())
        assert all(p["customer_exists"] for p in payloads.values())
        external = payloads[(None, customer.external_id)]
        assert external["cold_until"] == to_epoch_microseconds(bucket_end)
        assert (external["count"], external["sum"]) == (1, 4.0)
        internal = payloads[(str(customer.id), None)]
        version = datetime.fromtimestamp(internal["version"] / 1_000_000, UTC)
        assert internal["cold_until"] == to_epoch_microseconds(
            get_reducer_bucket_start(version - SYNCED_LOOKBACK)
        )
        assert (internal["count"], internal["sum"]) == (0, 0.0)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_since_the_latest_reset(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        customer = customer_external_id
        assert customer.external_id is not None
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        # The seal of the usage before a reset runs minutes after it: until then its
        # buckets are unsealed, and the snapshot leaves them out all the same.
        current_start = get_reducer_bucket_start(utc_now())
        reset_at = current_start - timedelta(minutes=20)
        for bucket_start, count in (
            (reset_at - timedelta(minutes=10), 7),
            (reset_at + timedelta(minutes=5), 2),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id=customer.external_id,
                    bucket_start=bucket_start,
                    bucket_end=bucket_start + timedelta(minutes=5),
                    count=count,
                    sum=Decimal(0),
                    synced_at=bucket_start + timedelta(minutes=5),
                )
            )
        await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_reset,
            timestamp=reset_at,
            metadata={"meter_id": str(meter.id)},
        )

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {
                        "reducer_id": str(reducer.id),
                        "external_customer_id": customer.external_id,
                    }
                ]
            },
        )

        assert response.status_code == 200
        counts = {
            (payload["customer_id"], payload["external_customer_id"]): payload["count"]
            for payload in response.json()
        }
        assert counts[(None, customer.external_id)] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize("customer_key", ["customer_id", "external_customer_id"])
    async def test_meter_usage_credit(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
        customer_key: str,
    ) -> None:
        customer = customer_external_id
        reducer = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        current = get_reducer_bucket_start(utc_now())
        for bucket_start, units, sealed in (
            # Before the latest reset.
            (current - timedelta(hours=3), 100, True),
            # Older than the synced lookback.
            (current - SYNCED_LOOKBACK - timedelta(hours=1), 10, False),
            (current, 5, False),
        ):
            bucket_end = bucket_start + timedelta(minutes=5)
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    customer=customer,
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=Decimal(units),
                    min=Decimal(units),
                    max=Decimal(units),
                    sealed_at=bucket_end if sealed else None,
                )
            )
        customer_value = {
            "customer_id": str(customer.id),
            "external_customer_id": customer.external_id,
        }[customer_key]

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), customer_key: customer_value}
                ]
            },
        )

        assert response.status_code == 200
        payloads = response.json()
        assert {(p["customer_id"], p["external_customer_id"]) for p in payloads} == {
            (str(customer.id), None),
            (None, customer.external_id),
            (str(customer.id), customer.external_id),
        }
        for payload in payloads:
            assert payload["reducer_id"] == str(reducer.id)
            assert payload["cold_until"] == payload["version"]
            assert (
                payload["count"],
                payload["sum"],
                payload["min"],
                payload["max"],
            ) == (0, 15.0, None, None)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_unknown_customer(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "unknown"}
                ]
            },
        )

        assert response.status_code == 200
        [payload] = response.json()
        assert payload["external_customer_id"] == "unknown"
        assert payload["customer_exists"] is False
        assert payload["is_billed"] is False

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_billed_version(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer: Customer,
    ) -> None:
        previous, current = [
            await create_meter(
                save_fixture,
                organization=organization,
                id=uuid.uuid4(),
                external_id="api_calls",
                is_current=is_current,
            )
            for is_current in (False, True)
        ]
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(previous, Decimal(100), None, "usd")],
        )
        await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        reducers = {
            (meter.id, kind): await create_reducer(
                save_fixture, organization=organization, meters=[meter], kind=kind
            )
            for meter in (previous, current)
            for kind in ReducerKind
        }

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "customer_id": str(customer.id)}
                    for reducer in reducers.values()
                ]
            },
        )

        assert response.status_code == 200
        billed = {
            payload["reducer_id"]: payload["is_billed"] for payload in response.json()
        }
        assert billed == {
            str(reducer.id): meter_id == previous.id
            for (meter_id, _), reducer in reducers.items()
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_queries_do_not_grow_with_the_customers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        requests_meter = await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4(), name="Requests"
        )
        reducers = [
            await create_reducer(save_fixture, organization=organization, meters=[m])
            for m in (meter, requests_meter)
        ]
        external_ids = ["alice", "bob", "carol"]
        for value, external_id in enumerate(external_ids, start=1):
            await create_customer(
                save_fixture,
                organization=organization,
                external_id=external_id,
                email=f"{external_id}@example.com",
            )
            for reducer in reducers:
                await _save_synced_bucket(
                    save_fixture, organization, reducer, external_id, value
                )
        queries = 0

        def count_query(*args: typing.Any) -> None:
            nonlocal queries
            queries += 1

        bind = session.sync_session.bind
        assert bind is not None
        answers = []
        for customers in (external_ids[:1], external_ids):
            queries = 0
            sqlalchemy_event.listen(bind, "before_cursor_execute", count_query)
            try:
                response = await client.post(
                    "/v1/outpost/meter-usage",
                    json={
                        "identities": [
                            {"reducer_id": str(reducer.id), "external_customer_id": id}
                            for reducer in reducers
                            for id in customers
                        ]
                    },
                )
            finally:
                sqlalchemy_event.remove(bind, "before_cursor_execute", count_query)
            assert response.status_code == 200
            answers.append((response.json(), queries))

        [(_, one), (snapshots, three)] = answers
        assert three == one
        assert {
            (snapshot["reducer_id"], snapshot["external_customer_id"]): snapshot["sum"]
            for snapshot in snapshots
            if snapshot["customer_id"] is None
        } == {
            (str(reducer.id), external_id): float(value)
            for reducer in reducers
            for value, external_id in enumerate(external_ids, start=1)
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_queries_do_not_grow_with_the_reducers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        meters = [meter] + [
            await create_meter(
                save_fixture, organization=organization, id=uuid.uuid4(), name=name
            )
            for name in ("Requests", "Images")
        ]
        usage_reducers = [
            await create_reducer(save_fixture, organization=organization, meters=[m])
            for m in meters
        ]
        credit_reducer = await create_reducer(
            save_fixture,
            organization=organization,
            meters=[meter],
            kind=ReducerKind.credit,
        )
        await create_customer(
            save_fixture,
            organization=organization,
            external_id="alice",
            email="alice@example.com",
        )
        for value, reducer in enumerate(usage_reducers, start=1):
            await _save_synced_bucket(
                save_fixture, organization, reducer, "alice", value
            )
        queries = 0

        def count_query(*args: typing.Any) -> None:
            nonlocal queries
            queries += 1

        bind = session.sync_session.bind
        assert bind is not None
        answers = []
        for reducers in (
            usage_reducers[:1] + [credit_reducer],
            usage_reducers + [credit_reducer],
        ):
            queries = 0
            sqlalchemy_event.listen(bind, "before_cursor_execute", count_query)
            try:
                response = await client.post(
                    "/v1/outpost/meter-usage",
                    json={
                        "identities": [
                            {
                                "reducer_id": str(reducer.id),
                                "external_customer_id": "alice",
                            }
                            for reducer in reducers
                        ]
                    },
                )
            finally:
                sqlalchemy_event.remove(bind, "before_cursor_execute", count_query)
            assert response.status_code == 200
            answers.append((response.json(), queries))

        [(_, two), (snapshots, four)] = answers
        assert four == two
        assert {
            snapshot["reducer_id"]: snapshot["sum"]
            for snapshot in snapshots
            if snapshot["customer_id"] is None
        } == {
            **{
                str(reducer.id): float(value)
                for value, reducer in enumerate(usage_reducers, start=1)
            },
            str(credit_reducer.id): 0.0,
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_unknown_reducer(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        # A reducer Polar does not know does not cost the other identities of the
        # request their snapshots.
        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(uuid.uuid4()), "external_customer_id": "alice"},
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"},
                ]
            },
        )

        assert response.status_code == 200
        assert [snapshot["reducer_id"] for snapshot in response.json()] == [
            str(reducer.id)
        ]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_usage_too_many_identities(
        self, client: httpx2.AsyncClient
    ) -> None:
        identity = {"reducer_id": str(uuid.uuid4()), "external_customer_id": "alice"}
        response = await client.post(
            "/v1/outpost/meter-usage", json={"identities": [identity] * 501}
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize("customer_key", ["customer_id", "external_customer_id"])
    async def test_benefit_grants(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer_external_id: Customer,
        customer_second: Customer,
        customer_key: str,
    ) -> None:
        customer = customer_external_id
        granted, revoked, deleted, manually_revoked = [
            await create_benefit(
                save_fixture, organization=organization, external_id=external_id
            )
            for external_id in ("pro", "beta", "support", "trial")
        ]
        await create_benefit_grant(save_fixture, customer, granted, granted=True)
        await create_benefit_grant(save_fixture, customer, revoked, granted=False)
        deleted_grant = await create_benefit_grant(
            save_fixture, customer, deleted, granted=True
        )
        deleted_grant.deleted_at = utc_now()
        await save_fixture(deleted_grant)
        # Still granted until the revoke job runs.
        manually_revoked_grant = await create_benefit_grant(
            save_fixture, customer, manually_revoked, granted=True
        )
        manually_revoked_grant.manually_revoked_at = utc_now()
        await save_fixture(manually_revoked_grant)
        await create_benefit_grant(save_fixture, customer_second, revoked, granted=True)

        customer_value = {
            "customer_id": str(customer.id),
            "external_customer_id": customer.external_id,
        }[customer_key]

        response = await client.post(
            "/v1/outpost/benefit-grants",
            json={"identities": [{customer_key: customer_value}]},
        )

        assert response.status_code == 200
        payloads = {
            (payload["customer_id"], payload["external_customer_id"]): payload
            for payload in response.json()
        }
        assert payloads.keys() == {
            (str(customer.id), None),
            (None, customer.external_id),
            (str(customer.id), customer.external_id),
        }
        assert all(p["customer_exists"] for p in payloads.values())
        assert all(
            p["benefits"]
            == [
                {
                    "id": str(granted.id),
                    "external_id": "pro",
                    "member_id": None,
                    "external_member_id": None,
                }
            ]
            for p in payloads.values()
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_benefit_grants_several_customers(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        benefit = await create_benefit(save_fixture, organization=organization)
        await create_benefit_grant(save_fixture, customer, benefit, granted=True)

        response = await client.post(
            "/v1/outpost/benefit-grants",
            json={
                "identities": [
                    {"customer_id": str(customer.id)},
                    {"customer_id": str(customer_second.id)},
                ]
            },
        )

        assert response.status_code == 200
        assert {
            payload["customer_id"]: (payload["customer_exists"], payload["benefits"])
            for payload in response.json()
        } == {
            str(customer.id): (
                True,
                [
                    {
                        "id": str(benefit.id),
                        "external_id": None,
                        "member_id": None,
                        "external_member_id": None,
                    }
                ],
            ),
            str(customer_second.id): (True, []),
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_benefit_grants_members(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer: Customer,
    ) -> None:
        alice, bob = [
            await create_member(
                save_fixture,
                customer=customer,
                organization=organization,
                email=f"{name}@example.com",
                external_id=name,
            )
            for name in ("alice", "bob")
        ]
        seat = await create_benefit(save_fixture, organization=organization)
        team = await create_benefit(save_fixture, organization=organization)
        for member in (alice, bob):
            await create_benefit_grant(
                save_fixture, customer, seat, granted=True, member=member
            )
        await create_benefit_grant(save_fixture, customer, team, granted=True)

        response = await client.post(
            "/v1/outpost/benefit-grants",
            json={"identities": [{"customer_id": str(customer.id)}]},
        )

        assert response.status_code == 200
        [payload] = response.json()
        assert {
            (
                benefit["id"],
                benefit["member_id"],
                benefit["external_member_id"],
            )
            for benefit in payload["benefits"]
        } == {
            (str(seat.id), str(alice.id), "alice"),
            (str(seat.id), str(bob.id), "bob"),
            (str(team.id), None, None),
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_benefit_grants_unknown_customer(
        self, client: httpx2.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/outpost/benefit-grants",
            json={"identities": [{"external_customer_id": "unknown"}]},
        )

        assert response.status_code == 200
        [payload] = response.json()
        assert payload["external_customer_id"] == "unknown"
        assert (payload["customer_exists"], payload["benefits"]) == (False, [])

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_benefit_grants_too_many_identities(
        self, client: httpx2.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/outpost/benefit-grants",
            json={"identities": [{"external_customer_id": "alice"}] * 501},
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        synced_at = bucket_start + timedelta(minutes=5)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="alice",
                bucket_start=bucket_start,
                bucket_end=synced_at,
                count=2,
                sum=Decimal(2),
                min=Decimal(1),
                max=Decimal(1),
                synced_at=synced_at,
            )
        )
        # The answer carries the ids stored, staged ones included, and the snapshot read in
        # the same transaction: what the snapshot counts and the ids agree.
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=bucket_start + timedelta(seconds=1),
            external_customer_id="alice",
            external_id="counted",
        )
        await save_fixture(
            StagedEvent(
                organization_id=organization.id,
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=bucket_start + timedelta(seconds=2),
                ingested_at=utc_now(),
                external_customer_id="alice",
                external_id="staged",
                user_metadata={},
            )
        )

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["counted", "unknown", "staged"],
            },
        )

        assert response.status_code == 200
        confirmation = response.json()
        assert isinstance(confirmation["snapshot"].pop("version"), int)
        assert confirmation == {
            "reducer_id": str(reducer.id),
            "customer_id": None,
            "external_customer_id": "alice",
            "bucket_start": to_epoch_microseconds(bucket_start),
            "ids": ["counted", "staged"],
            "snapshot": {
                "reducer_id": str(reducer.id),
                "customer_id": None,
                "external_customer_id": "alice",
                "customer_exists": False,
                "is_billed": False,
                "cold_until": to_epoch_microseconds(synced_at),
                "count": 2,
                "sum": 2.0,
                "min": 1.0,
                "max": 1.0,
                "unique_hashes": None,
                "last": None,
                "last_at": None,
            },
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_known_customer(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "customer_id": str(customer.id),
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["unknown"],
            },
        )

        assert response.status_code == 200
        snapshot = response.json()["snapshot"]
        assert (snapshot["customer_exists"], snapshot["is_billed"]) == (True, False)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_last_meter_usage(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        seats = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Seats",
            aggregation=LastAggregation(property="seats"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[seats]
        )
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        last_at = bucket_start + timedelta(minutes=6, microseconds=123456)
        for start, last, at in (
            (bucket_start, 20, bucket_start + timedelta(minutes=1)),
            (bucket_start + timedelta(minutes=5), 7, last_at),
        ):
            end = start + timedelta(minutes=5)
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id="ext-1",
                    bucket_start=start,
                    bucket_end=end,
                    count=1,
                    sum=Decimal(0),
                    last=last,
                    last_at=at,
                    synced_at=end,
                )
            )

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "ext-1"}
                ]
            },
        )

        assert response.status_code == 200
        [snapshot] = response.json()
        assert snapshot["count"] == 2
        assert snapshot["last"] == 7
        assert snapshot["last_at"] == to_epoch_microseconds(last_at)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_meter_usage_and_confirm(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[visitors]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        assert h_alice is not None
        assert h_bob is not None
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        bucket_end = bucket_start + timedelta(minutes=5)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="ext-1",
            external_id="evt-1",
            timestamp=bucket_start + timedelta(seconds=10),
            ingested_at=bucket_start + timedelta(seconds=10),
            metadata={"visitor": "alice"},
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="ext-1",
                bucket_start=bucket_start,
                bucket_end=bucket_end,
                count=2,
                sum=Decimal(0),
                hashes=sorted([h_alice, h_bob]),
                synced_at=bucket_end,
            )
        )

        usage_response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {
                        "reducer_id": str(reducer.id),
                        "external_customer_id": "ext-1",
                    }
                ]
            },
        )
        assert usage_response.status_code == 200
        [snapshot] = usage_response.json()
        assert snapshot["count"] == 2
        assert snapshot["unique_hashes"] == encode_unique_hashes(
            sorted([h_alice, h_bob])
        )

        confirm_response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "ext-1",
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["evt-1", "missing"],
            },
        )
        assert confirm_response.status_code == 200
        confirmation = confirm_response.json()
        assert confirmation["ids"] == ["evt-1"]
        assert confirmation["snapshot"]["unique_hashes"] == encode_unique_hashes(
            sorted([h_alice, h_bob])
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_unique_meter_usage_warns_on_high_cardinality_snapshot(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            "reducer_unique_meters_enabled": True,
        }
        await save_fixture(organization)
        visitors = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Visitors",
            aggregation=UniqueAggregation(property="visitor"),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[visitors]
        )
        h_alice = hash_unique_value("alice")
        h_bob = hash_unique_value("bob")
        assert h_alice is not None
        assert h_bob is not None
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        bucket_end = bucket_start + timedelta(minutes=5)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="ext-1",
                bucket_start=bucket_start,
                bucket_end=bucket_end,
                count=2,
                sum=Decimal(0),
                hashes=sorted([h_alice, h_bob]),
                synced_at=bucket_end,
            )
        )

        mocker.patch("polar.outpost.service.UNIQUE_SNAPSHOT_WARN_HASHES", 2)
        log_warning = mocker.patch("polar.outpost.service.log.warning")

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {
                        "reducer_id": str(reducer.id),
                        "external_customer_id": "ext-1",
                    }
                ]
            },
        )
        assert response.status_code == 200
        log_warning.assert_called_once_with(
            "High-cardinality unique outpost snapshot",
            organization_id=str(organization.id),
            reducer_id=str(reducer.id),
            unique_hash_count=2,
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_split_bucket(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        # A seal split the bucket: only its first half is synced, so the snapshot's
        # cold usage stops there and only the events before the split count.
        split_at = bucket_start + timedelta(minutes=2)
        for interval_start, interval_end, synced_at in (
            (bucket_start, split_at, split_at),
            (split_at, bucket_start + timedelta(minutes=5), None),
        ):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id="alice",
                    bucket_start=interval_start,
                    bucket_end=interval_end,
                    count=1,
                    sum=Decimal(1),
                    min=Decimal(1),
                    max=Decimal(1),
                    synced_at=synced_at,
                )
            )
        for external_id, timestamp in (
            ("early", bucket_start + timedelta(minutes=1)),
            ("late", bucket_start + timedelta(minutes=3)),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                timestamp=timestamp,
                ingested_at=timestamp,
                external_customer_id="alice",
                external_id=external_id,
            )

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["early", "late"],
            },
        )

        assert response.status_code == 200
        confirmation = response.json()
        assert confirmation["ids"] == ["early"]
        assert confirmation["snapshot"]["cold_until"] == to_epoch_microseconds(
            bucket_start
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_bucket_not_synced(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        bucket_start = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=bucket_start + timedelta(seconds=1),
            ingested_at=bucket_start + timedelta(seconds=1),
            external_customer_id="alice",
            external_id="ingested",
        )

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["ingested"],
            },
        )

        # Nothing synced, so nothing confirmed: the snapshot leaves the bucket hot, where
        # the local copy counts the event, pending or not.
        assert response.status_code == 200
        confirmation = response.json()
        assert confirmation["ids"] == []
        assert confirmation["snapshot"]["cold_until"] <= to_epoch_microseconds(
            bucket_start
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_event_ingested_after_its_bucket_closed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        synced_end = await _save_synced_bucket(
            save_fixture, organization, reducer, "alice", 1
        )
        # Ingest adds an event of a closed bucket to its row at once, and no sync
        # visits that bucket again: the snapshot counts the event, so it is confirmed.
        bucket_start = synced_end - timedelta(minutes=20)
        event = await create_event(
            save_fixture,
            organization=organization,
            timestamp=bucket_start + timedelta(seconds=1),
            external_customer_id="alice",
            external_id="late",
        )
        await reducer_service.rollup(session, redis, organization.id, [event])
        await session.flush()

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "bucket_start": to_epoch_microseconds(bucket_start),
                "ids": ["late"],
            },
        )

        assert response.status_code == 200
        confirmation = response.json()
        assert confirmation["snapshot"]["cold_until"] == to_epoch_microseconds(
            synced_end
        )
        assert confirmation["snapshot"]["count"] == 2
        assert confirmation["ids"] == ["late"]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_bucket_start_out_of_range(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "bucket_start": 10**24,
                "ids": ["event"],
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_too_many_ids(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(uuid.uuid4()),
                "external_customer_id": "alice",
                "bucket_start": 0,
                "ids": [f"event-{index}" for index in range(1001)],
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_get_cold_usage_out_of_order_sync_skips_earlier_unsynced_bucket(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b0",
            timestamp=b0 + timedelta(seconds=10),
            ingested_at=b0 + timedelta(seconds=10),
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )
        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_sync_bucket_catches_up_earlier_staged_event(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await save_fixture(
            StagedEvent(
                organization_id=organization.id,
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=b0 + timedelta(seconds=10),
                ingested_at=b0 + timedelta(seconds=10),
                external_customer_id="alice",
                external_id="staged-b0",
                user_metadata={},
            )
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )
        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_sync_bucket_ignores_other_reducer_earlier_events(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        from polar.meter.filter import (
            Filter,
            FilterClause,
            FilterConjunction,
            FilterOperator,
        )

        other_meter = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Other Meter",
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name",
                        operator=FilterOperator.eq,
                        value="other_event",
                    )
                ],
            ),
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        await create_reducer(
            save_fixture, organization=organization, meters=[other_meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="other-b0",
            name="other_event",
            timestamp=b0 + timedelta(seconds=10),
            ingested_at=b0 + timedelta(seconds=10),
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )
        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 1

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_sync_bucket_catches_up_unsynced_split_bucket_half(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        split_at = b0 + timedelta(minutes=2)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="alice",
                bucket_start=b0,
                bucket_end=split_at,
                count=0,
                sum=Decimal(0),
                sealed_at=split_at,
                synced_at=split_at,
            )
        )
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="alice",
                bucket_start=split_at,
                bucket_end=b1,
                count=0,
                sum=Decimal(0),
                synced_at=None,
            )
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b0-second-half",
            timestamp=split_at + timedelta(seconds=10),
            ingested_at=split_at + timedelta(seconds=10),
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b0)
        assert external["count"] == 0

        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_late_event_in_empty_earlier_bucket_keeps_cold_until_monotonic(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )
        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 1

        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducer,
                external_customer_id="alice",
                bucket_start=b0,
                bucket_end=b1,
                count=1,
                sum=Decimal(1),
                min=Decimal(1),
                max=Decimal(1),
                synced_at=None,
            )
        )

        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_sync_bucket_steady_state_skips_catchup(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
        mocker: MockerFixture,
    ) -> None:
        from polar.reducer.bucket_repository import ReducerBucketRepository

        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=15)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b0",
            timestamp=b0 + timedelta(seconds=10),
            ingested_at=b0 + timedelta(seconds=10),
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="alice",
            external_id="evt-b1",
            timestamp=b1 + timedelta(seconds=10),
            ingested_at=b1 + timedelta(seconds=10),
        )
        await reducer_service.sync_bucket(session, reducer.id, b0, None, "alice")
        await session.flush()

        spy = mocker.spy(ReducerBucketRepository, "get_bucket_starts_with_events")
        await reducer_service.sync_bucket(session, reducer.id, b1, None, "alice")
        await session.flush()

        spy.assert_not_called()
        response = await client.post(
            "/v1/outpost/meter-usage",
            json={
                "identities": [
                    {"reducer_id": str(reducer.id), "external_customer_id": "alice"}
                ]
            },
        )
        assert response.status_code == 200
        [external] = response.json()
        assert external["cold_until"] == to_epoch_microseconds(b2)
        assert external["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_multiple_buckets(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        b1 = b0 + timedelta(minutes=5)
        b2 = b1 + timedelta(minutes=5)
        for bucket_start, bucket_end in ((b0, b1), (b1, b2)):
            await save_fixture(
                ReducerBucket(
                    organization=organization,
                    reducer=reducer,
                    external_customer_id="alice",
                    bucket_start=bucket_start,
                    bucket_end=bucket_end,
                    count=1,
                    sum=Decimal(1),
                    min=Decimal(1),
                    max=Decimal(1),
                    synced_at=bucket_end,
                )
            )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=b0 + timedelta(seconds=1),
            external_customer_id="alice",
            external_id="evt-0",
        )
        await create_event(
            save_fixture,
            organization=organization,
            timestamp=b1 + timedelta(seconds=1),
            external_customer_id="alice",
            external_id="evt-1",
        )

        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "buckets": [
                    {
                        "bucket_start": to_epoch_microseconds(b0),
                        "ids": ["evt-0", "miss-0"],
                    },
                    {
                        "bucket_start": to_epoch_microseconds(b1),
                        "ids": ["evt-1", "miss-1"],
                    },
                ],
            },
        )
        assert response.status_code == 200
        confirmation = response.json()
        assert confirmation["buckets"] == [
            {"bucket_start": to_epoch_microseconds(b0), "ids": ["evt-0"]},
            {"bucket_start": to_epoch_microseconds(b1), "ids": ["evt-1"]},
        ]
        assert confirmation["snapshot"]["cold_until"] == to_epoch_microseconds(b2)
        assert confirmation["snapshot"]["count"] == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_multiple_buckets_too_many_ids(
        self, client: httpx2.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(uuid.uuid4()),
                "external_customer_id": "alice",
                "buckets": [
                    {"bucket_start": 0, "ids": [f"a-{i}" for i in range(600)]},
                    {
                        "bucket_start": 300_000_000,
                        "ids": [f"b-{i}" for i in range(401)],
                    },
                ],
            },
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_multiple_buckets_returns_empty_ids_when_unmatched(
        self,
        save_fixture: SaveFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        b0 = get_reducer_bucket_start(utc_now()) - timedelta(minutes=30)
        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(reducer.id),
                "external_customer_id": "alice",
                "buckets": [
                    {
                        "bucket_start": to_epoch_microseconds(b0),
                        "ids": ["missing"],
                    }
                ],
            },
        )
        assert response.status_code == 200
        assert response.json()["buckets"] == [
            {"bucket_start": to_epoch_microseconds(b0), "ids": []}
        ]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_multiple_buckets_rejects_empty_bucket_ids(
        self, client: httpx2.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(uuid.uuid4()),
                "external_customer_id": "alice",
                "buckets": [{"bucket_start": 0, "ids": []}],
            },
        )
        assert response.status_code == 422

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_confirm_multiple_buckets_too_many_buckets(
        self, client: httpx2.AsyncClient
    ) -> None:
        response = await client.post(
            "/v1/outpost/confirm",
            json={
                "reducer_id": str(uuid.uuid4()),
                "external_customer_id": "alice",
                "buckets": [
                    {"bucket_start": i * 300_000_000, "ids": [f"e-{i}"]}
                    for i in range(101)
                ],
            },
        )
        assert response.status_code == 422


def _export_request(**attributes: str) -> ExportTraceServiceRequest:
    request = ExportTraceServiceRequest()
    resource_spans = request.resource_spans.add()
    for key, value in attributes.items():
        resource_spans.resource.attributes.add(
            key=key, value=AnyValue(string_value=value)
        )
    return request


@pytest.mark.anyio
class TestTelemetry:
    async def test_anonymous(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/telemetry",
            content=_export_request().SerializeToString(),
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.events_read})
    )
    async def test_insufficient_scope(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/telemetry",
            content=_export_request().SerializeToString(),
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"
        assert response.json()["error_description"].endswith(
            "Any of these scopes grants access: events:write."
        )
        assert 'scope="events:write"' in response.headers["WWW-Authenticate"]

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_invalid_body(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/telemetry",
            content=b"not protobuf",
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 400

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_forwards_with_organization(
        self,
        mocker: MockerFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        forward_mock = mocker.patch(
            "polar.outpost.service.logfire.forward_export_request",
            return_value=ForwardExportRequestResponse(
                status_code=200,
                headers={"Content-Type": "application/x-protobuf"},
                content=b"",
            ),
        )

        response = await client.post(
            "/v1/outpost/telemetry",
            content=_export_request(
                **{"polar.organization_id": "spoofed", "service.name": "other"}
            ).SerializeToString(),
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 200
        forwarded = ExportTraceServiceRequest()
        forwarded.ParseFromString(forward_mock.call_args.kwargs["body"])
        attributes = {
            attribute.key: attribute.value.string_value
            for attribute in forwarded.resource_spans[0].resource.attributes
        }
        assert attributes == {
            "polar.organization_id": str(organization.id),
            "service.name": "outpost",
            "deployment.environment.name": "testing",
        }
        assert forward_mock.call_args.kwargs["path"] == "/v1/traces"


def _metrics_request(**attributes: str) -> ExportMetricsServiceRequest:
    request = ExportMetricsServiceRequest()
    resource_metrics = request.resource_metrics.add()
    for key, value in attributes.items():
        resource_metrics.resource.attributes.add(
            key=key, value=AnyValue(string_value=value)
        )
    return request


@pytest.mark.anyio
class TestTelemetryMetrics:
    async def test_anonymous(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/telemetry/metrics",
            content=_metrics_request().SerializeToString(),
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_invalid_body(self, client: httpx2.AsyncClient) -> None:
        response = await client.post(
            "/v1/outpost/telemetry/metrics",
            content=b"not protobuf",
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 400

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_forwards_with_organization(
        self,
        mocker: MockerFixture,
        client: httpx2.AsyncClient,
        organization: Organization,
    ) -> None:
        forward_mock = mocker.patch(
            "polar.outpost.service.logfire.forward_export_request",
            return_value=ForwardExportRequestResponse(
                status_code=200,
                headers={"Content-Type": "application/x-protobuf"},
                content=b"",
            ),
        )

        response = await client.post(
            "/v1/outpost/telemetry/metrics",
            content=_metrics_request(
                **{"polar.organization_id": "spoofed", "service.name": "other"}
            ).SerializeToString(),
            headers={"Content-Type": "application/x-protobuf"},
        )

        assert response.status_code == 200
        forwarded = ExportMetricsServiceRequest()
        forwarded.ParseFromString(forward_mock.call_args.kwargs["body"])
        attributes = {
            attribute.key: attribute.value.string_value
            for attribute in forwarded.resource_metrics[0].resource.attributes
        }
        assert attributes == {
            "polar.organization_id": str(organization.id),
            "service.name": "outpost",
            "deployment.environment.name": "testing",
        }
        assert forward_mock.call_args.kwargs["path"] == "/v1/metrics"
