import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, call
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from pytest_mock import MockerFixture
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy import func, select

from polar.auth.models import AuthSubject, is_user
from polar.event.repository import EventRepository
from polar.event.schemas import (
    EventCreateCustomer,
    EventCreateExternalCustomer,
    EventsIngest,
    LLMMetadata,
)
from polar.event.service import event as event_service
from polar.event.sorting import EventNamesSortProperty
from polar.event.system import SystemEvent, build_system_event
from polar.event_type.repository import EventTypeRepository
from polar.exceptions import PolarRequestValidationError
from polar.integrations.tinybird.service import TinybirdEventTypeStats
from polar.kit.pagination import PaginationParams
from polar.kit.time_queries import TimeInterval
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion, api_version_context
from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    CountAggregation,
    PropertyAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import (
    Agent,
    Customer,
    CustomerMeter,
    EventType,
    Meter,
    MeterEvent,
    Organization,
    Product,
    Reducer,
    ReducerBucket,
    StagedEvent,
    User,
    UserOrganization,
)
from polar.models.checkout import CheckoutStatus
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.event import EventSource
from polar.models.order import OrderStatus
from polar.models.reducer import ReducerKind
from polar.models.subscription import CustomerCancellationReason
from polar.models.user_organization import OrganizationRole
from polar.order.service import order as order_service
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer.redis_store import (
    get_reducer_bucket_key,
    get_unique_bucket_hashes,
)
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import (
    REDUCER_BUCKET_SIZE,
    get_reducer_bucket_start,
)
from polar.reducer.service import reducer as reducer_service
from polar.subscription.service import SubscriptionUpdateContext
from polar.subscription.service import subscription as subscription_service
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.events import get_all_by_name, get_all_by_organization
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_active_subscription,
    create_checkout,
    create_customer,
    create_discount,
    create_event,
    create_event_type,
    create_member,
    create_meter,
    create_order,
    create_payment,
    create_reducer,
)


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> MagicMock:
    return mocker.patch("polar.event.service.enqueue_job")


