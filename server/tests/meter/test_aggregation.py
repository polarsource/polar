import json
import pathlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from polar.kit.time_queries import TimeInterval
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.meter.schemas import MeterQuantitiesParams
from polar.meter.service import meter as meter_service
from polar.models import Event, Organization
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event, create_meter

SDK_VECTORS = json.loads(
    (
        pathlib.Path(__file__).parents[3] / "sdk/generator/fixtures/unique_hashes.json"
    ).read_text()
)


def test_strip_metadata_prefix() -> None:
    aggregation = PropertyAggregation(
        func=AggregationFunction.sum, property="metadata.property"
    )
    assert aggregation.property == "property"


@pytest.mark.parametrize(
    "property",
    ["a.b.c.d.e.f", "a" * 256, ".".join(["a"] * 500)],
)
def test_property_bounds(property: str) -> None:
    with pytest.raises(ValidationError):
        PropertyAggregation(func=AggregationFunction.sum, property=property)
    with pytest.raises(ValidationError):
        UniqueAggregation(property=property)
    with pytest.raises(ValidationError):
        LastAggregation(func=AggregationFunction.last, property=property)


@pytest.mark.parametrize(
    ("aggregation", "expected_summable"),
    [
        (CountAggregation(), True),
        (PropertyAggregation(func=AggregationFunction.sum, property="tokens"), True),
        (PropertyAggregation(func=AggregationFunction.max, property="tokens"), False),
        (PropertyAggregation(func=AggregationFunction.min, property="tokens"), False),
        (PropertyAggregation(func=AggregationFunction.avg, property="tokens"), False),
        (UniqueAggregation(property="user_id"), False),
        (LastAggregation(func=AggregationFunction.last, property="seats"), False),
    ],
    ids=["count", "sum", "max", "min", "avg", "unique", "last"],
)
def test_aggregation_is_summable(
    aggregation: Aggregation, expected_summable: bool
) -> None:
    assert aggregation.is_summable() is expected_summable


async def _get_aggregation_result(
    session: AsyncSession, aggregation: Aggregation
) -> float:
    statement = select(func.coalesce(aggregation.get_sql_column(Event), 0.0)).where(
        aggregation.get_sql_clause(Event)
    )
    result = await session.execute(statement)
    return result.scalar_one()


