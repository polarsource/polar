from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx2 import AsyncClient

from polar.auth.models import AuthSubject, Platform
from polar.integrations.tinybird.client import TinybirdClient
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.models import Customer, Event, Organization, UserOrganization
from polar.version import V2026_10, V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event, create_event_type, create_meter


@pytest.fixture
async def event_organization_second(
    save_fixture: SaveFixture,
    organization_second: Organization,
) -> Event:
    return await create_event(save_fixture, organization=organization_second)


@pytest.mark.anyio
class TestListEvents:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/")

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(scopes=set()),
        AuthSubjectFixture(subject="platform", scopes=set()),
    )
    async def test_missing_scope(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get("/v1/events/")

        assert response.status_code == 403

    @pytest.mark.auth
    async def test_invalid_filter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get("/v1/events/", params={"filter": "hello"})

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_filter(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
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

        filter = Filter(
            conjunction=FilterConjunction.and_,
            clauses=[
                FilterClause(
                    property="tokens",
                    operator=FilterOperator.gt,
                    value=50,
                )
            ],
        )
        response = await client.get(
            "/v1/events/", params={"filter": filter.model_dump_json()}
        )

        assert response.status_code == 200
        json = response.json()

        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(event2.id)

    @pytest.mark.auth
    async def test_query_matches_external_id(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event = await create_event(
            buffered_save_fixture,
            organization=organization,
            external_id="ext_evt_123",
        )
        await create_event(buffered_save_fixture, organization=organization)

        await flush_tinybird_events()

        response = await client.get(
            "/v1/events/",
            params={"organization_id": str(organization.id), "query": "ext_evt_123"},
        )

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
        assert json["items"][0]["id"] == str(event.id)

    @pytest.mark.auth
    async def test_children_sorting(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that children are sorted according to sorting parameter."""
        base_time = utc_now()

        root_event1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="root1",
            timestamp=base_time - timedelta(hours=10),
        )

        root_event2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="root2",
            timestamp=base_time - timedelta(hours=5),
        )

        child1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child1",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=3),
        )

        child2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child2",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=1),
        )

        child3 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child3",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=2),
        )

        await flush_tinybird_events()

        # Test descending sort (newest first) - no depth returns all events
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "sorting": "-timestamp",
            },
        )

        assert response.status_code == 200
        json = response.json()

        items = json["items"]
        assert len(items) == 5

        # All events should be sorted newest to oldest
        assert items[0]["id"] == str(child2.id)  # 1 hours ago
        assert items[1]["id"] == str(child3.id)  # 2 hours ago
        assert items[2]["id"] == str(child1.id)  # 3 hours ago
        assert items[3]["id"] == str(root_event2.id)  # 5 hours ago
        assert items[4]["id"] == str(root_event1.id)  # 10 hours ago
        assert items[4]["child_count"] == 3

        # Query children with descending sort (parent_id excludes the parent itself)
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "parent_id": str(root_event1.id),
                "sorting": "-timestamp",
                "depth": "1",
            },
        )

        assert response.status_code == 200
        json = response.json()
        items = json["items"]
        assert len(items) == 3  # only children, not parent
        assert items[0]["id"] == str(child2.id)  # 1 hour ago
        assert items[1]["id"] == str(child3.id)  # 2 hours ago
        assert items[2]["id"] == str(child1.id)  # 3 hours ago

        # Test ascending sort (oldest first) - no depth returns all events
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "sorting": "timestamp",
            },
        )

        assert response.status_code == 200
        json = response.json()

        items = json["items"]
        assert len(items) == 5

        # All events should be sorted oldest to newest
        assert items[0]["id"] == str(root_event1.id)  # 10 hours ago
        assert items[1]["id"] == str(root_event2.id)  # 5 hours ago
        assert items[2]["id"] == str(child1.id)  # 3 hours ago
        assert items[3]["id"] == str(child3.id)  # 2 hours ago
        assert items[4]["id"] == str(child2.id)  # 1 hours ago

        # Query children with ascending sort (parent_id excludes the parent itself)
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "parent_id": str(root_event1.id),
                "sorting": "timestamp",
                "depth": "1",
            },
        )

        assert response.status_code == 200
        json = response.json()
        items = json["items"]
        assert len(items) == 3  # only children, not parent
        assert items[0]["id"] == str(child1.id)  # 3 hours ago
        assert items[1]["id"] == str(child3.id)  # 2 hours ago
        assert items[2]["id"] == str(child2.id)  # 1 hour ago

    @pytest.mark.auth
    async def test_depth_filtering(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that depth parameter correctly filters events by hierarchy level."""
        base_time = utc_now()

        root_event1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="root1",
            timestamp=base_time - timedelta(hours=10),
        )

        root_event2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="root2",
            timestamp=base_time - timedelta(hours=5),
        )

        child1 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child1",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=3),
        )

        child2 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child2",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=1),
        )

        child3 = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="child3",
            parent_id=root_event1.id,
            timestamp=base_time - timedelta(hours=2),
        )

        await flush_tinybird_events()

        # Test descending sort (newest first) - depth=0 returns only root events
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "sorting": "-timestamp",
                "depth": "0",
            },
        )

        assert response.status_code == 200
        json = response.json()

        items = json["items"]
        assert len(items) == 2

        # Root events should be sorted newest to oldest
        assert items[0]["id"] == str(root_event2.id)  # 5 hours ago
        assert items[1]["id"] == str(root_event1.id)  # 10 hours ago
        assert items[1]["child_count"] == 3

        # Query children with descending sort (parent_id excludes the parent itself)
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "parent_id": str(root_event1.id),
                "sorting": "-timestamp",
                "depth": "1",
            },
        )

        assert response.status_code == 200
        json = response.json()
        items = json["items"]
        assert len(items) == 3  # only children, not parent
        assert items[0]["id"] == str(child2.id)  # 1 hour ago
        assert items[1]["id"] == str(child3.id)  # 2 hours ago
        assert items[2]["id"] == str(child1.id)  # 3 hours ago

        # Test ascending sort (oldest first) - depth=0 returns only root events
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "sorting": "timestamp",
                "depth": "0",
            },
        )

        assert response.status_code == 200
        json = response.json()

        items = json["items"]
        assert len(items) == 2

        # Root events should be sorted oldest to newest
        assert items[0]["id"] == str(root_event1.id)  # 10 hours ago
        assert items[1]["id"] == str(root_event2.id)  # 5 hours ago

        # Query children with ascending sort (parent_id excludes the parent itself)
        response = await client.get(
            "/v1/events/",
            params={
                "organization_id": str(organization.id),
                "parent_id": str(root_event1.id),
                "sorting": "timestamp",
                "depth": "1",
            },
        )

        assert response.status_code == 200
        json = response.json()
        items = json["items"]
        assert len(items) == 3  # only children, not parent
        assert items[0]["id"] == str(child1.id)  # 3 hours ago
        assert items[1]["id"] == str(child3.id)  # 2 hours ago
        assert items[2]["id"] == str(child2.id)  # 1 hour ago


