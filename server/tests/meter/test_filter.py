from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from polar.event.repository import EventRepository
from polar.kit.utils import utc_now
from polar.meter.filter import (
    Filter,
    FilterClause,
    FilterConjunction,
    FilterIndex,
    FilterOperator,
)
from polar.models import Event, Organization
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event


def test_strip_metadata_prefix() -> None:
    filter = Filter(
        conjunction=FilterConjunction.and_,
        clauses=[
            FilterClause(
                property="metadata.property", operator=FilterOperator.eq, value="value"
            )
        ],
    )

    clause = filter.clauses[0]
    assert isinstance(clause, FilterClause)
    assert clause.property == "property"


class TestFilterClauseValueValidation:
    """Test validation of FilterClause.value field to prevent database overflow."""

    @pytest.mark.parametrize(
        "value",
        [
            2147483647,  # max valid int32
            -2147483648,  # min valid int32
            123,  # normal value
            0,  # zero
        ],
    )
    def test_valid_integer_values(self, value: int) -> None:
        """Test that valid integers within int32 range are accepted."""
        clause = FilterClause(property="test", operator=FilterOperator.eq, value=value)
        assert clause.value == value

    @pytest.mark.parametrize(
        "value",
        [
            2147483648,  # too large
            -2147483649,  # too small
            9999999999999999,  # extremely large
        ],
    )
    def test_invalid_integer_values(self, value: int) -> None:
        """Test that integers outside int32 range are rejected."""
        with pytest.raises(ValidationError):
            FilterClause(property="test", operator=FilterOperator.eq, value=value)

    @pytest.mark.parametrize(
        "value",
        [
            "short",  # normal string
            "a" * 1000,  # max length string
            "",  # empty string
            "test@example.com",  # email format
            "https://example.com/path",  # URL format
        ],
    )
    def test_valid_string_values(self, value: str) -> None:
        """Test that valid strings within length limit are accepted."""
        clause = FilterClause(property="test", operator=FilterOperator.eq, value=value)
        assert clause.value == value

    @pytest.mark.parametrize(
        "value",
        [
            "a" * 1001,  # exceeds max length by 1
            "a" * 2000,  # significantly exceeds max length
            "a" * 10000,  # extremely long string
        ],
    )
    def test_invalid_string_values(self, value: str) -> None:
        """Test that strings exceeding length limit are rejected."""
        with pytest.raises(ValidationError):
            FilterClause(property="test", operator=FilterOperator.eq, value=value)


class TestFilterClausePropertyValidation:
    @pytest.mark.parametrize(
        "property",
        [
            "a.b.c.d.e",
            "metadata.a.b.c.d.e",
            "a" * 255,
        ],
    )
    def test_valid(self, property: str) -> None:
        FilterClause(property=property, operator=FilterOperator.eq, value="x")

    @pytest.mark.parametrize(
        "property",
        [
            "a.b.c.d.e.f",
            "a" * 256,
            ".".join(["a"] * 500),
        ],
    )
    def test_invalid(self, property: str) -> None:
        with pytest.raises(ValidationError):
            FilterClause(property=property, operator=FilterOperator.eq, value="x")


