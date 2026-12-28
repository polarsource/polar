import json
import pathlib
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from polar.kit.utils import utc_now
from polar.kit.versioning import api_version_context
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    AggregationTypeAdapter,
    CountAggregation,
    LastAggregation,
    PropertyAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import Event, Organization
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from polar.reducer.strategies import get_strategy
from polar.version import V2026_10, V2027_01
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event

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
        LastAggregation(property=property)


@pytest.mark.parametrize(
    ("aggregation", "expected_summable"),
    [
        (CountAggregation(), True),
        (PropertyAggregation(func=AggregationFunction.sum, property="tokens"), True),
        (PropertyAggregation(func=AggregationFunction.max, property="tokens"), False),
        (PropertyAggregation(func=AggregationFunction.min, property="tokens"), False),
        (PropertyAggregation(func=AggregationFunction.avg, property="tokens"), False),
        (UniqueAggregation(property="user_id"), False),
        (LastAggregation(property="seats"), False),
    ],
    ids=["count", "sum", "max", "min", "avg", "unique", "last"],
)
def test_aggregation_is_summable(
    aggregation: Aggregation, expected_summable: bool
) -> None:
    assert aggregation.is_summable() is expected_summable


async def _get_aggregation_result(
    session: AsyncSession,
    aggregation: CountAggregation | PropertyAggregation | UniqueAggregation,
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


class TestPropertyStrategyExtract:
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
        assert get_strategy(agg).extract(agg, event) == Decimal("0.25")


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


@pytest.mark.anyio
class TestLastAggregation:
    def test_strategy_extract(self, organization: Organization) -> None:
        agg = LastAggregation(property="_cost.amount")
        strategy = get_strategy(agg)
        assert agg.is_summable() is False

        matching = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_cost": {"amount": Decimal("0.25")}},
        )
        assert strategy.extract(agg, matching) == 0.25

        zero = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_cost": {"amount": 0}},
        )
        assert strategy.extract(agg, zero) == 0

        invalid_cases: list[dict[str, object]] = [
            {"_cost": {"amount": "42"}},
            {"_cost": {"amount": True}},
            {"_cost": {}},
            {},
        ]
        for invalid in invalid_cases:
            event = Event(
                name="test",
                organization_id=organization.id,
                source=EventSource.user,
                user_metadata=invalid,
            )
            assert strategy.extract(agg, event) is None

    async def test_sql_clause_and_jsonb_value(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        agg = LastAggregation(property="seats")
        numeric = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"seats": 12.5},
        )
        zero = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"seats": 0},
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"seats": "not_a_number"},
        )
        await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"seats": True},
        )

        rows = (
            await session.execute(
                select(Event.id, agg.get_sql_jsonb_value(Event)).where(
                    Event.organization_id == organization.id,
                    agg.get_sql_clause(Event),
                )
            )
        ).all()
        assert dict(rows) == {numeric.id: 12.5, zero.id: 0}

    def test_timestamp_property(self, organization: Organization) -> None:
        agg = LastAggregation(property="timestamp")
        now = utc_now()
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            timestamp=now,
            user_metadata={},
        )
        assert get_strategy(agg).extract(agg, event) == int(now.timestamp())

    def test_schema_gated_to_v2027_01(self) -> None:
        with api_version_context(V2026_10):
            schema_old = AggregationTypeAdapter.json_schema()
        assert "LastAggregation" not in schema_old.get("$defs", {})

        with api_version_context(V2027_01):
            schema_new = AggregationTypeAdapter.json_schema()
        assert "LastAggregation" in schema_new.get("$defs", {})