@pytest.fixture
def enqueue_events_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.event.service.enqueue_events")


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth
    async def test_not_organization_member(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        await create_event(buffered_save_fixture, organization=organization)
        await flush_tinybird_events()

        events, count = await event_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert len(events) == 0
        assert count == 0

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event_type_repository = EventTypeRepository.from_session(session)
        event_type = await event_type_repository.get_or_create(
            "TEST_EVENT", organization.id
        )

        await create_event(
            buffered_save_fixture, organization=organization, event_type=event_type
        )
        await flush_tinybird_events()

        events, count = await event_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert len(events) == 1
        assert count == 1
        assert events[0].label == event_type.label

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_filter(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=utc_now() - timedelta(days=1),
            metadata={"tokens": 10},
        )
        event2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=utc_now() + timedelta(days=1),
            metadata={"tokens": 100},
        )
        await flush_tinybird_events()

        events, count = await event_service.list(
            session,
            auth_subject,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="tokens",
                        operator=FilterOperator.gt,
                        value=50,
                    )
                ],
            ),
            pagination=PaginationParams(1, 10),
        )

        assert len(events) == 1
        assert count == 1
        assert events[0].id == event2.id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_after_before_filter(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=utc_now() - timedelta(days=1),
        )
        event2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=utc_now() + timedelta(days=1),
        )
        await flush_tinybird_events()

        # Start timestamp
        events, count = await event_service.list(
            session,
            auth_subject,
            start_timestamp=utc_now(),
            pagination=PaginationParams(1, 10),
        )
        assert len(events) == 1
        assert count == 1
        assert events[0].id == event2.id

        # End timestamp
        events, count = await event_service.list(
            session,
            auth_subject,
            end_timestamp=utc_now(),
            pagination=PaginationParams(1, 10),
        )
        assert len(events) == 1
        assert count == 1
        assert events[0].id == event1.id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_metadata_filter(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event1 = await create_event(
            buffered_save_fixture, organization=organization, metadata={"foo": "bar"}
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            metadata={"foo": "baz"},
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            metadata={"hello": "world"},
        )
        await flush_tinybird_events()

        events, count = await event_service.list(
            session,
            auth_subject,
            metadata={"foo": ["bar"]},
            pagination=PaginationParams(1, 10),
        )

        assert len(events) == 1
        assert count == 1

        assert events[0].id == event1.id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_metadata_filter_empty_value(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_event(
            buffered_save_fixture, organization=organization, metadata={"foo": "bar"}
        )
        await create_event(
            buffered_save_fixture, organization=organization, metadata={"plan": "free"}
        )
        await create_event(
            buffered_save_fixture, organization=organization, metadata={"plan": 1}
        )
        empty_plan_event = await create_event(
            buffered_save_fixture, organization=organization, metadata={"plan": ""}
        )
        await flush_tinybird_events()

        events, count = await event_service.list(
            session,
            auth_subject,
            metadata={"plan": [""]},
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert [event.id for event in events] == [empty_plan_event.id]


@pytest.mark.anyio
class TestGet:
    @pytest.mark.auth
    async def test_not_existing(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
    ) -> None:
        mocker.patch(
            "polar.integrations.tinybird.service.TinybirdEventsQuery.get_event_ids_and_count",
            new_callable=AsyncMock,
            return_value=([], 0),
        )

        result = await event_service.get(session, auth_subject, uuid.uuid4())

        assert result is None

    @pytest.mark.auth
    async def test_not_organization_member(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        event = await create_event(buffered_save_fixture, organization=organization)
        await flush_tinybird_events()

        result = await event_service.get(session, auth_subject, event.id)

        assert result is None

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event = await create_event(save_fixture, organization=organization)

        mocker.patch(
            "polar.integrations.tinybird.service.TinybirdEventsQuery.get_event_ids_and_count",
            new_callable=AsyncMock,
            return_value=([str(event.id)], 1),
        )

        result = await event_service.get(session, auth_subject, event.id)

        assert result is not None
        assert result.id == event.id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_with_aggregate_fields(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        parent = await create_event(
            save_fixture,
            organization=organization,
            metadata={"_cost": {"amount": 100}},
        )

        mocker.patch(
            "polar.integrations.tinybird.service.TinybirdEventsQuery.get_event_ids_and_count",
            new_callable=AsyncMock,
            return_value=([str(parent.id)], 1),
        )
        mocker.patch(
            "polar.integrations.tinybird.service.TinybirdEventsQuery.get_descendant_aggregates",
            new_callable=AsyncMock,
            return_value=(2, {"_cost_amount": 150.0}),
        )

        result = await event_service.get(
            session, auth_subject, parent.id, aggregate_fields=["_cost.amount"]
        )

        assert result is not None
        assert result.child_count == 2  # type: ignore[attr-defined]
        assert result.user_metadata["_cost"]["amount"] == 150.0
        assert result.user_metadata["_cost"]["currency"] == "usd"


@pytest.mark.anyio
class TestListNames:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_basic(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
    ) -> None:
        now = utc_now()
        query_mock = mocker.patch(
            "polar.event.tinybird_repository.TinybirdEventsQuery.get_event_type_stats",
            new_callable=AsyncMock,
            return_value=[
                TinybirdEventTypeStats(
                    organization_id=uuid.uuid4(),
                    name="event_1",
                    source=EventSource.user,
                    occurrences=5,
                    first_seen=now - timedelta(days=2),
                    last_seen=now - timedelta(hours=1),
                ),
                TinybirdEventTypeStats(
                    organization_id=uuid.uuid4(),
                    name="event_2",
                    source=EventSource.system,
                    occurrences=3,
                    first_seen=now - timedelta(days=1),
                    last_seen=now,
                ),
            ],
        )

        event_names, count = await event_service.list_names(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            sorting=[(EventNamesSortProperty.event_name, False)],
        )

        assert len(event_names) == 2
        event_1_name = event_names[0]
        assert event_1_name.name == "event_1"
        assert event_1_name.occurrences == 5
        assert event_1_name.source == EventSource.user

        event_2_name = event_names[1]
        assert event_2_name.name == "event_2"
        assert event_2_name.occurrences == 3
        assert event_2_name.source == EventSource.system

        assert count == 2
        query_mock.assert_awaited_once()

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_resolves_labels(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        now = utc_now()
        organization = auth_subject.subject
        event_type = EventType(
            name="api.request",
            label="API Request",
            organization=organization,
        )
        await save_fixture(event_type)

        mocker.patch(
            "polar.event.tinybird_repository.TinybirdEventsQuery.get_event_type_stats",
            new_callable=AsyncMock,
            return_value=[
                TinybirdEventTypeStats(
                    organization_id=organization.id,
                    name="customer.created",
                    source=EventSource.system,
                    occurrences=1,
                    first_seen=now,
                    last_seen=now,
                ),
                TinybirdEventTypeStats(
                    organization_id=organization.id,
                    name="api.request",
                    source=EventSource.user,
                    occurrences=2,
                    first_seen=now,
                    last_seen=now,
                ),
                TinybirdEventTypeStats(
                    organization_id=organization.id,
                    name="custom.event",
                    source=EventSource.user,
                    occurrences=3,
                    first_seen=now,
                    last_seen=now,
                ),
            ],
        )

        event_names, _ = await event_service.list_names(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            sorting=[(EventNamesSortProperty.event_name, False)],
        )

        labels = {event_name.name: event_name.label for event_name in event_names}
        assert labels["customer.created"] == "Customer Created"
        assert labels["api.request"] == "API Request"
        assert labels["custom.event"] == "custom.event"

    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_resolves_conflicting_labels_across_organizations(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        await save_fixture(
            EventType(
                name="custom.event",
                label="Custom Event",
                organization=organization,
            )
        )
        await save_fixture(
            EventType(
                name="custom.event",
                label="Bespoke Event",
                organization=organization_second,
            )
        )

        now = utc_now()
        mocker.patch(
            "polar.event.tinybird_repository.TinybirdEventsQuery.get_event_type_stats",
            new_callable=AsyncMock,
            return_value=[
                TinybirdEventTypeStats(
                    organization_id=organization.id,
                    name="custom.event",
                    source=EventSource.user,
                    occurrences=5,
                    first_seen=now,
                    last_seen=now,
                ),
            ],
        )

        event_names, _ = await event_service.list_names(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            sorting=[(EventNamesSortProperty.event_name, False)],
        )

        labels = {event_name.name: event_name.label for event_name in event_names}
        assert labels["custom.event"] == "custom.event"

    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_resolves_matching_labels_across_organizations(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.owner,
            )
        )
        await save_fixture(
            EventType(
                name="custom.event",
                label="Custom Event",
                organization=organization,
            )
        )
        await save_fixture(
            EventType(
                name="custom.event",
                label="Custom Event",
                organization=organization_second,
            )
        )

        now = utc_now()
        mocker.patch(
            "polar.event.tinybird_repository.TinybirdEventsQuery.get_event_type_stats",
            new_callable=AsyncMock,
            return_value=[
                TinybirdEventTypeStats(
                    organization_id=organization.id,
                    name="custom.event",
                    source=EventSource.user,
                    occurrences=5,
                    first_seen=now,
                    last_seen=now,
                ),
            ],
        )

        event_names, _ = await event_service.list_names(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            sorting=[(EventNamesSortProperty.event_name, False)],
        )

        labels = {event_name.name: event_name.label for event_name in event_names}
        assert labels["custom.event"] == "Custom Event"


@pytest.mark.anyio
class TestIngest:
    @pytest.fixture(autouse=True, params=[False, True], ids=["events", "staged_events"])
    async def reducer_billing(
        self,
        request: pytest.FixtureRequest,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> bool:
        organization.feature_settings = {"reducer_billing_enabled": request.param}
        await save_fixture(organization)
        return request.param

    @pytest.mark.auth
    async def test_invalid_future_timestamp(self, organization: Organization) -> None:
        with pytest.raises(ValidationError):
            EventsIngest(
                events=[
                    EventCreateExternalCustomer(
                        name="test",
                        timestamp=utc_now() + timedelta(days=1),
                        external_customer_id="test",
                        organization_id=organization.id,
                    ),
                    EventCreateExternalCustomer(
                        name="test",
                        timestamp=utc_now() - timedelta(days=1),
                        external_customer_id="test",
                        organization_id=organization.id,
                    ),
                ]
            )

    @pytest.mark.auth
    async def test_invalid_user_organization(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization_second.id,
                ),
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                ),
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization.id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        errors = e.value.errors()
        assert len(errors) == 2
        assert await session.scalar(select(func.count()).select_from(EventType)) == 0

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_invalid_organization(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization.id,
                ),
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        errors = e.value.errors()
        assert len(errors) == 1

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_cannot_ingest_events_for_another_organization(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Agent],
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization_second.id,
                ),
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization.id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        [error] = e.value.errors()
        assert error["loc"] == ("body", "events", 0, "organization_id")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_invalid_customer_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization | Agent],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        customer_organization_second = await create_customer(
            save_fixture, organization=organization_second
        )

        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="test",
                    customer_id=uuid.uuid4(),
                    organization_id=organization.id if is_user(auth_subject) else None,
                ),
                EventCreateCustomer(
                    name="test",
                    customer_id=customer_organization_second.id,
                    organization_id=organization.id if is_user(auth_subject) else None,
                ),
                EventCreateCustomer(
                    name="test",
                    customer_id=customer.id,
                    organization_id=organization.id if is_user(auth_subject) else None,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        errors = e.value.errors()
        assert len(errors) == 2

    @pytest.mark.auth
    async def test_customer_id_from_other_accessible_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=auth_subject.subject, organization=organization_second
            )
        )
        customer_organization_second = await create_customer(
            save_fixture, organization=organization_second
        )

        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="test",
                    customer_id=customer_organization_second.id,
                    organization_id=organization.id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "events", 0, "customer_id")

    @pytest.mark.auth
    async def test_member_id_from_other_accessible_organization(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=auth_subject.subject, organization=organization_second
            )
        )
        customer_organization_second = await create_customer(
            save_fixture, organization=organization_second
        )
        member_organization_second = await create_member(
            save_fixture,
            customer=customer_organization_second,
            organization=organization_second,
        )

        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="test",
                    customer_id=customer.id,
                    member_id=member_organization_second.id,
                    organization_id=organization.id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await event_service.ingest(session, auth_subject, ingest)

        errors = e.value.errors()
        assert len(errors) == 1
        assert errors[0]["loc"] == ("body", "events", 0, "member_id")

    @pytest.mark.parametrize("count", [0, 1, 500])
    @pytest.mark.auth
    async def test_valid_user(
        self,
        count: int,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    organization_id=organization.id,
                )
                for _ in range(count)
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, organization.id)
        assert len(events) == count

        for event in events:
            assert event.source == EventSource.user

        assert {
            event_id
            for call in enqueue_events_mock.call_args_list
            for event_id in call.args
        } == {event.id for event in events}

    @pytest.mark.parametrize("count", [0, 1, 500])
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_valid_organization(
        self,
        count: int,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                )
                for _ in range(count)
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == count

        for event in events:
            assert event.source == EventSource.user

        assert {
            event_id
            for call in enqueue_events_mock.call_args_list
            for event_id in call.args
        } == {event.id for event in events}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_reducer_billing_doesnt_create_meter_events(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "reducer_billing_enabled": True,
        }
        await save_fixture(organization)
        create_meter_events = mocker.spy(event_service, "_create_meter_events")
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(name="test", external_customer_id="test")
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        assert len(await get_all_by_organization(session, organization.id)) == 1
        create_meter_events.assert_not_called()

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize("workspace", ["workspace", "unknown"])
    async def test_usage_routing_metadata_key(
        self,
        workspace: str,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "usage_routing_metadata_key": "workspace_id",
        }
        await save_fixture(organization)
        owner = await create_customer(
            save_fixture, organization=organization, external_id="owner"
        )
        await create_customer(
            save_fixture,
            organization=organization,
            external_id="workspace",
            email="workspace@example.com",
        )
        metadata = {"workspace_id": workspace}
        ingest = EventsIngest(
            events=[
                EventCreateCustomer.model_validate(
                    {"name": "test", "customer_id": owner.id, "metadata": metadata}
                ),
                EventCreateExternalCustomer.model_validate(
                    {
                        "name": "test",
                        "external_customer_id": "owner",
                        "metadata": metadata,
                    }
                ),
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, organization.id)
        assert len(events) == 2
        assert {
            (event.customer_id, event.external_customer_id) for event in events
        } == (
            {(None, "workspace")}
            if workspace == "workspace"
            else {(owner.id, None), (None, "owner")}
        )

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_rollup_reducer_buckets(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        organization = auth_subject.subject

        name_filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(property="name", operator=FilterOperator.eq, value="test")
            ],
        )

        async def create(
            aggregation: Aggregation = CountAggregation(), meter_count: int = 1
        ) -> tuple[list[Meter], Reducer]:
            meters = [
                await create_meter(
                    save_fixture,
                    id=uuid.uuid4(),
                    organization=organization,
                    filter=name_filter,
                    aggregation=aggregation,
                )
                for _ in range(meter_count)
            ]
            reducer = await create_reducer(
                save_fixture, organization=organization, meters=meters
            )
            return meters, reducer

        _, count_reducer = await create(meter_count=2)
        _, sum_reducer = await create(
            PropertyAggregation(func=AggregationFunction.sum, property="tokens")
        )
        _, unique_reducer = await create(UniqueAggregation(property="tokens"))
        [archived_meter], archived_reducer = await create()
        archived_meter.archived_at = utc_now()
        await save_fixture(archived_meter)

        timestamp = utc_now() - timedelta(minutes=1)
        late_timestamp = timestamp - 2 * REDUCER_BUCKET_SIZE
        mocker.patch("polar.reducer.service.utc_now", return_value=timestamp)
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer.model_validate(
                    {
                        "name": name,
                        "timestamp": event_timestamp,
                        "external_customer_id": "test",
                        "metadata": {"tokens": tokens},
                    }
                )
                for name, tokens, event_timestamp in [
                    ("test", 3, timestamp),
                    ("test", 4, timestamp),
                    ("other", 5, timestamp),
                    ("test", 100, late_timestamp),
                ]
            ]
        )

        await event_service.ingest(session, auth_subject, ingest, redis=redis)

        def key(reducer: Reducer, timestamp: datetime = timestamp) -> str:
            return get_reducer_bucket_key(
                reducer.id, get_reducer_bucket_start(timestamp), None, "test"
            )

        assert cast(bytes | None, await redis.get(key(count_reducer))) == b"2"
        assert cast(bytes | None, await redis.get(key(sum_reducer))) == b"7"
        [unique_hashes] = await get_unique_bucket_hashes(
            redis,
            unique_reducer.id,
            [get_reducer_bucket_start(timestamp)],
            [(None, "test")],
        )
        assert unique_hashes == {hash_unique_value(3), hash_unique_value(4)}
        assert await redis.exists(key(archived_reducer)) == 0
        assert await redis.exists(key(count_reducer, late_timestamp)) == 0
        assert await redis.exists(key(sum_reducer, late_timestamp)) == 0
        assert await redis.exists(key(unique_reducer, late_timestamp)) == 0

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_rollup_reducer_buckets_duplicates(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        organization = auth_subject.subject
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        timestamp = utc_now() - timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=timestamp)

        def build_ingest() -> EventsIngest:
            return EventsIngest(
                events=[
                    EventCreateExternalCustomer(
                        name=METER_TEST_EVENT,
                        timestamp=timestamp,
                        external_customer_id="test",
                        external_id=external_id,
                    )
                    for external_id in ("first", "second")
                ]
            )

        await event_service.ingest(session, auth_subject, build_ingest(), redis=redis)
        await event_service.move_staged_events(session, 1000)
        await event_service.ingest(session, auth_subject, build_ingest(), redis=redis)
        await event_service.move_staged_events(session, 1000)

        key = get_reducer_bucket_key(
            reducer.id, get_reducer_bucket_start(timestamp), None, "test"
        )
        assert cast(bytes | None, await redis.get(key)) == b"2"
        assert len(await get_all_by_organization(session, organization.id)) == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_duplicates_waiting_in_staged_events(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        organization = auth_subject.subject
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )

        timestamp = utc_now() - timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=timestamp)
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name=METER_TEST_EVENT,
                    timestamp=timestamp,
                    external_customer_id="test",
                    external_id="first",
                )
            ]
        )

        first = await event_service.ingest(session, auth_subject, ingest, redis=redis)
        second = await event_service.ingest(session, auth_subject, ingest, redis=redis)
        await event_service.move_staged_events(session, 1000)

        assert (first.inserted, first.duplicates) == (1, 0)
        assert (second.inserted, second.duplicates) == (0, 1)
        key = get_reducer_bucket_key(
            reducer.id, get_reducer_bucket_start(timestamp), None, "test"
        )
        assert cast(bytes | None, await redis.get(key)) == b"1"
        assert len(await get_all_by_organization(session, organization.id)) == 1

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_rollup_reducer_buckets_redis_error(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        organization = auth_subject.subject
        await create_reducer(save_fixture, organization=organization, meters=[meter])

        timestamp = utc_now() - timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=timestamp)
        mocker.patch.object(
            redis, "pipeline", side_effect=RedisConnectionError("Connection refused")
        )
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name=METER_TEST_EVENT,
                    timestamp=timestamp,
                    external_customer_id="test",
                )
            ]
        )

        response = await event_service.ingest(
            session, auth_subject, ingest, redis=redis
        )
        await event_service.move_staged_events(session, 1000)

        assert response.inserted == 1
        assert len(await get_all_by_organization(session, organization.id)) == 1

    @pytest.mark.auth
    async def test_rollup_reducer_buckets_multiple_organizations(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        meter: Meter,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user: User,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
        reducer_billing: bool,
    ) -> None:
        await save_fixture(
            UserOrganization(
                user=user,
                organization=organization_second,
                role=OrganizationRole.member,
            )
        )
        meter_second = await create_meter(
            save_fixture, id=uuid.uuid4(), organization=organization_second
        )
        reducers = [
            await create_reducer(
                save_fixture, organization=organization, meters=[meter]
            ),
            await create_reducer(
                save_fixture, organization=organization_second, meters=[meter_second]
            ),
        ]

        timestamp = utc_now() - timedelta(minutes=1)
        mocker.patch("polar.reducer.service.utc_now", return_value=timestamp)
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name=METER_TEST_EVENT,
                    timestamp=timestamp,
                    external_customer_id="test",
                    organization_id=organization_id,
                )
                for organization_id in (organization.id, organization_second.id)
            ]
        )

        await event_service.ingest(session, auth_subject, ingest, redis=redis)

        for reducer in reducers:
            key = get_reducer_bucket_key(
                reducer.id, get_reducer_bucket_start(timestamp), None, "test"
            )
            assert cast(bytes | None, await redis.get(key)) == b"1"

        await event_service.move_staged_events(session, 1000)
        matches = (await session.scalars(select(MeterEvent))).all()
        expected = {(organization_second.id, meter_second.id)}
        if not reducer_billing:
            expected.add((organization.id, meter.id))
        assert {
            (match.organization_id, match.meter_id) for match in matches
        } == expected

    @pytest.mark.parametrize(
        "metadata",
        [
            {
                "_cost": {
                    "amount": "0.000000000001",
                    "currency": "usd",
                }
            }
        ],
    )
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_valid_metadata(
        self,
        metadata: Any,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    metadata=metadata,
                )
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1

    @pytest.mark.parametrize(
        ("version", "dropped_keys"),
        [
            pytest.param(V2027_01, set(), id="2027-01"),
            pytest.param(
                V2026_10,
                {
                    "uncached_input_tokens",
                    "cache_read_input_tokens",
                    "cache_write_input_tokens",
                    "cache_write_1h_input_tokens",
                    "reasoning_output_tokens",
                },
                id="2026-10",
            ),
        ],
    )
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_llm_cache_and_reasoning_tokens(
        self,
        version: APIVersion,
        dropped_keys: set[str],
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        llm_metadata: LLMMetadata = {
            "vendor": "anthropic",
            "model": "claude-sonnet-4-5",
            "prompt": None,
            "response": None,
            "input_tokens": 9700,
            "uncached_input_tokens": 200,
            "cache_read_input_tokens": 8000,
            "cache_write_input_tokens": 1500,
            "cache_write_1h_input_tokens": 1000,
            "cached_input_tokens": 8000,
            "output_tokens": 400,
            "reasoning_output_tokens": 150,
            "total_tokens": 10100,
        }
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="test",
                    external_customer_id="test",
                    metadata={"_llm": llm_metadata},
                )
            ]
        )

        with api_version_context(version):
            await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1
        assert events[0].user_metadata["_llm"] == {
            key: value for key, value in llm_metadata.items() if key not in dropped_keys
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_batch_for_existing_event_type(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Organization],
        meter: Meter,
        redis: Redis,
        enqueue_events_mock: AsyncMock,
        reducer_billing: bool,
    ) -> None:
        organization = auth_subject.subject
        event_type = await create_event_type(
            save_fixture, organization=organization, name=METER_TEST_EVENT
        )
        reducer = await create_reducer(
            save_fixture, organization=organization, meters=[meter]
        )
        timestamp = utc_now()
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name=METER_TEST_EVENT,
                    external_customer_id=f"customer-{i % 10}",
                    timestamp=timestamp,
                )
                for i in range(100)
            ]
        )

        planner_setting = select(func.current_setting("enable_seqscan"))
        before = await session.scalar(planner_setting)
        statements: list[str] = []

        def capture(_conn: Any, _cursor: Any, statement: str, *args: Any) -> None:
            statements.append(statement)

        bind = session.sync_session.bind
        assert bind is not None
        sqlalchemy_event.listen(bind, "before_cursor_execute", capture)
        try:
            response = await event_service.ingest(
                session, auth_subject, ingest, redis=redis
            )
        finally:
            sqlalchemy_event.remove(bind, "before_cursor_execute", capture)

        assert await session.scalar(planner_setting) == before
        assert (response.inserted, response.duplicates) == (100, 0)
        assert not any("INSERT INTO event_types" in stmt for stmt in statements)
        if reducer_billing:
            assert not any("INSERT INTO events" in stmt for stmt in statements)
            await event_service.move_staged_events(session, 100)
        else:
            writes = [stmt for stmt in statements if "INSERT INTO events" in stmt]
            assert len(writes) == 1
            assert "INSERT INTO meter_events" in writes[0]
            assert not any("FROM events" in stmt for stmt in statements)

        events = await get_all_by_organization(session, organization.id)
        assert len(events) == 100
        assert {event.event_type_id for event in events} == {event_type.id}
        assert all(event.id == event.root_id for event in events)
        assert set(enqueue_events_mock.call_args.args) == {event.id for event in events}
        matches = (await session.scalars(select(MeterEvent))).all()
        if reducer_billing:
            assert not matches
        else:
            assert {
                (
                    match.event_id,
                    match.meter_id,
                    match.external_customer_id,
                    match.ingested_at,
                )
                for match in matches
            } == {
                (event.id, meter.id, event.external_customer_id, event.ingested_at)
                for event in events
            }

        for i in range(10):
            key = get_reducer_bucket_key(
                reducer.id, get_reducer_bucket_start(timestamp), None, f"customer-{i}"
            )
            assert cast(bytes | None, await redis.get(key)) == b"10"

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_event_type_queries_do_not_scale_with_names(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        names = [f"request.{index}" for index in range(100)]
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(name=name, external_customer_id="test")
                for name in [*names, names[0]]
            ]
        )
        statements = []

        def capture(_conn: Any, _cursor: Any, statement: str, *args: Any) -> None:
            if "event_types" in statement:
                statements.append(statement)

        bind = session.sync_session.bind
        assert bind is not None
        sqlalchemy_event.listen(bind, "before_cursor_execute", capture)
        try:
            response = await event_service.ingest(session, auth_subject, ingest)
        finally:
            sqlalchemy_event.remove(bind, "before_cursor_execute", capture)

        assert len(statements) == 2
        assert response.inserted == len(names) + 1
        await event_service.move_staged_events(session, 1000)
        events = await get_all_by_organization(session, auth_subject.subject.id)
        types = {et.name: et.id for et in await session.scalars(select(EventType))}
        assert set(types) == set(names)
        assert all(event.event_type_id == types[event.name] for event in events)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_meter_matches_only_inserted_events(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Organization],
        reducer_billing: bool,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=auth_subject.subject,
            filter=Filter(
                conjunction=FilterConjunction.or_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="other"
                    ),
                    FilterClause(
                        property="plan", operator=FilterOperator.eq, value="pro"
                    ),
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="_cost.amount"
            ),
        )
        ingest = EventsIngest.model_validate(
            {
                "events": [
                    {
                        "name": "request",
                        "external_customer_id": customer,
                        "external_id": external_id,
                        "metadata": {
                            "plan": plan,
                            "_cost": {"amount": "0.001", "currency": "usd"},
                        },
                    }
                    for customer, external_id, plan in [
                        ("first", "a", "pro"),
                        ("second", "a", "pro"),
                        ("third", "b", "free"),
                    ]
                ]
            }
        )
        response = await event_service.ingest(session, auth_subject, ingest)
        assert (response.inserted, response.duplicates) == (2, 1)
        await event_service.move_staged_events(session, 1000)
        matches = (await session.scalars(select(MeterEvent))).all()
        if reducer_billing:
            assert not matches
        else:
            [match] = matches
            assert match.meter_id == meter.id
            assert match.external_customer_id == "first"
            [accepted] = [
                event
                for event in await get_all_by_organization(
                    session, auth_subject.subject.id
                )
                if event.external_id == "a"
            ]
            assert match.event_id == accepted.id
            assert match.ingested_at == accepted.ingested_at

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_event_type_lookup(
        self,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        event_type_repository = EventTypeRepository.from_session(session)

        ingest_first = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="api.request",
                    external_customer_id="test",
                )
            ]
        )

        await event_service.ingest(session, auth_subject, ingest_first)
        await event_service.move_staged_events(session, 1000)

        event_type = await event_type_repository.get_by_name_and_organization(
            "api.request", auth_subject.subject.id
        )
        assert event_type is not None
        assert event_type.name == "api.request"
        assert event_type.label == "api.request"

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1
        assert events[0].event_type_id == event_type.id

        ingest_second = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="api.request",
                    external_customer_id="test2",
                )
            ]
        )

        await event_service.ingest(session, auth_subject, ingest_second)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 2
        assert events[0].event_type_id == event_type.id
        assert events[1].event_type_id == event_type.id

        event_type_after = await event_type_repository.get_by_name_and_organization(
            "api.request", auth_subject.subject.id
        )
        assert event_type_after is not None
        assert event_type_after.id == event_type.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_parent_child_same_batch(
        self,
        enqueue_job_mock: MagicMock,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="support_request",
                    external_customer_id="test-customer-123",
                    external_id="parent-event-123",
                ),
                EventCreateExternalCustomer(
                    name="email_sent",
                    external_customer_id="test-customer-123",
                    parent_id="parent-event-123",
                ),
                EventCreateExternalCustomer(
                    name="support_request_completed",
                    external_customer_id="test-customer-123",
                    parent_id="parent-event-123",
                ),
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)
        await event_service.ingested(session, list(enqueue_events_mock.call_args[0]))

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 3

        parent = next(e for e in events if e.name == "support_request")
        email_child = next(e for e in events if e.name == "email_sent")
        completed_child = next(
            e for e in events if e.name == "support_request_completed"
        )

        assert parent.parent_id is None
        assert parent.root_id == parent.id
        assert parent.external_id == "parent-event-123"

        assert email_child.parent_id == parent.id
        assert email_child.root_id == parent.id

        assert completed_child.parent_id == parent.id
        assert completed_child.root_id == parent.id

        enqueue_events_mock.assert_called_once()
        assert set(enqueue_events_mock.call_args[0]) == {
            parent.id,
            email_child.id,
            completed_child.id,
        }

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_parent_arrives_after_child_cross_batch(
        self,
        enqueue_job_mock: MagicMock,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        child_ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="email_sent",
                    external_customer_id="test-customer-123",
                    parent_id="parent-event-123",
                ),
            ]
        )
        await event_service.ingest(session, auth_subject, child_ingest)
        await event_service.move_staged_events(session, 1000)
        await event_service.ingested(session, list(enqueue_events_mock.call_args[0]))

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1
        child = events[0]
        assert child.parent_id is None
        assert child.pending_parent_external_id == "parent-event-123"

        parent_ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="support_request",
                    external_customer_id="test-customer-123",
                    external_id="parent-event-123",
                ),
            ]
        )
        await event_service.ingest(session, auth_subject, parent_ingest)
        await event_service.move_staged_events(session, 1000)
        await event_service.ingested(session, list(enqueue_events_mock.call_args[0]))

        await session.refresh(child)
        events = await get_all_by_organization(session, auth_subject.subject.id)
        parent = next(e for e in events if e.name == "support_request")

        assert child.parent_id == parent.id
        assert child.root_id == parent.id
        assert child.pending_parent_external_id is None

        # `enqueue_events` only carries the batch's freshly-inserted ids;
        # orphan resolution happens inside `ingested`, not here.
        assert enqueue_events_mock.call_count == 2
        assert set(enqueue_events_mock.call_args_list[0][0]) == {child.id}
        assert set(enqueue_events_mock.call_args_list[1][0]) == {parent.id}

        # The parent's `ingested` run resolves the child and sends both to
        # Tinybird.
        tinybird_calls = [
            c for c in enqueue_job_mock.call_args_list if c.args[0] == "tinybird.ingest"
        ]
        assert len(tinybird_calls) == 1
        tinybird_payload = tinybird_calls[0].args[1]
        assert {tb["id"] for tb in tinybird_payload} == {str(parent.id), str(child.id)}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_deep_chain_resolves_when_root_arrives_last(
        self,
        enqueue_job_mock: MagicMock,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        for name, external_id, parent_id in [
            ("ggc", "ggc-id", "gc-id"),
            ("gc", "gc-id", "c-id"),
            ("c", "c-id", "p-id"),
        ]:
            await event_service.ingest(
                session,
                auth_subject,
                EventsIngest(
                    events=[
                        EventCreateExternalCustomer(
                            name=name,
                            external_customer_id="test-customer-123",
                            external_id=external_id,
                            parent_id=parent_id,
                        ),
                    ]
                ),
            )
            await event_service.move_staged_events(session, 1000)
            await event_service.ingested(
                session, list(enqueue_events_mock.call_args[0])
            )

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 3
        by_name = {e.name: e for e in events}
        # ggc and gc are linked to their parent rows as those rows now exist,
        # but root_id stays None until the real root arrives.
        assert by_name["ggc"].parent_id == by_name["gc"].id
        assert by_name["ggc"].pending_parent_external_id is None
        assert by_name["ggc"].root_id is None
        assert by_name["gc"].parent_id == by_name["c"].id
        assert by_name["gc"].pending_parent_external_id is None
        assert by_name["gc"].root_id is None
        # c references "p-id" which doesn't exist yet.
        assert by_name["c"].parent_id is None
        assert by_name["c"].pending_parent_external_id == "p-id"
        assert by_name["c"].root_id is None

        await event_service.ingest(
            session,
            auth_subject,
            EventsIngest(
                events=[
                    EventCreateExternalCustomer(
                        name="p",
                        external_customer_id="test-customer-123",
                        external_id="p-id",
                    ),
                ]
            ),
        )
        await event_service.move_staged_events(session, 1000)
        await event_service.ingested(session, list(enqueue_events_mock.call_args[0]))

        events = await get_all_by_organization(session, auth_subject.subject.id)
        by_name = {e.name: e for e in events}
        p = by_name["p"]
        c = by_name["c"]
        gc = by_name["gc"]
        ggc = by_name["ggc"]

        for e in events:
            await session.refresh(e)

        assert p.parent_id is None
        assert p.root_id == p.id

        assert c.parent_id == p.id
        assert c.root_id == p.id
        assert c.pending_parent_external_id is None

        assert gc.parent_id == c.id
        assert gc.root_id == p.id
        assert gc.pending_parent_external_id is None

        assert ggc.parent_id == gc.id
        assert ggc.root_id == p.id
        assert ggc.pending_parent_external_id is None

        # `enqueue_events` only carries the batch's freshly-inserted ids,
        # so each call has exactly the one event from that batch.
        assert enqueue_events_mock.call_count == 4
        assert set(enqueue_events_mock.call_args_list[-1][0]) == {p.id}

        # Resolution propagates inside `p`'s `ingested` run and pulls the
        # whole orphan chain into the Tinybird payload.
        last_tinybird_call = next(
            c
            for c in reversed(enqueue_job_mock.call_args_list)
            if c.args[0] == "tinybird.ingest"
        )
        assert {tb["id"] for tb in last_tinybird_call.args[1]} == {
            str(p.id),
            str(c.id),
            str(gc.id),
            str(ggc.id),
        }

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    async def test_ingest_with_member_id(
        self,
        save_fixture: SaveFixture,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization | Agent],
        organization: Organization,
        customer: Customer,
    ) -> None:
        member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
        )
        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="api.request",
                    customer_id=customer.id,
                    member_id=member.id,
                ),
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, organization.id)
        assert len(events) == 1
        assert events[0].member_id == member.id
        assert events[0].customer_id == customer.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_ingest_with_invalid_member_id(
        self,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        customer: Customer,
    ) -> None:
        fake_member_id = uuid.uuid4()
        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="api.request",
                    customer_id=customer.id,
                    member_id=fake_member_id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError):
            await event_service.ingest(session, auth_subject, ingest)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_ingest_with_foreign_org_member_id(
        self,
        save_fixture: SaveFixture,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
        customer: Customer,
        organization_second: Organization,
    ) -> None:
        foreign_customer = await create_customer(
            save_fixture, organization=organization_second
        )
        foreign_member = await create_member(
            save_fixture,
            customer=foreign_customer,
            organization=organization_second,
        )
        ingest = EventsIngest(
            events=[
                EventCreateCustomer(
                    name="api.request",
                    customer_id=customer.id,
                    member_id=foreign_member.id,
                ),
            ]
        )

        with pytest.raises(PolarRequestValidationError):
            await event_service.ingest(session, auth_subject, ingest)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_ingest_with_external_member_id(
        self,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="api.request",
                    external_customer_id="test-customer",
                    external_member_id="member-abc",
                ),
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1
        assert events[0].external_member_id == "member-abc"
        assert events[0].external_customer_id == "test-customer"

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_ingest_without_member_fields(
        self,
        enqueue_events_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[Organization],
    ) -> None:
        ingest = EventsIngest(
            events=[
                EventCreateExternalCustomer(
                    name="api.request",
                    external_customer_id="test-customer",
                ),
            ]
        )

        await event_service.ingest(session, auth_subject, ingest)
        await event_service.move_staged_events(session, 1000)

        events = await get_all_by_organization(session, auth_subject.subject.id)
        assert len(events) == 1
        assert events[0].member_id is None
        assert events[0].external_member_id is None