@pytest.mark.anyio
class TestFilter:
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
                metadata={"_llm": {"model": "gpt-4"}},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"_llm": {"model": "gpt-3.5"}},
            ),
        ]

        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(
                    property="_llm.model", operator=FilterOperator.eq, value="gpt-4"
                )
            ],
        )

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert len(matching_events) == 1
        assert matching_events[0].id == events[0].id

    async def test_timestamp_clause(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        now = utc_now()
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                timestamp=now - timedelta(days=1),
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                timestamp=now,
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                timestamp=now + timedelta(days=1),
            ),
        ]

        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(
                    property="timestamp",
                    operator=FilterOperator.lt,
                    value=int(now.timestamp()),
                )
            ],
        )

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert len(matching_events) == 1
        assert matching_events[0].id == events[0].id

    @pytest.mark.parametrize(
        ("operator", "value", "matching"),
        [
            (FilterOperator.like, "1", ["1"]),
            (FilterOperator.not_like, "1", ["True", "other"]),
            (FilterOperator.like, 1, []),
            (FilterOperator.not_like, 1, []),
            (FilterOperator.like, True, []),
            (FilterOperator.not_like, True, []),
        ],
    )
    async def test_like_matches_strings_only(
        self,
        operator: FilterOperator,
        value: str | int | bool,
        matching: list[str],
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"value": metadata_value},
            )
            for metadata_value in (1, True, "1", "True", "other")
        ]
        clause = FilterClause(property="value", operator=operator, value=value)

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(clause.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert (
            sorted(str(event.user_metadata["value"]) for event in matching_events)
            == matching
        )
        assert (
            sorted(
                str(event.user_metadata["value"])
                for event in events
                if clause.matches(event)
            )
            == matching
        )

    @pytest.mark.parametrize(
        ("operator", "value"),
        [(FilterOperator.like, 345), (FilterOperator.not_like, 999)],
    )
    async def test_like_on_timestamp_matches_nothing(
        self,
        operator: FilterOperator,
        value: int,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            timestamp=datetime.fromtimestamp(1234567890, tz=UTC),
        )
        clause = FilterClause(property="timestamp", operator=operator, value=value)

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(clause.get_sql_clause(Event))

        assert await repository.get_all(statement) == []
        assert clause.matches(event) is False

    @pytest.mark.parametrize("operator", [FilterOperator.eq, FilterOperator.ne])
    async def test_boolean_timestamp_matches_nothing(
        self,
        operator: FilterOperator,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            timestamp=datetime.fromtimestamp(1, tz=UTC),
        )
        clause = FilterClause(property="timestamp", operator=operator, value=True)

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(clause.get_sql_clause(Event))

        assert await repository.get_all(statement) == []
        assert clause.matches(event) is False

    async def test_boolean_clause_number_value(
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
                metadata={"value": 1},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"value": 0},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"value": 1},
            ),
        ]
        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="value", operator=FilterOperator.eq, value=True)
            ],
        )

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert len(matching_events) == 0

    @pytest.mark.parametrize(
        ("value", "other_type_value"), [(1, "1"), (1, True), (True, 1)]
    )
    @pytest.mark.parametrize("operator", [FilterOperator.eq, FilterOperator.ne])
    async def test_value_never_equals_property_of_another_type(
        self,
        operator: FilterOperator,
        value: int | bool,
        other_type_value: int | str | bool,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        same_type_event, other_type_event = [
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"version": metadata_value},
            )
            for metadata_value in (value, other_type_value)
        ]
        matching_event = (
            same_type_event if operator == FilterOperator.eq else other_type_event
        )
        clause = FilterClause(property="version", operator=operator, value=value)

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(clause.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert [event.id for event in matching_events] == [matching_event.id]
        assert [
            event
            for event in (same_type_event, other_type_event)
            if clause.matches(event)
        ] == [matching_event]

    @pytest.mark.parametrize("property_value", [{"a": 1}, [1], None])
    @pytest.mark.parametrize("operator", [FilterOperator.eq, FilterOperator.ne])
    async def test_non_scalar_property(
        self,
        operator: FilterOperator,
        property_value: dict[str, int] | list[int] | None,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="customer_1",
            metadata={"version": property_value},
        )
        clause = FilterClause(property="version", operator=operator, value=1)
        expected = operator == FilterOperator.ne and property_value is not None

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(clause.get_sql_clause(Event))

        assert (await repository.get_all(statement) == [event]) is expected
        assert clause.matches(event) is expected

    async def test_number_comparisons_clause(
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
                metadata={"value": 0.01},
            ),
            await create_event(
                save_fixture,
                organization=organization,
                external_customer_id="customer_1",
                metadata={"value": 10},
            ),
        ]
        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="value", operator=FilterOperator.gt, value=1)
            ],
        )

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert len(matching_events) == 1
        assert matching_events[0].id == events[1].id

    async def test_like_treats_wildcards_as_literal(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """`_` must be matched literally, not as a SQL LIKE wildcard, so the
        SQL path agrees with `FilterClause.matches()`."""
        literal_match = await create_event(
            save_fixture, organization=organization, name="api_test"
        )
        wildcard_only = await create_event(
            save_fixture, organization=organization, name="apiXtest"
        )

        clause = FilterClause(
            property="name", operator=FilterOperator.like, value="api_test"
        )
        filter = Filter(conjunction=FilterConjunction.and_, clauses=[clause])

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert {e.id for e in matching_events} == {literal_match.id}
        assert clause.matches(literal_match) is True
        assert clause.matches(wildcard_only) is False

    async def test_not_like_treats_wildcards_as_literal(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        literal_match = await create_event(
            save_fixture, organization=organization, name="api_test"
        )
        wildcard_only = await create_event(
            save_fixture, organization=organization, name="apiXtest"
        )

        clause = FilterClause(
            property="name", operator=FilterOperator.not_like, value="api_test"
        )
        filter = Filter(conjunction=FilterConjunction.and_, clauses=[clause])

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert {e.id for e in matching_events} == {wildcard_only.id}
        assert clause.matches(literal_match) is False
        assert clause.matches(wildcard_only) is True

    async def test_like_treats_percent_as_literal_in_metadata(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """`%` must be matched literally on metadata properties too."""
        literal_match = await create_event(
            save_fixture, organization=organization, metadata={"path": "/a%b"}
        )
        wildcard_only = await create_event(
            save_fixture, organization=organization, metadata={"path": "/axxb"}
        )

        clause = FilterClause(
            property="path", operator=FilterOperator.like, value="a%b"
        )
        filter = Filter(conjunction=FilterConjunction.and_, clauses=[clause])

        repository = EventRepository.from_session(session)
        statement = repository.get_base_statement().where(filter.get_sql_clause(Event))
        matching_events = await repository.get_all(statement)

        assert {e.id for e in matching_events} == {literal_match.id}
        assert clause.matches(literal_match) is True
        assert clause.matches(wildcard_only) is False


class TestFilterIndex:
    def test_only_skips_filters_that_require_another_name(self) -> None:
        named = FilterClause(property="name", operator=FilterOperator.eq, value="api")
        metadata = FilterClause(
            property="plan", operator=FilterOperator.eq, value="pro"
        )
        required = Filter(conjunction=FilterConjunction.and_, clauses=[metadata, named])
        optional = Filter(conjunction=FilterConjunction.or_, clauses=[named, metadata])
        nested = Filter(conjunction=FilterConjunction.and_, clauses=[optional])
        empty = Filter(conjunction=FilterConjunction.or_, clauses=[])
        exact = Filter(conjunction=FilterConjunction.or_, clauses=[named])
        filters = [required, optional, nested, empty, exact]
        index = FilterIndex(filters, lambda item: item)

        for name in ("api", "other"):
            for plan in ("pro", "free"):
                event = Event(name=name, user_metadata={"plan": plan})
                assert {id(f) for f in index.matching(event)} == {
                    id(f) for f in filters if f.matches(event)
                }


class TestFilterClauseMatches:
    def test_matches_name_eq(self, organization: Organization) -> None:
        clause = FilterClause(
            property="name", operator=FilterOperator.eq, value="test.event"
        )
        event = Event(
            name="test.event",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert clause.matches(event) is True

    def test_matches_name_ne(self, organization: Organization) -> None:
        clause = FilterClause(
            property="name", operator=FilterOperator.eq, value="other.event"
        )
        event = Event(
            name="test.event",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert clause.matches(event) is False

    def test_matches_metadata_string(self, organization: Organization) -> None:
        clause = FilterClause(
            property="category", operator=FilterOperator.eq, value="api"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"category": "api"},
        )
        assert clause.matches(event) is True

    def test_matches_metadata_missing(self, organization: Organization) -> None:
        clause = FilterClause(
            property="category", operator=FilterOperator.eq, value="api"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert clause.matches(event) is False

    def test_matches_metadata_number_gt(self, organization: Organization) -> None:
        clause = FilterClause(property="amount", operator=FilterOperator.gt, value=100)
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"amount": 150},
        )
        assert clause.matches(event) is True

    def test_matches_type_mismatch_returns_false(
        self, organization: Organization
    ) -> None:
        clause = FilterClause(property="name", operator=FilterOperator.gte, value=1)
        event = Event(
            name="test.event",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert clause.matches(event) is False

    def test_matches_nested_property(self, organization: Organization) -> None:
        clause = FilterClause(
            property="_llm.model", operator=FilterOperator.eq, value="gpt-4"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_llm": {"model": "gpt-4"}},
        )
        assert clause.matches(event) is True

    def test_matches_nested_property_missing(self, organization: Organization) -> None:
        clause = FilterClause(
            property="_llm.model", operator=FilterOperator.eq, value="gpt-4"
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"_llm": {"other_field": "value"}},
        )
        assert clause.matches(event) is False


class TestFilterMatches:
    def test_matches_and_conjunction_all_true(self, organization: Organization) -> None:
        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="name", operator=FilterOperator.eq, value="test"),
                FilterClause(
                    property="category", operator=FilterOperator.eq, value="api"
                ),
            ],
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"category": "api"},
        )
        assert filter.matches(event) is True

    def test_matches_and_conjunction_one_false(
        self, organization: Organization
    ) -> None:
        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="name", operator=FilterOperator.eq, value="test"),
                FilterClause(
                    property="category", operator=FilterOperator.eq, value="other"
                ),
            ],
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={"category": "api"},
        )
        assert filter.matches(event) is False

    def test_matches_or_conjunction(self, organization: Organization) -> None:
        filter = Filter(
            conjunction=FilterConjunction.or_,
            clauses=[
                FilterClause(property="name", operator=FilterOperator.eq, value="test"),
                FilterClause(
                    property="name", operator=FilterOperator.eq, value="other"
                ),
            ],
        )
        event = Event(
            name="test",
            organization_id=organization.id,
            source=EventSource.user,
            user_metadata={},
        )
        assert filter.matches(event) is True
