import uuid
from datetime import timedelta

import pytest
from httpx2 import AsyncClient

from polar.kit.utils import utc_now
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.meter.repository import MeterRepository
from polar.models import (
    Catalog,
    CatalogMeter,
    Meter,
    Organization,
    Reducer,
    ReducerBucket,
    User,
    UserOrganization,
)
from polar.models.catalog import CatalogStatus
from polar.postgres import AsyncSession
from polar.reducer.service import REDUCER_BUCKET_SIZE, get_reducer_bucket_start
from polar.version import V2026_04, V2026_10, V2027_01
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event, create_meter, create_reducer


@pytest.fixture
async def meter_organization_second(
    save_fixture: SaveFixture,
    organization_second: Organization,
) -> Meter:
    return await create_meter(
        save_fixture,
        id=uuid.uuid4(),
        organization=organization_second,
    )


@pytest.mark.anyio
class TestListMeters:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/meters/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_does_not_see_other_organization_meters(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        response = await client.get("/v1/meters/")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 0

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_filter_by_external_id(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        deleted_meter = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
        )
        deleted_meter.set_deleted_at()
        await save_fixture(deleted_meter)
        meter = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
        )
        archived_meter = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="legacy",
        )
        archived_meter.archived_at = utc_now()
        await save_fixture(archived_meter)
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="requests",
        )

        response = await client.get(
            "/v1/meters/", params={"external_id": ["tokens", "legacy", "missing"]}
        )

        assert response.status_code == 200
        json = response.json()
        assert {item["id"] for item in json["items"]} == {
            str(meter.id),
            str(archived_meter.id),
        }

    @pytest.mark.auth
    @pytest.mark.api_version(V2027_01)
    async def test_filter_by_catalog(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        archived = Catalog(
            organization=organization,
            status=CatalogStatus.archived,
            published_at=utc_now(),
        )
        await save_fixture(archived)
        previous = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
            is_current=False,
            catalog=archived,
        )
        await save_fixture(
            CatalogMeter(catalog=archived, meter=previous, external_id="tokens")
        )
        current = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tokens",
        )

        by_status = await client.get(
            "/v1/meters/", params={"catalog_status": "archived"}
        )
        by_id = await client.get("/v1/meters/", params={"catalog_id": str(archived.id)})
        live = await client.get("/v1/meters/", params={"catalog_status": "live"})

        assert [
            [
                (item["id"], item["is_current"], item["catalog_id"])
                for item in response.json()["items"]
            ]
            for response in (by_status, by_id, live)
        ] == [
            [(str(previous.id), False, str(archived.id))],
            [(str(previous.id), False, str(archived.id))],
            [(str(current.id), True, None)],
        ]

    @pytest.mark.auth
    @pytest.mark.api_version(V2026_10)
    async def test_version_fields_hidden_before_2027_01(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_meter(save_fixture, organization=organization, id=uuid.uuid4())

        response = await client.get("/v1/meters/")

        assert response.status_code == 200
        [item] = response.json()["items"]
        assert "is_current" not in item
        assert "catalog_id" not in item


@pytest.mark.anyio
class TestGetMetersActivity:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(
            "/v1/meters/activity", params={"id": str(uuid.uuid4())}
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_last_event_at(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        idle_meter = await create_meter(
            save_fixture, id=uuid.uuid4(), organization=organization
        )
        now = utc_now()
        events = [
            await create_event(
                save_fixture,
                organization=organization,
                ingested_at=ingested_at,
                meter=meter,
            )
            for ingested_at in (now - timedelta(days=2), now - timedelta(hours=1))
        ]

        response = await client.get(
            "/v1/meters/activity",
            params=[
                ("id", str(meter.id)),
                ("id", str(idle_meter.id)),
                ("id", str(meter_organization_second.id)),
            ],
        )

        assert response.status_code == 200
        activity = {item["meter_id"]: item for item in response.json()}
        assert set(activity) == {str(meter.id), str(idle_meter.id)}
        assert activity[str(idle_meter.id)]["last_event_id"] is None
        assert activity[str(idle_meter.id)]["last_event_at"] is None
        assert activity[str(meter.id)]["last_event_id"] == str(events[-1].id)
        assert activity[str(meter.id)]["last_event_at"] is not None

    @pytest.mark.auth
    async def test_reducer(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meters: dict[str, Meter] = {}
        reducers: dict[str, Reducer] = {}
        for name in ("recent", "older", "idle"):
            meters[name] = await create_meter(
                save_fixture,
                id=uuid.uuid4(),
                organization=organization,
                filter=Filter(
                    conjunction=FilterConjunction.and_,
                    clauses=[
                        FilterClause(
                            property="name", operator=FilterOperator.eq, value=name
                        )
                    ],
                ),
            )
            reducers[name] = await create_reducer(
                save_fixture, organization=organization, meters=[meters[name]]
            )
        now = utc_now()
        recent_event = await create_event(
            save_fixture, organization=organization, name="recent", timestamp=now
        )
        slot_start = get_reducer_bucket_start(now - timedelta(days=2))
        await save_fixture(
            ReducerBucket(
                organization=organization,
                reducer=reducers["older"],
                bucket_start=slot_start,
                bucket_end=slot_start + REDUCER_BUCKET_SIZE,
                count=1,
            )
        )
        older_event = await create_event(
            save_fixture,
            organization=organization,
            name="older",
            timestamp=slot_start + timedelta(minutes=1),
            ingested_at=slot_start + timedelta(minutes=1),
        )
        await create_event(
            save_fixture,
            organization=organization,
            name="older",
            timestamp=now - timedelta(days=3),
            ingested_at=now - timedelta(days=3),
        )

        response = await client.get(
            "/v1/meters/activity",
            params=[("id", str(meter.id)) for meter in meters.values()],
        )

        assert response.status_code == 200
        activity = {item["meter_id"]: item["last_event_id"] for item in response.json()}
        assert activity == {
            str(meters["recent"].id): str(recent_event.id),
            str(meters["older"].id): str(older_event.id),
            str(meters["idle"].id): None,
        }


@pytest.mark.anyio
class TestGetMeter:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/meters/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_meter(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        response = await client.get(f"/v1/meters/{meter_organization_second.id}")

        assert response.status_code == 404


@pytest.mark.anyio
class TestGetExternalMeter:
    @pytest.mark.api_version(V2027_01)
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 401

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="tool_call"
        )

        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 200
        assert response.json()["id"] == str(meter.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_returns_the_current_version(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tool_call",
            is_current=False,
        )
        current = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="tool_call",
        )

        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 200
        assert response.json()["id"] == str(current.id)

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_meter(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization_second: Organization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization_second, external_id="tool_call"
        )

        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_ambiguous_across_organizations(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user: User,
        user_organization: UserOrganization,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )
        for org in (organization, organization_second):
            await create_meter(
                save_fixture,
                id=uuid.uuid4(),
                organization=org,
                external_id="tool_call",
            )

        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 409

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_not_available_before_2027_01(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="tool_call"
        )

        response = await client.get("/v1/meters/external/tool_call")

        assert response.status_code == 404


@pytest.mark.anyio
class TestGetMeterQuantities:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/meters/{uuid.uuid4()}/quantities")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_meter_quantities(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        response = await client.get(
            f"/v1/meters/{meter_organization_second.id}/quantities",
            params={
                "start_timestamp": "2024-01-01T00:00:00Z",
                "end_timestamp": "2024-01-31T00:00:00Z",
                "interval": "day",
            },
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_interval_too_small_for_range(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        response = await client.get(
            f"/v1/meters/{meter.id}/quantities",
            params={
                "start_timestamp": "2024-01-01T00:00:00Z",
                "end_timestamp": "2024-01-31T00:00:00Z",
                "interval": "hour",
            },
        )

        assert response.status_code == 422
        msg = response.json()["detail"][0]["msg"]
        assert "too small" in msg.lower()
        assert "too big" not in msg.lower()


@pytest.mark.anyio
class TestCreateMeter:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/meters/")

        assert response.status_code == 401

    @pytest.mark.api_version(V2026_04, V2026_10)
    @pytest.mark.auth
    async def test_external_id_ignored_before_2027_01(
        self,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/meters/",
            json={
                "name": "Meter",
                "organization_id": str(organization.id),
                "external_id": "ext_1337",
                "filter": {"conjunction": "and", "clauses": []},
                "aggregation": {"func": "count"},
            },
        )

        assert response.status_code == 201
        json = response.json()
        assert "external_id" not in json
        meter = await MeterRepository.from_session(session).get_by_id(json["id"])
        assert meter is not None
        assert meter.external_id is None

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_id_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/meters/",
            json={
                "name": "Meter",
                "organization_id": str(organization.id),
                "external_id": "ext_1337",
                "filter": {"conjunction": "and", "clauses": []},
                "aggregation": {"func": "count"},
            },
        )

        assert response.status_code == 201
        assert response.json()["external_id"] == "ext_1337"


@pytest.mark.anyio
class TestUpdateMeter:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.patch(f"/v1/meters/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_update_other_organization_meter(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        response = await client.patch(
            f"/v1/meters/{meter_organization_second.id}",
            json={"name": "Updated"},
        )

        assert response.status_code == 404