@pytest.mark.anyio
class TestCreateEvent:
    async def test_meter_credited_adds_to_the_credit_reducer(
        self,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)

        event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.meter_credited,
                customer,
                organization,
                {"meter_id": str(meter.id), "units": 10, "rollover": False},
            ),
        )

        bucket = (
            await session.scalars(
                select(ReducerBucket)
                .join(Reducer)
                .where(Reducer.kind == ReducerKind.credit)
            )
        ).one()
        assert bucket.customer_id == customer.id
        assert bucket.external_customer_id is None
        assert bucket.bucket_start <= event.timestamp < bucket.bucket_end
        assert (bucket.count, bucket.sum) == (1, Decimal(10))

    async def test_meter_reset_seals_the_credits_before_it(
        self,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        reset_at = utc_now()
        meter_id = str(meter.id)
        for event in (
            build_system_event(
                SystemEvent.meter_credited,
                customer,
                organization,
                {"meter_id": meter_id, "units": 10, "rollover": False},
                timestamp=reset_at - timedelta(minutes=10),
            ),
            build_system_event(
                SystemEvent.meter_reset,
                customer,
                organization,
                {"meter_id": meter_id},
                timestamp=reset_at,
            ),
            build_system_event(
                SystemEvent.meter_credited,
                customer,
                organization,
                {"meter_id": meter_id, "units": 4, "rollover": True},
                timestamp=reset_at,
            ),
        ):
            await event_service.create_event(session, event)

        buckets = (
            await session.scalars(
                select(ReducerBucket)
                .join(Reducer)
                .where(
                    Reducer.kind == ReducerKind.credit,
                    ReducerBucket.customer_id == customer.id,
                    ReducerBucket.external_customer_id.is_(None),
                )
            )
        ).all()
        assert sum(b.sum for b in buckets if b.sealed_at is not None) == 10
        assert sum(b.sum for b in buckets if b.sealed_at is None) == 4

    async def test_meter_reset_enqueues_the_seal(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        enqueue_seal_mock = mocker.patch(
            "polar.event.service.reducer_service.enqueue_seal"
        )

        event = await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.meter_reset,
                customer,
                organization,
                {"meter_id": str(meter.id)},
            ),
        )

        enqueue_seal_mock.assert_called_once_with(
            customer.id, meter.id, at=event.timestamp
        )

    async def test_meter_reset_logs_a_change_of_the_usage(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        customer_external_id: Customer,
        meter: Meter,
    ) -> None:
        customer = customer_external_id
        await reducer_service.sync_meter(session, meter)
        usage = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.usage
        )
        assert usage is not None
        enqueue_outpost_event = mocker.patch(
            "polar.reducer.buckets.enqueue_outpost_event"
        )

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.meter_reset,
                customer,
                organization,
                {"meter_id": str(meter.id)},
            ),
        )

        assert [
            (event["customer_id"], event["external_customer_id"])
            for (_, event), _ in enqueue_outpost_event.call_args_list
            if event["reducer_id"] == usage.id
        ] == [
            (customer.id, None),
            (None, customer.external_id),
            (customer.id, customer.external_id),
        ]

    async def test_meter_reset_of_a_deleted_customer(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        enqueue_seal_mock = mocker.patch(
            "polar.event.service.reducer_service.enqueue_seal"
        )
        seal_credits_mock = mocker.patch("polar.reducer.service.credit_reducer.seal_at")
        customer.set_deleted_at()
        await session.flush()

        await event_service.create_event(
            session,
            build_system_event(
                SystemEvent.meter_reset,
                customer,
                organization,
                {"meter_id": str(meter.id)},
            ),
        )

        enqueue_seal_mock.assert_not_called()
        seal_credits_mock.assert_not_called()


@pytest.mark.anyio
class TestMoveStagedEvents:
    async def test_empty(
        self, enqueue_events_mock: AsyncMock, session: AsyncSession
    ) -> None:
        assert await event_service.move_staged_events(session, 1000) == 0
        enqueue_events_mock.assert_not_called()

    async def test_moves_events(
        self,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        meter: Meter,
    ) -> None:
        ingested_at = utc_now() - timedelta(minutes=1)
        root = StagedEvent(
            name=METER_TEST_EVENT,
            source=EventSource.user,
            timestamp=ingested_at,
            ingested_at=ingested_at,
            organization_id=organization.id,
            external_customer_id="test",
            external_id="root",
            user_metadata={"tokens": 1},
        )
        child = StagedEvent(
            name="other",
            source=EventSource.user,
            timestamp=ingested_at,
            organization_id=organization.id,
            external_customer_id="test",
            pending_parent_external_id="root",
        )
        await save_fixture(root)
        await save_fixture(child)

        assert await event_service.move_staged_events(session, 1000) == 2

        events = {
            event.id: event
            for event in await get_all_by_organization(session, organization.id)
        }
        assert set(events) == {root.id, child.id}
        assert events[root.id].ingested_at == ingested_at
        assert events[root.id].external_id == "root"
        assert events[root.id].user_metadata == {"tokens": 1}
        assert events[root.id].root_id == root.id
        assert events[child.id].root_id is None
        assert events[child.id].pending_parent_external_id == "root"
        assert set(enqueue_events_mock.call_args.args) == {root.id, child.id}

        meter_events = await session.scalar(
            select(func.count()).select_from(MeterEvent)
        )
        assert meter_events == 1
        staged_events = await session.scalar(
            select(func.count()).select_from(StagedEvent)
        )
        assert staged_events == 0

    async def test_reducer_billing_doesnt_create_meter_events(
        self,
        mocker: MockerFixture,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        meter: Meter,
    ) -> None:
        organization.feature_settings = {"reducer_billing_enabled": True}
        await save_fixture(organization)
        ingested_at = utc_now() - timedelta(minutes=1)
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=ingested_at,
                ingested_at=ingested_at,
                organization_id=organization.id,
                external_customer_id="test",
                user_metadata={"tokens": 1},
            )
        )

        create_meter_events = mocker.spy(event_service, "_create_meter_events")

        assert await event_service.move_staged_events(session, 1000) == 1

        create_meter_events.assert_not_called()
        meter_events = await session.scalar(
            select(func.count()).select_from(MeterEvent)
        )
        assert meter_events == 0

    async def test_limit(
        self,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        for _ in range(3):
            await save_fixture(
                StagedEvent(
                    name=METER_TEST_EVENT,
                    source=EventSource.user,
                    timestamp=utc_now(),
                    organization_id=organization.id,
                    external_customer_id="test",
                )
            )

        assert await event_service.move_staged_events(session, 2) == 2
        assert len(await get_all_by_organization(session, organization.id)) == 2
        assert await event_service.move_staged_events(session, 2) == 1
        assert len(await get_all_by_organization(session, organization.id)) == 3

    async def test_external_id_already_in_events(
        self,
        enqueue_events_mock: AsyncMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        event = await create_event(
            save_fixture, organization=organization, external_id="duplicate"
        )
        await save_fixture(
            StagedEvent(
                name=METER_TEST_EVENT,
                source=EventSource.user,
                timestamp=utc_now(),
                organization_id=organization.id,
                external_customer_id="test",
                external_id="duplicate",
            )
        )

        assert await event_service.move_staged_events(session, 1000) == 1

        events = await get_all_by_organization(session, organization.id)
        assert [e.id for e in events] == [event.id]
        enqueue_events_mock.assert_not_called()
        staged_events = await session.scalar(
            select(func.count()).select_from(StagedEvent)
        )
        assert staged_events == 0


@pytest.mark.anyio
class TestListWithAggregateCosts:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_aggregate_costs(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        root_with_cost = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )
        child1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root_with_cost.id,
            metadata={"_cost": {"amount": 5, "currency": "usd"}},
        )
        child2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root_with_cost.id,
            metadata={"_cost": {"amount": 3, "currency": "usd"}},
        )
        root_without_cost = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            metadata={"conversationId": "123"},
        )
        child3 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root_without_cost.id,
            metadata={"_cost": {"amount": 7, "currency": "usd"}},
        )
        await flush_tinybird_events()

        events_without_agg, _ = await event_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            aggregate_fields=[],
        )

        root1_no_agg = next(e for e in events_without_agg if e.id == root_with_cost.id)
        child1_no_agg = next(e for e in events_without_agg if e.id == child1.id)
        child2_no_agg = next(e for e in events_without_agg if e.id == child2.id)
        root2_no_agg = next(
            e for e in events_without_agg if e.id == root_without_cost.id
        )

        assert root1_no_agg.child_count == 2  # type: ignore[attr-defined]
        assert root1_no_agg.user_metadata["_cost"]["amount"] == 10
        assert child1_no_agg.child_count == 0  # type: ignore[attr-defined]
        assert child1_no_agg.user_metadata["_cost"]["amount"] == 5
        assert child2_no_agg.child_count == 0  # type: ignore[attr-defined]
        assert child2_no_agg.user_metadata["_cost"]["amount"] == 3
        assert root2_no_agg.child_count == 1  # type: ignore[attr-defined]
        assert "_cost" not in root2_no_agg.user_metadata

        events_with_agg, _ = await event_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
            aggregate_fields=["_cost.amount"],
        )

        root1_agg = next(e for e in events_with_agg if e.id == root_with_cost.id)
        child1_agg = next(e for e in events_with_agg if e.id == child1.id)
        child2_agg = next(e for e in events_with_agg if e.id == child2.id)
        root2_agg = next(e for e in events_with_agg if e.id == root_without_cost.id)

        # root1 already had _cost with currency, so it's preserved
        assert root1_agg.child_count == 2  # type: ignore[attr-defined]
        assert root1_agg.user_metadata["_cost"]["amount"] == 18
        assert root1_agg.user_metadata["_cost"]["currency"] == "usd"
        assert child1_agg.child_count == 0  # type: ignore[attr-defined]
        assert child1_agg.user_metadata["_cost"]["amount"] == 5
        assert child2_agg.child_count == 0  # type: ignore[attr-defined]
        assert child2_agg.user_metadata["_cost"]["amount"] == 3

        # root2 didn't have _cost originally, so only aggregated amount is set
        # Currency defaults to "usd" when not present in parent
        assert root2_agg.child_count == 1  # type: ignore[attr-defined]
        assert "_cost" in root2_agg.user_metadata
        assert root2_agg.user_metadata["_cost"]["amount"] == 7
        assert root2_agg.user_metadata["_cost"]["currency"] == "usd"
        assert root2_agg.user_metadata["conversationId"] == "123"