@pytest.mark.anyio
class TestIngest:
    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_requires_single_organization(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[Platform],
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        payload = {"events": [{"name": "usage", "external_customer_id": "customer"}]}
        endpoint = "/v1/events/ingest"
        assert (await client.post(endpoint, json=payload)).status_code == 403
        auth_subject.organization_ids = frozenset(
            {organization.id, organization_second.id}
        )
        assert (await client.post(endpoint, json=payload)).status_code == 403
        auth_subject.organization_ids = frozenset({organization.id})
        response = await client.post(endpoint, json=payload)
        assert response.status_code == 200
        assert response.json()["inserted"] == 1
        payload["events"][0]["organization_id"] = str(organization_second.id)
        assert (await client.post(endpoint, json=payload)).status_code == 422

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth(AuthSubjectFixture(subject="platform"))
    async def test_platform_explicit_organization(
        self,
        client: AsyncClient,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        event = {
            "name": "usage",
            "external_customer_id": "customer",
            "organization_id": str(organization.id),
        }
        endpoint = "/v1/events/ingest"
        assert (
            await client.post(endpoint, json={"events": [event]})
        ).status_code == 200
        event["organization_id"] = str(organization_second.id)
        assert (
            await client.post(endpoint, json={"events": [event]})
        ).status_code == 422

    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/events/ingest", json={"events": []})

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize(
        "events",
        [
            [
                {
                    "name": "event1",
                    "external_customer_id": "CUSTOMER_ID",
                    "metadata": {"usage": 127.32},
                }
            ]
        ],
    )
    async def test_valid(
        self, events: list[dict[str, Any]], client: AsyncClient
    ) -> None:
        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == 200
        json = response.json()
        assert json == {"inserted": len(events), "duplicates": 0}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize(
        ("ahead", "status_code"),
        [(timedelta(seconds=2), 200), (timedelta(minutes=1), 422)],
    )
    async def test_timestamp_ahead_of_the_clock(
        self, ahead: timedelta, status_code: int, client: AsyncClient
    ) -> None:
        # The sender's clock may run a little ahead: one such event does not cost the
        # others of its request their ingestion.
        events = [
            {"name": "event1", "external_customer_id": "CUSTOMER_ID"},
            {
                "name": "event1",
                "external_customer_id": "CUSTOMER_ID",
                "timestamp": (utc_now() + ahead).isoformat(),
            },
        ]

        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == status_code

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_2027_01_organization_token(self, client: AsyncClient) -> None:
        events = [{"name": "event1", "external_customer_id": "CUSTOMER_ID"}]

        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == 200

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_2027_01_user_session(
        self, client: AsyncClient, user_organization: UserOrganization
    ) -> None:
        events = [
            {
                "name": "event1",
                "external_customer_id": "CUSTOMER_ID",
                "organization_id": str(user_organization.organization_id),
            }
        ]

        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == 403

    @pytest.mark.api_version(V2026_10)
    @pytest.mark.auth
    async def test_2026_10_user_session(
        self, client: AsyncClient, user_organization: UserOrganization
    ) -> None:
        events = [
            {
                "name": "event1",
                "external_customer_id": "CUSTOMER_ID",
                "organization_id": str(user_organization.organization_id),
            }
        ]

        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == 200

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    @pytest.mark.parametrize(
        ("fields", "conflict"),
        [
            (
                {"customer_id", "external_customer_id"},
                "customer_id and external_customer_id",
            ),
            (
                {"customer_id", "external_member_id"},
                "customer_id and external_member_id",
            ),
            (
                {"external_customer_id", "member_id"},
                "member_id and external_customer_id",
            ),
        ],
    )
    async def test_polar_and_external_ids(
        self,
        fields: set[str],
        conflict: str,
        api_version: APIVersion,
        client: AsyncClient,
        customer_external_id: Customer,
    ) -> None:
        event = {
            "name": "event1",
            "customer_id": str(customer_external_id.id),
            "external_customer_id": customer_external_id.external_id,
            "member_id": str(uuid4()),
            "external_member_id": "ext_member_123",
        }
        events = [
            {key: value for key, value in event.items() if key in fields | {"name"}}
        ]

        response = await client.post("/v1/events/ingest", json={"events": events})

        if api_version == V2027_01:
            assert response.status_code == 422
            error = response.json()["detail"][0]
            assert error["loc"] == ["body", "events", 0]
            assert conflict in error["msg"]
        else:
            assert response.status_code == 200

    @pytest.mark.api_version(V2026_10, V2027_01)
    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_can_ingest_events_without_organization_id(
        self, client: AsyncClient
    ) -> None:
        events = [{"name": "event1", "external_customer_id": "CUSTOMER_ID"}]

        response = await client.post("/v1/events/ingest", json={"events": events})

        assert response.status_code == 200
        assert response.json() == {"inserted": 1, "duplicates": 0}


SQLI_PAYLOADS = [
    pytest.param("' OR '1'='1", id="string-breakout"),
    pytest.param("_cost.amount' --", id="comment-injection"),
    pytest.param("x}' AS NUMERIC)); DROP TABLE events --", id="drop-table"),
    pytest.param(
        'x}\' AS NUMERIC) + (SELECT count(*) FROM "user"))--',
        id="subquery-exfil",
    ),
    pytest.param(
        "x}', (SELECT to_jsonb(email) FROM users LIMIT 1), true)--",
        id="jsonb-set-exfil",
    ),
    pytest.param(
        "}||(SELECT CASE WHEN (SELECT 1)=1 THEN pg_sleep(3) END)--",
        id="sleep-injection",
    ),
]


@pytest.mark.anyio
class TestAggregateFieldsValidation:
    """Malicious aggregate_fields values must be rejected with 422 before
    reaching any SQL execution path."""

    @pytest.mark.auth
    @pytest.mark.parametrize("payload", SQLI_PAYLOADS)
    async def test_list(
        self,
        payload: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/events/",
            params={"aggregate_fields": payload},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.parametrize("payload", SQLI_PAYLOADS)
    async def test_get(
        self,
        payload: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            f"/v1/events/{uuid4()}",
            params={"aggregate_fields": payload},
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.parametrize("payload", SQLI_PAYLOADS)
    async def test_statistics_timeseries(
        self,
        payload: str,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        today = datetime.now(UTC).date()
        response = await client.get(
            "/v1/events/statistics/timeseries",
            params={
                "aggregate_fields": payload,
                "start_date": str(today - timedelta(days=7)),
                "end_date": str(today),
                "interval": "day",
            },
        )

        assert response.status_code == 422


@pytest.mark.anyio
class TestGetStatisticsByType:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-type")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-type")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_counts_matching_events_per_type(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        upload = await create_event_type(
            buffered_save_fixture, organization=organization, name="upload"
        )
        inference = await create_event_type(
            buffered_save_fixture, organization=organization, name="inference"
        )
        now = utc_now()
        root = await create_event(
            buffered_save_fixture,
            organization=organization,
            name="upload",
            event_type=upload,
            timestamp=now - timedelta(minutes=10),
        )
        for _ in range(2):
            await create_event(
                buffered_save_fixture,
                organization=organization,
                name="inference",
                event_type=inference,
                parent_id=root.id,
                root_id=root.id,
                timestamp=now - timedelta(minutes=9),
            )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            name="upload",
            event_type=upload,
            timestamp=now - timedelta(days=2),
        )

        await flush_tinybird_events()

        response = await client.get(
            "/v1/events/statistics/by-type",
            params={
                "organization_id": str(organization.id),
                "start_timestamp": (now - timedelta(hours=1)).isoformat(),
                "end_timestamp": now.isoformat(),
            },
        )

        assert response.status_code == 200
        counts = {
            item["name"]: item["occurrences"] for item in response.json()["items"]
        }
        assert counts == {"inference": 2, "upload": 1}


@pytest.mark.anyio
class TestGetHistogram:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/histogram")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_end_before_start(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        now = utc_now()
        response = await client.get(
            "/v1/events/statistics/histogram",
            params={
                "start_timestamp": now.isoformat(),
                "end_timestamp": (now - timedelta(minutes=1)).isoformat(),
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_minute_buckets(
        self,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        start = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        root = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=start + timedelta(minutes=2, seconds=10),
        )
        await create_event(
            buffered_save_fixture, organization=organization, timestamp=start
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            parent_id=root.id,
            timestamp=start + timedelta(minutes=2, seconds=50),
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=start + timedelta(minutes=29, seconds=30),
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=start + timedelta(minutes=31),
        )

        await flush_tinybird_events()

        response = await client.get(
            "/v1/events/statistics/histogram",
            params={
                "organization_id": str(organization.id),
                "start_timestamp": start.isoformat(),
                "end_timestamp": (start + timedelta(minutes=30)).isoformat(),
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["interval_seconds"] == 60
        counts = [bucket["count"] for bucket in json["buckets"]]
        assert len(counts) == 30
        assert counts[0] == 1
        assert counts[2] == 2
        assert counts[29] == 1
        assert sum(counts) == 4

    @pytest.mark.auth
    async def test_meter_id(
        self,
        save_fixture: SaveFixture,
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="inference"
                    )
                ],
            ),
        )
        start = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        for name in ("inference", "inference", "upload"):
            await create_event(
                buffered_save_fixture,
                organization=organization,
                name=name,
                timestamp=start + timedelta(minutes=1),
            )

        await flush_tinybird_events()

        response = await client.get(
            "/v1/events/statistics/histogram",
            params={
                "organization_id": str(organization.id),
                "start_timestamp": start.isoformat(),
                "end_timestamp": (start + timedelta(minutes=30)).isoformat(),
                "meter_id": str(meter.id),
            },
        )

        assert response.status_code == 200
        assert sum(bucket["count"] for bucket in response.json()["buckets"]) == 2


@pytest.mark.anyio
class TestGetStatisticsByProperty:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-property")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-property")

        assert response.status_code == 401


@pytest.mark.anyio
class TestGetStatisticsByCustomer:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-customer")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-customer")

        assert response.status_code == 401


@pytest.mark.anyio
class TestGetStatisticsByVariance:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-variance")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/by-variance")

        assert response.status_code == 401


@pytest.mark.anyio
class TestListStatisticsTimeseries:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/timeseries")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/statistics/timeseries")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_interval_too_small_for_range(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.get(
            "/v1/events/statistics/timeseries",
            params={
                "start_date": "2023-01-01",
                "end_date": "2024-12-31",
                "interval": "day",
            },
        )

        assert response.status_code == 422
        msg = response.json()["detail"][0]["msg"]
        assert "too small" in msg.lower()
        assert "too big" not in msg.lower()


@pytest.mark.anyio
class TestListEventNames:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/events/names")

        assert response.status_code == 401


@pytest.mark.anyio
class TestGetEvent:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/events/{uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_agent_is_rejected(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/events/{uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_event(
        self,
        client: AsyncClient,
        tinybird_client: TinybirdClient,
        user_organization: UserOrganization,
        event_organization_second: Event,
    ) -> None:
        response = await client.get(f"/v1/events/{event_organization_second.id}")

        assert response.status_code == 404