@pytest.mark.anyio
class TestPropertyAggregation:
    async def test_nested_property_path(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Test that dot-notation paths traverse nested metadata."""
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"_llm": {"total_tokens": 100}},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"_llm": {"total_tokens": 200}},
            ),
        ]

        aggregation = PropertyAggregation(
            func=AggregationFunction.sum, property="_llm.total_tokens"
        )

        assert await _get_aggregation_result(session, aggregation) == 300.0

    async def test_floating_number_property(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": 1.5},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": 1.5},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": 1},
            ),
        ]

        aggregation = PropertyAggregation(
            func=AggregationFunction.sum, property="metadata.property"
        )

        assert await _get_aggregation_result(session, aggregation) == 4.0

    async def test_non_numeric_metadata(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": 1.5},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": 1.5},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"property": "hello"},
            ),
        ]

        aggregation = PropertyAggregation(
            func=AggregationFunction.sum, property="metadata.property"
        )

        assert await _get_aggregation_result(session, aggregation) == 3.0

    async def test_non_numeric_field(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
            ),
        ]

        aggregation = PropertyAggregation(func=AggregationFunction.sum, property="name")

        assert await _get_aggregation_result(session, aggregation) == 0.0

    async def test_unique(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={
                    "value": "ID_1",
                },
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={
                    "value": "ID_1",
                },
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={
                    "value": "ID_1",
                },
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={
                    "value": "ID_2",
                },
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={
                    "value": "ID_3",
                },
            ),
        ]

        aggregation = UniqueAggregation(
            func=AggregationFunction.unique, property="value"
        )

        assert await _get_aggregation_result(session, aggregation) == 3.0


@pytest.mark.anyio
class TestLastAggregation:
    async def test_orders_by_timestamp_then_ingested_at(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        base = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        later = base + timedelta(minutes=2)
        for ts, ingested, seats in (
            (later, later, 10),
            (base, later + timedelta(seconds=10), 100),
            (later, later + timedelta(seconds=1), 42),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                timestamp=ts,
                ingested_at=ingested,
                metadata={"seats": seats},
            )

        assert await _get_aggregation_result(
            session, LastAggregation(func=AggregationFunction.last, property="seats")
        ) == Decimal(42)

    async def test_zero_overwrites_positive_and_ignores_non_numeric(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        base = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        for offset, val in ((0, 10), (10, 0), (20, "bad"), (30, True)):
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                timestamp=base + timedelta(seconds=offset),
                metadata={"_usage": {"seats": val}},
            )

        assert await _get_aggregation_result(
            session,
            LastAggregation(func=AggregationFunction.last, property="_usage.seats"),
        ) == Decimal(0)

    async def test_filterable_fields(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        ts = datetime(2026, 10, 7, 12, 5, tzinfo=UTC)
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            timestamp=ts,
        )

        assert await _get_aggregation_result(
            session,
            LastAggregation(func=AggregationFunction.last, property="timestamp"),
        ) == Decimal(int(ts.timestamp()))
        assert (
            await _get_aggregation_result(
                session, LastAggregation(func=AggregationFunction.last, property="name")
            )
            == 0.0
        )

    def test_customer_aggregation_function_rejects_last(self) -> None:
        base = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        with pytest.raises(ValidationError):
            MeterQuantitiesParams.model_validate(
                {
                    "start_timestamp": base,
                    "end_timestamp": base + timedelta(days=1),
                    "interval": TimeInterval.day,
                    "customer_aggregation_function": "last",
                }
            )

    async def test_meter_quantities_and_quantity(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        day1 = datetime(2026, 10, 7, 0, 0, tzinfo=UTC)
        day2 = day1 + timedelta(days=1)
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(
                func=AggregationFunction.last, property="seats"
            ),
        )
        for ext_id, ts, seats in (
            ("cust_1", day1 + timedelta(hours=1), 10),
            ("cust_1", day1 + timedelta(hours=2), 20),
            ("cust_2", day1 + timedelta(hours=3), 5),
            ("cust_1", day2 + timedelta(hours=1), 7),
        ):
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id=ext_id,
                timestamp=ts,
                ingested_at=ts,
                metadata={"seats": seats},
            )

        quantities = await meter_service.get_quantities(
            session,
            meter,
            start_timestamp=day1,
            end_timestamp=day2 + timedelta(hours=23),
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
        )
        assert [q.quantity for q in quantities.quantities] == [5.0, 7.0]
        assert quantities.total == 7.0

        summed = await meter_service.get_quantities(
            session,
            meter,
            start_timestamp=day1,
            end_timestamp=day2 + timedelta(hours=23),
            interval=TimeInterval.day,
            timezone=ZoneInfo("UTC"),
            customer_aggregation_function=AggregationFunction.sum,
        )
        assert [q.quantity for q in summed.quantities] == [25.0, 7.0]
        assert summed.total == 7.0

        quantity = await meter_service.get_quantity(
            session,
            meter,
            select(Event).where(Event.organization_id == organization.id),
        )
        assert quantity == 7.0


class TestAggregationMatches:
    def test_count_always_matches(self, organization: Organization) -> None:
        agg = CountAggregation()
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert agg.matches(event) is True

    def test_property_matches_number(self, organization: Organization) -> None:
        agg = PropertyAggregation(func=AggregationFunction.sum, property="amount")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"amount": 100},
        )
        assert agg.matches(event) is True

    def test_property_not_matches_string(self, organization: Organization) -> None:
        agg = PropertyAggregation(func=AggregationFunction.sum, property="amount")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"amount": "invalid"},
        )
        assert agg.matches(event) is False

    def test_property_not_matches_boolean(self, organization: Organization) -> None:
        agg = PropertyAggregation(func=AggregationFunction.sum, property="amount")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"amount": True},
        )
        assert agg.matches(event) is False

    def test_property_not_matches_missing(self, organization: Organization) -> None:
        agg = PropertyAggregation(func=AggregationFunction.sum, property="amount")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert agg.matches(event) is False

    def test_unique_always_matches(self, organization: Organization) -> None:
        agg = UniqueAggregation(property="user_id")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert agg.matches(event) is True

    def test_property_matches_nested_number(self, organization: Organization) -> None:
        agg = PropertyAggregation(
            func=AggregationFunction.sum, property="_llm.total_tokens"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_llm": {"total_tokens": 100}},
        )
        assert agg.matches(event) is True

    def test_property_not_matches_nested_missing(
        self, organization: Organization
    ) -> None:
        agg = PropertyAggregation(
            func=AggregationFunction.sum, property="_llm.total_tokens"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_llm": {"other_field": 100}},
        )
        assert agg.matches(event) is False


class TestPropertyAggregationGetValue:
    def test_decimal_before_database_round_trip(
        self, organization: Organization
    ) -> None:
        agg = PropertyAggregation(func=AggregationFunction.sum, property="_cost.amount")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_cost": {"amount": Decimal("0.25"), "currency": "usd"}},
        )
        assert agg.get_value(event) == 0.25


class TestLastAggregationGetValue:
    @pytest.mark.parametrize(
        ("metadata", "expected"),
        [
            ({"seats": 0}, 0),
            ({"seats": 15}, 15),
            ({"seats": 1.5}, 1.5),
            ({"seats": Decimal("2.5")}, 2.5),
            ({"seats": "10"}, None),
            ({"seats": True}, None),
            ({"seats": False}, None),
            ({"seats": None}, None),
            ({"seats": float("nan")}, None),
            ({"seats": float("inf")}, None),
            ({"seats": float("-inf")}, None),
            ({"seats": Decimal("NaN")}, None),
            ({"seats": Decimal("Infinity")}, None),
            ({}, None),
        ],
    )
    def test_numeric_matching(
        self,
        organization: Organization,
        metadata: dict[str, object],
        expected: int | float | None,
    ) -> None:
        agg = LastAggregation(func=AggregationFunction.last, property="seats")
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata=metadata,
        )
        assert agg.get_value(event) == expected
        assert agg.matches(event) is (expected is not None)

    def test_filterable_fields(self, organization: Organization) -> None:
        ts = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            timestamp=ts,
            user_metadata={},
        )
        assert LastAggregation(
            func=AggregationFunction.last, property="timestamp"
        ).get_value(event) == int(ts.timestamp())
        assert (
            LastAggregation(
                func=AggregationFunction.last, property="timestamp"
            ).matches(event)
            is True
        )
        assert (
            LastAggregation(func=AggregationFunction.last, property="name").get_value(
                event
            )
            is None
        )
        assert (
            LastAggregation(func=AggregationFunction.last, property="name").matches(
                event
            )
            is False
        )


@pytest.mark.anyio
class TestUniqueHashing:
    @pytest.mark.parametrize(
        ("property_path", "metadata", "raw_value"),
        [
            ("value", {"value": "user_123"}, "user_123"),
            ("value", {"value": ""}, ""),
            ("value", {"value": "1"}, "1"),
            ("value", {"value": "true"}, "true"),
            ("value", {"value": "héllo🚀"}, "héllo🚀"),
            (
                "value",
                {"value": 'quote"\\slash\nline\ttab'},
                'quote"\\slash\nline\ttab',
            ),
            ("value", {"value": "x" * 500}, "x" * 500),
            ("value", {"value": 1}, 1),
            ("value", {"value": 1.0}, 1.0),
            ("value", {"value": 1.5}, 1.5),
            ("value", {"value": -1}, -1),
            ("value", {"value": -1.0}, -1.0),
            ("value", {"value": -1.5}, -1.5),
            ("value", {"value": -0.0001}, -0.0001),
            ("value", {"value": 100}, 100),
            ("value", {"value": 1e2}, 1e2),
            ("value", {"value": 1e-12}, 1e-12),
            ("value", {"value": 1e-20}, 1e-20),
            ("value", {"value": 1e20}, 1e20),
            ("value", {"value": 0.1}, 0.1),
            ("value", {"value": 0.1 + 0.2}, 0.1 + 0.2),
            ("value", {"value": 9007199254740993}, 9007199254740993),
            (
                "value",
                {"value": 12345678901234567890123456789},
                12345678901234567890123456789,
            ),
            ("value", {"value": 0}, 0),
            ("value", {"value": -0.0}, -0.0),
            ("value", {"value": True}, True),
            ("value", {"value": False}, False),
            ("_llm.model", {"_llm": {"model": "gpt-4"}}, "gpt-4"),
        ],
    )
    async def test_python_and_sql_hash_parity(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        property_path: str,
        metadata: dict[str, object],
        raw_value: object,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata=metadata,
        )
        agg = UniqueAggregation(property=property_path)

        python_hash = agg.get_value(event)
        assert python_hash is not None
        assert python_hash == hash_unique_value(raw_value)

        sql_hash = (
            await session.execute(
                select(agg.get_sql_hash(Event)).where(
                    Event.id == event.id,
                    agg.get_unique_sql_clause(Event),
                )
            )
        ).scalar_one()

        assert sql_hash == python_hash

    @pytest.mark.parametrize("vector", SDK_VECTORS)
    def test_sdk_vectors(self, vector: dict[str, object]) -> None:
        unique_hash = hash_unique_value(vector["value"])
        assert (unique_hash.hex if unique_hash else None) == vector["hash"]

    @pytest.mark.parametrize("vector", SDK_VECTORS)
    async def test_sql_sdk_vectors(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        vector: dict[str, object],
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"value": vector["value"]},
        )
        agg = UniqueAggregation(property="value")

        sql_hash = (
            await session.execute(
                select(agg.get_sql_hash(Event)).where(
                    Event.id == event.id,
                    agg.get_unique_sql_clause(Event),
                )
            )
        ).scalar_one_or_none()

        assert (sql_hash.hex if sql_hash else None) == vector["hash"]

    def test_canonical_equivalence_and_type_separation(self) -> None:
        assert hash_unique_value(1) == hash_unique_value(1.0)
        assert hash_unique_value(-1) == hash_unique_value(-1.0)
        assert hash_unique_value(100) == hash_unique_value(1e2)
        assert hash_unique_value(0) == hash_unique_value(-0.0)

        assert hash_unique_value("1") != hash_unique_value(1)
        assert hash_unique_value("true") != hash_unique_value(True)
        assert hash_unique_value(1) != hash_unique_value(True)
        assert hash_unique_value(0) != hash_unique_value(False)
        assert hash_unique_value(12345678901234567890123456789) != hash_unique_value(
            12345678901234567890123456790
        )

    def test_decimal_context_precision_does_not_affect_hash(self) -> None:
        large_int = 12345678901234567890123456789
        expected = hash_unique_value(large_int)
        with localcontext() as ctx:
            ctx.prec = 5
            assert hash_unique_value(large_int) == expected
            assert hash_unique_value(Decimal("123456789.12345678900")) == (
                hash_unique_value(Decimal("123456789.123456789"))
            )

    @pytest.mark.parametrize(
        "metadata",
        [
            {},
            {"value": None},
            {"value": {"nested": "obj"}},
            {"value": ["a", "b"]},
        ],
    )
    async def test_skips_missing_null_and_non_scalar_values(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        metadata: dict[str, object],
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata=metadata,
        )
        agg = UniqueAggregation(property="value")

        assert agg.get_value(event) is None
        row = (
            await session.execute(
                select(Event.id).where(
                    Event.id == event.id,
                    agg.get_unique_sql_clause(Event),
                )
            )
        ).scalar_one_or_none()
        assert row is None