@pytest.mark.anyio
class TestListStatisticsTimeseries:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_hierarchy_stats_timeseries(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        request_event_type = EventType(
            name="request",
            label="API Request",
            organization=organization,
        )
        await buffered_save_fixture(request_event_type)

        now = utc_now()
        today = now.replace(hour=12, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        two_days_ago = today - timedelta(days=2)

        root1_p0 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            timestamp=two_days_ago,
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )
        child1_p0 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root1_p0.id,
            timestamp=two_days_ago,
            metadata={"_cost": {"amount": 5, "currency": "usd"}},
        )

        root2_p0 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            timestamp=two_days_ago,
            metadata={"_cost": {"amount": 20, "currency": "usd"}},
        )
        child2_p0 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root2_p0.id,
            timestamp=two_days_ago,
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )

        root1_p1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            timestamp=yesterday,
            metadata={"_cost": {"amount": 30, "currency": "usd"}},
        )
        child1_p1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root1_p1.id,
            timestamp=yesterday,
            metadata={"_cost": {"amount": 15, "currency": "usd"}},
        )

        root2_p1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            timestamp=yesterday,
            metadata={"_cost": {"amount": 40, "currency": "usd"}},
        )
        child2_p1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root2_p1.id,
            timestamp=yesterday,
            metadata={"_cost": {"amount": 20, "currency": "usd"}},
        )
        await flush_tinybird_events()

        result = await event_service.list_statistics_timeseries(
            session,
            auth_subject,
            start_date=two_days_ago.date(),
            end_date=today.date(),
            timezone=ZoneInfo("UTC"),
            interval=TimeInterval.day,
            aggregate_fields=("_cost.amount",),
        )

        p0_event1 = [root1_p0, child1_p0]
        p0_event2 = [root2_p0, child2_p0]
        p0_event1_cost = sum([e.user_metadata["_cost"]["amount"] for e in p0_event1])
        p0_event2_cost = sum([e.user_metadata["_cost"]["amount"] for e in p0_event2])
        p0_total_cost = p0_event1_cost + p0_event2_cost

        p1_event1 = [root1_p1, child1_p1]
        p1_event2 = [root2_p1, child2_p1]
        p1_event1_cost = sum([e.user_metadata["_cost"]["amount"] for e in p1_event1])
        p1_event2_cost = sum([e.user_metadata["_cost"]["amount"] for e in p1_event2])
        p1_total_cost = p1_event1_cost + p1_event2_cost

        all_costs = [p0_event1_cost, p0_event2_cost, p1_event1_cost, p1_event2_cost]
        total_cost = sum(all_costs)

        assert len(result.periods) == 3

        period_0_stats = result.periods[0].stats
        assert len(period_0_stats) == 1
        assert period_0_stats[0].name == "request"
        assert period_0_stats[0].occurrences == 2
        assert period_0_stats[0].customers == 1
        assert period_0_stats[0].totals["_cost_amount"] == p0_total_cost
        assert period_0_stats[0].averages["_cost_amount"] == p0_total_cost / 2
        assert float(period_0_stats[0].p10["_cost_amount"]) == pytest.approx(
            p0_event1_cost + 0.10 * (p0_event2_cost - p0_event1_cost)
        )
        assert float(period_0_stats[0].p90["_cost_amount"]) == pytest.approx(
            p0_event1_cost + 0.90 * (p0_event2_cost - p0_event1_cost)
        )
        assert float(period_0_stats[0].p99["_cost_amount"]) == pytest.approx(
            p0_event1_cost + 0.99 * (p0_event2_cost - p0_event1_cost)
        )

        period_1_stats = result.periods[1].stats
        assert len(period_1_stats) == 1
        assert period_1_stats[0].name == "request"
        assert period_1_stats[0].occurrences == 2
        assert period_1_stats[0].customers == 1
        assert period_1_stats[0].totals["_cost_amount"] == p1_total_cost
        assert period_1_stats[0].averages["_cost_amount"] == p1_total_cost / 2
        assert float(period_1_stats[0].p10["_cost_amount"]) == pytest.approx(
            p1_event1_cost + 0.10 * (p1_event2_cost - p1_event1_cost)
        )
        assert float(period_1_stats[0].p90["_cost_amount"]) == pytest.approx(
            p1_event1_cost + 0.90 * (p1_event2_cost - p1_event1_cost)
        )
        assert float(period_1_stats[0].p99["_cost_amount"]) == pytest.approx(
            p1_event1_cost + 0.99 * (p1_event2_cost - p1_event1_cost)
        )

        # Period 2 (today) should have the event type with zero values
        period_2_stats = result.periods[2].stats
        assert len(period_2_stats) == 1
        assert period_2_stats[0].name == "request"
        assert period_2_stats[0].occurrences == 0
        assert period_2_stats[0].customers == 0
        assert period_2_stats[0].totals["_cost_amount"] == 0
        assert period_2_stats[0].averages["_cost_amount"] == 0

        assert len(result.totals) == 1
        assert result.totals[0].occurrences == 4
        assert result.totals[0].customers == 1
        assert result.totals[0].totals["_cost_amount"] == total_cost
        assert result.totals[0].averages["_cost_amount"] == total_cost / 4
        sorted_costs = sorted(all_costs)
        assert float(result.totals[0].p10["_cost_amount"]) == pytest.approx(
            sorted_costs[0] + 0.10 * (sorted_costs[3] - sorted_costs[0])
        )
        assert float(result.totals[0].p90["_cost_amount"]) == pytest.approx(
            sorted_costs[0] + 0.90 * (sorted_costs[3] - sorted_costs[0])
        )
        assert float(result.totals[0].p99["_cost_amount"]) == pytest.approx(
            sorted_costs[0] + 0.99 * (sorted_costs[3] - sorted_costs[0])
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_hierarchy_stats_multiple_customers(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        request_event_type = EventType(
            name="request",
            label="API Request",
            organization=organization,
        )
        await buffered_save_fixture(request_event_type)

        customer1 = await create_customer(
            buffered_save_fixture,
            organization=organization,
            email="customer1@example.com",
        )
        customer2 = await create_customer(
            buffered_save_fixture,
            organization=organization,
            email="customer2@example.com",
        )
        customer3 = await create_customer(
            buffered_save_fixture,
            organization=organization,
            email="customer3@example.com",
        )

        now = utc_now()
        today = now.replace(hour=12, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)

        await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer1,
            name="request",
            timestamp=yesterday,
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer1,
            name="request",
            timestamp=yesterday,
            metadata={"_cost": {"amount": 20, "currency": "usd"}},
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer2,
            name="request",
            timestamp=yesterday,
            metadata={"_cost": {"amount": 30, "currency": "usd"}},
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer3,
            name="request",
            timestamp=today,
            metadata={"_cost": {"amount": 40, "currency": "usd"}},
        )
        await flush_tinybird_events()

        result = await event_service.list_statistics_timeseries(
            session,
            auth_subject,
            start_date=yesterday.date(),
            end_date=today.date(),
            timezone=ZoneInfo("UTC"),
            interval=TimeInterval.day,
            aggregate_fields=("_cost.amount",),
        )

        assert len(result.periods) == 2

        period_0_stats = result.periods[0].stats
        assert len(period_0_stats) == 1
        assert period_0_stats[0].name == "request"
        assert period_0_stats[0].occurrences == 3
        assert period_0_stats[0].customers == 2

        period_1_stats = result.periods[1].stats
        assert len(period_1_stats) == 1
        assert period_1_stats[0].name == "request"
        assert period_1_stats[0].occurrences == 1
        assert period_1_stats[0].customers == 1

        assert len(result.totals) == 1
        assert result.totals[0].occurrences == 4
        assert result.totals[0].customers == 3

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_hierarchy_stats_external_customer_not_in_db(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that external_customer_id events without a matching Customer record
        are counted as anonymous customers in the distinct count."""
        request_event_type = EventType(
            name="request",
            label="API Request",
            organization=organization,
        )
        await buffered_save_fixture(request_event_type)

        customer1 = await create_customer(
            buffered_save_fixture,
            organization=organization,
            email="customer1@example.com",
        )

        now = utc_now()
        today = now.replace(hour=12, minute=0, second=0, microsecond=0)

        await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer1,
            name="request",
            timestamp=today,
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            external_customer_id="unknown_external_customer",
            name="request",
            timestamp=today,
            metadata={"_cost": {"amount": 20, "currency": "usd"}},
        )
        await flush_tinybird_events()

        result = await event_service.list_statistics_timeseries(
            session,
            auth_subject,
            start_date=today.date(),
            end_date=today.date(),
            timezone=ZoneInfo("UTC"),
            interval=TimeInterval.day,
            aggregate_fields=("_cost.amount",),
        )

        assert len(result.periods) == 1
        period_stats = result.periods[0].stats
        assert len(period_stats) == 1
        assert period_stats[0].occurrences == 2
        assert period_stats[0].customers == 2

        assert len(result.totals) == 1
        assert result.totals[0].occurrences == 2
        assert result.totals[0].customers == 2


@pytest.mark.anyio
class TestAggregateFieldsDoNotPersist:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_aggregate_fields_do_not_modify_database(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        root = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="request",
            metadata={"_cost": {"amount": 10, "currency": "usd"}},
        )
        child = await create_event(
            buffered_save_fixture,
            organization=organization,
            customer=customer,
            name="child",
            parent_id=root.id,
            metadata={"_cost": {"amount": 5, "currency": "usd"}},
        )
        await flush_tinybird_events()

        # Store original values and IDs
        root_id = root.id
        child_id = child.id
        original_root_cost = root.user_metadata["_cost"]["amount"]
        original_child_cost = child.user_metadata["_cost"]["amount"]

        # Query with aggregate_fields multiple times
        for _ in range(3):
            events, _ = await event_service.list(
                session,
                auth_subject,
                pagination=PaginationParams(1, 10),
                aggregate_fields=["_cost.amount"],
            )
            await session.commit()

        # Fetch fresh from database to get latest values

        repo = EventRepository.from_session(session)
        root_after = await repo.get_by_id(root_id)
        child_after = await repo.get_by_id(child_id)

        # Verify database values haven't changed
        assert root_after is not None
        assert child_after is not None
        assert root_after.user_metadata["_cost"]["amount"] == original_root_cost
        assert child_after.user_metadata["_cost"]["amount"] == original_child_cost


@pytest.mark.anyio
class TestIngested:
    async def test_basic(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        customer_second: Customer,
    ) -> None:
        deleted_customer = await create_customer(
            save_fixture, organization=organization
        )
        deleted_customer.set_deleted_at()
        await save_fixture(deleted_customer)

        events = [
            await create_event(
                save_fixture,
                customer=customer,
                organization=customer.organization,
                source=EventSource.user,
            ),
            await create_event(
                save_fixture,
                customer=customer,
                organization=customer.organization,
                source=EventSource.user,
            ),
            await create_event(
                save_fixture,
                customer=customer_second,
                organization=customer_second.organization,
                source=EventSource.user,
            ),
            await create_event(
                save_fixture,
                external_customer_id="UNLINKED_EXTERNAL_CUSTOMER_ID",
                organization=organization,
                source=EventSource.user,
            ),
            await create_event(
                save_fixture,
                customer=deleted_customer,
                organization=organization,
                source=EventSource.user,
            ),
        ]

        await event_service.ingested(session, [event.id for event in events])

        enqueue_job_mock.assert_has_calls(
            [
                call("customer_meter.update_customer", customer.id),
                call("customer_meter.update_customer", customer_second.id),
            ],
            any_order=True,
        )

        tinybird_calls = [
            c for c in enqueue_job_mock.call_args_list if c.args[0] == "tinybird.ingest"
        ]
        assert len(tinybird_calls) == 1
        tinybird_payload = tinybird_calls[0].args[1]
        assert len(tinybird_payload) == len(events)
        assert {tb["id"] for tb in tinybird_payload} == {str(e.id) for e in events}

    async def test_activates_matching_customer_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = Meter(
            name="Test Meter",
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await save_fixture(meter)

        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            activated_at=None,
        )
        await save_fixture(customer_meter)

        assert customer_meter.activated_at is None

        event = await create_event(
            save_fixture,
            customer=customer,
            organization=organization,
            source=EventSource.user,
            metadata={"model": "lite", "tokens": 10},
        )

        await event_service.ingested(session, [event.id])

        await session.refresh(customer_meter)
        assert customer_meter.activated_at is not None

    async def test_does_not_activate_non_matching_customer_meter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        meter = Meter(
            name="Test Meter",
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await save_fixture(meter)

        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            activated_at=None,
        )
        await save_fixture(customer_meter)

        assert customer_meter.activated_at is None

        event = await create_event(
            save_fixture,
            customer=customer,
            organization=organization,
            source=EventSource.user,
            metadata={"model": "pro", "tokens": 10},
        )

        await event_service.ingested(session, [event.id])

        await session.refresh(customer_meter)
        assert customer_meter.activated_at is None

    async def test_activates_matching_customer_meter_with_external_customer_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            external_id="ext-customer-123",
            email="external@example.com",
        )

        meter = Meter(
            name="Test Meter",
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
            aggregation=PropertyAggregation(
                func=AggregationFunction.sum, property="tokens"
            ),
        )
        await save_fixture(meter)

        customer_meter = CustomerMeter(
            customer=customer,
            meter=meter,
            activated_at=None,
        )
        await save_fixture(customer_meter)

        assert customer_meter.activated_at is None

        event = await create_event(
            save_fixture,
            external_customer_id="ext-customer-123",
            organization=organization,
            source=EventSource.user,
            metadata={"model": "lite", "tokens": 10},
        )

        await event_service.ingested(session, [event.id])

        await session.refresh(customer_meter)
        assert customer_meter.activated_at is not None

    async def test_activates_customers_sharing_an_external_id_across_organizations(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        customer_meters: list[CustomerMeter] = []
        event_ids: list[uuid.UUID] = []
        for org in (organization, organization_second):
            customer = await create_customer(
                save_fixture, organization=org, external_id="SHARED_EXTERNAL_ID"
            )
            meter = await create_meter(save_fixture, organization=org, id=uuid.uuid4())
            customer_meter = CustomerMeter(
                customer=customer, meter=meter, activated_at=None
            )
            await save_fixture(customer_meter)
            customer_meters.append(customer_meter)
            event = await create_event(
                save_fixture,
                organization=org,
                external_customer_id="SHARED_EXTERNAL_ID",
                source=EventSource.user,
            )
            event_ids.append(event.id)

        await event_service.ingested(session, event_ids)

        for customer_meter in customer_meters:
            await session.refresh(customer_meter)
            assert customer_meter.activated_at is not None

    async def test_activation_queries_do_not_scale_with_customers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="model", operator=FilterOperator.eq, value="lite"
                    )
                ],
            ),
        )

        async def count_events_queries(customer_count: int) -> int:
            customer_meters: list[CustomerMeter] = []
            event_ids: list[uuid.UUID] = []
            for _ in range(customer_count):
                customer = await create_customer(
                    save_fixture,
                    organization=organization,
                    email=f"{uuid.uuid4()}@example.com",
                )
                customer_meter = CustomerMeter(
                    customer=customer, meter=meter, activated_at=None
                )
                await save_fixture(customer_meter)
                customer_meters.append(customer_meter)
                event = await create_event(
                    save_fixture,
                    customer=customer,
                    organization=organization,
                    source=EventSource.user,
                    metadata={"model": "lite"},
                )
                event_ids.append(event.id)

            count = 0

            def on_execute(*args: Any) -> None:
                nonlocal count
                if "FROM events" in args[2]:
                    count += 1

            bind = session.sync_session.bind
            assert bind is not None
            sqlalchemy_event.listen(bind, "before_cursor_execute", on_execute)
            try:
                await event_service.ingested(session, event_ids)
            finally:
                sqlalchemy_event.remove(bind, "before_cursor_execute", on_execute)

            for customer_meter in customer_meters:
                await session.refresh(customer_meter)
                assert customer_meter.activated_at is not None
            return count

        assert await count_events_queries(1) == await count_events_queries(3)

    # async def test_creates_meter_events_for_matching_events(
    #     self,
    #     save_fixture: SaveFixture,
    #     session: AsyncSession,
    #     organization: Organization,
    #     customer: Customer,
    # ) -> None:
    #     meter = Meter(
    #         name="Test Meter",
    #         organization=organization,
    #         filter=Filter(
    #             conjunction=FilterConjunction.and_,
    #             clauses=[
    #                 FilterClause(
    #                     property="name", operator=FilterOperator.eq, value="api.request"
    #                 )
    #             ],
    #         ),
    #         aggregation=PropertyAggregation(
    #             func=AggregationFunction.sum, property="tokens"
    #         ),
    #     )
    #     await save_fixture(meter)

    #     matching_event = await create_event(
    #         save_fixture,
    #         customer=customer,
    #         organization=organization,
    #         source=EventSource.user,
    #         name="api.request",
    #         metadata={"tokens": 100},
    #     )
    #     non_matching_event = await create_event(
    #         save_fixture,
    #         customer=customer,
    #         organization=organization,
    #         source=EventSource.user,
    #         name="other.event",
    #         metadata={"tokens": 50},
    #     )

    #     await event_service.ingested(
    #         session, [matching_event.id, non_matching_event.id]
    #     )

    #     count_result = await session.execute(
    #         select(func.count())
    #         .select_from(MeterEvent)
    #         .where(MeterEvent.meter_id == meter.id)
    #     )
    #     meter_events_count = count_result.scalar_one()
    #     assert meter_events_count == 1

    #     meter_event_result = await session.execute(
    #         select(MeterEvent).where(MeterEvent.meter_id == meter.id)
    #     )
    #     meter_event = meter_event_result.scalar_one()
    #     assert meter_event.event_id == matching_event.id
    #     assert meter_event.customer_id == customer.id


@pytest.mark.anyio
class TestIngestedFirstUserEventAt:
    async def test_enqueues_for_user_events(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                customer=customer,
                source=EventSource.user,
            )
            for _ in range(2)
        ]

        await event_service.ingested(session, [event.id for event in events])

        resolve_calls = [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "customer.resolve_first_user_event_at"
        ]
        assert resolve_calls == [
            call("customer.resolve_first_user_event_at", customer.id)
        ]

    async def test_matches_by_external_customer_id(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture, organization=organization, external_id="EXTERNAL_ID"
        )
        event = await create_event(
            save_fixture,
            organization=organization,
            external_customer_id="EXTERNAL_ID",
            source=EventSource.user,
        )

        await event_service.ingested(session, [event.id])

        enqueue_job_mock.assert_any_call(
            "customer.resolve_first_user_event_at", customer.id
        )

    async def test_system_events_do_not_enqueue(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
        )

        await event_service.ingested(session, [event.id])

        assert not [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "customer.resolve_first_user_event_at"
        ]

    async def test_skips_customers_with_an_earlier_first_user_event(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        customer.first_user_event_at = utc_now() - timedelta(days=1)
        await save_fixture(customer)
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.user,
        )

        await event_service.ingested(session, [event.id])

        assert not [
            call
            for call in enqueue_job_mock.call_args_list
            if call.args[0] == "customer.resolve_first_user_event_at"
        ]

    async def test_enqueues_for_events_before_the_first_user_event(
        self,
        enqueue_job_mock: MagicMock,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        customer.first_user_event_at = utc_now()
        await save_fixture(customer)
        event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.user,
            timestamp=utc_now() - timedelta(days=1),
        )

        await event_service.ingested(session, [event.id])

        enqueue_job_mock.assert_any_call(
            "customer.resolve_first_user_event_at", customer.id
        )


@pytest.mark.anyio
class TestSystemEvents:
    async def test_order_paid_one_time(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_one_time: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        order = await create_order(
            save_fixture,
            product=product_one_time,
            customer=customer,
            status=OrderStatus.pending,
        )

        payment = await create_payment(
            save_fixture,
            organization,
            processor_id="stripe_payment_123",
        )

        await order_service.handle_payment(session, order, payment)

        events = await get_all_by_name(session, SystemEvent.order_paid)
        assert len(events) == 1
        event = events[0]

        assert event.customer_id == customer.id
        assert event.organization_id == organization.id
        assert event.user_metadata["order_id"] == str(order.id)
        assert event.user_metadata["amount"] == order.total_amount
        assert event.user_metadata["currency"] == order.currency
        assert event.user_metadata["net_amount"] == order.net_amount
        assert event.user_metadata["tax_amount"] == order.tax_amount
        assert (
            event.user_metadata["applied_balance_amount"]
            == order.applied_balance_amount
        )
        assert event.user_metadata["discount_amount"] == order.discount_amount
        assert event.user_metadata["platform_fee"] == order.platform_fee_amount
        assert "subscription_id" not in event.user_metadata
        assert "subscription_type" not in event.user_metadata
        assert "discount_id" not in event.user_metadata

    async def test_order_paid_subscription(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            subscription=subscription,
            status=OrderStatus.pending,
        )

        payment = await create_payment(
            save_fixture,
            organization,
            processor_id="stripe_payment_123",
        )

        await order_service.handle_payment(session, order, payment)

        events = await get_all_by_name(session, SystemEvent.order_paid)
        assert len(events) == 1
        event = events[0]

        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["recurring_interval"] == "month"
        assert event.user_metadata["recurring_interval_count"] == 1

    async def test_order_paid_with_discount(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        discount = await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.once,
            organization=organization,
        )

        order = await create_order(
            save_fixture,
            product=product,
            customer=customer,
            discount=discount,
            status=OrderStatus.pending,
        )

        payment = await create_payment(
            save_fixture,
            organization,
            processor_id="stripe_payment_123",
        )

        await order_service.handle_payment(session, order, payment)

        events = await get_all_by_name(session, SystemEvent.order_paid)
        assert len(events) == 1
        event = events[0]

        assert event.user_metadata["discount_id"] == str(discount.id)

    async def test_subscription_created(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
        organization: Organization,
    ) -> None:
        checkout = await create_checkout(
            save_fixture,
            products=[product],
            status=CheckoutStatus.confirmed,
            customer=customer,
        )

        subscription, _ = await subscription_service.create_or_update_from_checkout(
            session, checkout
        )

        events = await get_all_by_name(session, SystemEvent.subscription_created)
        assert len(events) == 1
        event = events[0]

        assert event.customer_id == customer.id
        assert event.organization_id == organization.id
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["product_id"] == str(product.id)
        assert event.user_metadata["amount"] == subscription.amount
        assert event.user_metadata["currency"] == subscription.currency
        assert event.user_metadata["recurring_interval"] == "month"
        assert event.user_metadata["recurring_interval_count"] == 1
        assert "started_at" in event.user_metadata

    async def test_subscription_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        async with SubscriptionUpdateContext(
            session, subscription, subscription_service
        ) as ctx:
            await subscription_service.cancel(
                session,
                ctx,
                subscription,
                customer_reason=CustomerCancellationReason.too_expensive,
                customer_comment="Too pricey for me",
            )

        events = await get_all_by_name(session, SystemEvent.subscription_canceled)
        assert len(events) == 1
        event = events[0]

        assert event.customer_id == customer.id
        assert event.user_metadata["subscription_id"] == str(subscription.id)
        assert event.user_metadata["amount"] == subscription.amount
        assert event.user_metadata["currency"] == subscription.currency
        assert (
            event.user_metadata["recurring_interval"]
            == subscription.recurring_interval.value
        )
        assert (
            event.user_metadata["recurring_interval_count"]
            == subscription.recurring_interval_count
        )
        assert event.user_metadata["customer_cancellation_reason"] == "too_expensive"
        assert (
            event.user_metadata["customer_cancellation_comment"] == "Too pricey for me"
        )
        assert "canceled_at" in event.user_metadata
        assert "ends_at" in event.user_metadata
