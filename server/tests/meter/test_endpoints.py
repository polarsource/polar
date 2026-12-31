import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.catalog.repository import CatalogRepository
from polar.enums import SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.meter.aggregation import LastAggregation
from polar.meter.filter import Filter, FilterClause, FilterConjunction, FilterOperator
from polar.meter.repository import MeterRepository
from polar.meter.unit import MeterUnit
from polar.models import (
    Catalog,
    CatalogMeter,
    Meter,
    Organization,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.version import V2026_04, V2026_10, V2027_01
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_event,
    create_meter,
    create_product,
    set_product_benefits,
)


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
        buffered_save_fixture: SaveFixture,
        flush_tinybird_events: Callable[[], Awaitable[None]],
        organization: Organization,
        user_organization: UserOrganization,
        meter_organization_second: Meter,
    ) -> None:
        meter = await create_meter(buffered_save_fixture, organization=organization)
        idle_meter = await create_meter(
            buffered_save_fixture,
            id=uuid.uuid4(),
            organization=organization,
            filter=Filter(
                conjunction=FilterConjunction.and_,
                clauses=[
                    FilterClause(
                        property="name", operator=FilterOperator.eq, value="idle"
                    )
                ],
            ),
        )
        now = utc_now()
        last_event = await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=now - timedelta(days=2),
            ingested_at=now - timedelta(minutes=1),
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            timestamp=now - timedelta(hours=1),
            ingested_at=now - timedelta(hours=1),
        )
        await create_event(
            buffered_save_fixture,
            organization=organization,
            name="other",
            ingested_at=now,
        )
        await flush_tinybird_events()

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
        assert activity[str(meter.id)]["last_event_id"] == str(last_event.id)
        assert datetime.fromisoformat(
            activity[str(meter.id)]["last_event_at"]
        ) == last_event.ingested_at.replace(
            microsecond=last_event.ingested_at.microsecond // 1000 * 1000
        )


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

    @pytest.mark.auth
    async def test_last_meter_rejected_on_legacy_quantities(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        last_meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=LastAggregation(property="seats"),
        )
        response = await client.get(
            f"/v1/meters/{last_meter.id}/quantities",
            params={
                "start_timestamp": "2024-01-01T00:00:00Z",
                "end_timestamp": "2024-01-31T00:00:00Z",
                "interval": "day",
            },
        )

        assert response.status_code == 400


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

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_last_aggregation_2027_01(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/meters/",
            json={
                "name": "Seats",
                "organization_id": str(organization.id),
                "filter": {"conjunction": "and", "clauses": []},
                "aggregation": {"func": "last", "property": "seats"},
            },
        )

        assert response.status_code == 201
        assert response.json()["aggregation"] == {"func": "last", "property": "seats"}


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


@pytest.fixture
async def meter(save_fixture: SaveFixture, organization: Organization) -> Meter:
    meter = await create_meter(
        save_fixture,
        organization=organization,
        external_id="api-calls",
        last_billed_event=await create_event(save_fixture, organization=organization),
        user_metadata={"team": "api"},
    )
    meter.unit = MeterUnit.custom
    meter.custom_label = "request"
    meter.custom_multiplier = 1000
    await save_fixture(meter)
    return meter


def next_version_payload(meter: Meter) -> dict[str, Any]:
    return {
        "external_id": meter.external_id,
        "name": meter.name,
        "organization_id": str(meter.organization_id),
        "filter": {"conjunction": "and", "clauses": []},
        "aggregation": {"func": "count"},
    }


def credits_payload(meter_id: str) -> dict[str, Any]:
    return {
        "type": "meter_credit",
        "properties": {"meter_id": meter_id, "units": 100, "rollover": False},
    }


def metered_price_payload(meter_id: str) -> dict[str, Any]:
    return {
        "amount_type": "metered_unit",
        "price_currency": "usd",
        "unit_amount": 1,
        "meter_id": meter_id,
    }


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled", "user_organization")
class TestCatalogVersioning:
    async def test_draft_version_is_created_with_the_benefits_and_products_using_it(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        meter: Meter,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
            external_id="credits",
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
            external_id="pro",
        )
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        send = mocker.spy(webhook_service, "send")
        payload = next_version_payload(meter)

        response = await client.post("/v1/meters/", json=payload)

        assert response.status_code == 201
        version = response.json()
        assert version["id"] != str(meter.id)
        assert version["is_current"] is False
        assert version["custom_label"] == "request"
        assert version["custom_multiplier"] == 1000
        assert version["metadata"] == {"team": "api"}
        assert [call.args[2] for call in send.call_args_list] == [
            WebhookEventType.benefit_created,
            WebhookEventType.product_created,
        ]

        response = await client.get(
            "/v1/products/", params={"organization_id": str(organization.id)}
        )
        products = {item["is_current"]: item for item in response.json()["items"]}
        for is_current, meter_id in ((True, str(meter.id)), (False, version["id"])):
            [price] = products[is_current]["prices"]
            assert price["meter_id"] == meter_id
            [credits] = products[is_current]["benefits"]
            assert credits["properties"]["meter_id"] == meter_id

        response = await client.post("/v1/meters/", json=payload)

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogDraftVersionExists"

        response = await client.patch(
            f"/v1/meters/{version['id']}",
            json={"aggregation": {"func": "sum", "property": "tokens"}},
        )

        assert response.status_code == 200

    async def test_next_version_with_another_unit_drops_the_custom_label(
        self, client: AsyncClient, meter: Meter
    ) -> None:
        response = await client.post(
            "/v1/meters/", json={**next_version_payload(meter), "unit": "token"}
        )

        assert response.status_code == 201
        assert response.json()["unit"] == "token"
        assert response.json()["custom_label"] is None
        assert response.json()["custom_multiplier"] is None

    async def test_update_rejected(self, client: AsyncClient, meter: Meter) -> None:
        response = await client.patch(f"/v1/meters/{meter.id}", json={"name": "Calls"})

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogVersionNotEditable"

        response = await client.post("/v1/meters/", json=next_version_payload(meter))
        response = await client.patch(
            f"/v1/meters/{response.json()['id']}", json={"external_id": "requests"}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

    async def test_draft_benefit_and_product_use_the_draft_version(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        organization: Organization,
        meter: Meter,
    ) -> None:
        live_id = str(meter.id)
        response = await client.post("/v1/meters/", json=next_version_payload(meter))
        version_id = response.json()["id"]

        response = await client.post(
            "/v1/benefits/",
            json={
                **credits_payload(live_id),
                "external_id": "credits",
                "description": "Credits",
                "organization_id": str(organization.id),
            },
        )

        assert response.json()["properties"]["meter_id"] == version_id

        send = mocker.spy(webhook_service, "send")
        response = await client.patch(
            f"/v1/benefits/{response.json()['id']}", json=credits_payload(live_id)
        )

        assert response.json()["properties"]["meter_id"] == version_id
        assert [call.args[2] for call in send.call_args_list] == [
            WebhookEventType.benefit_updated
        ]

        response = await client.post(
            "/v1/products/",
            json={
                "external_id": "pro",
                "name": "Pro",
                "organization_id": str(organization.id),
                "recurring_interval": "month",
                "prices": [metered_price_payload(live_id)],
            },
        )

        [price] = response.json()["prices"]
        assert price["meter_id"] == version_id

        product_url = f"/v1/products/{response.json()['id']}"
        response = await client.patch(
            product_url, json={"prices": [metered_price_payload(live_id)]}
        )

        [price] = response.json()["prices"]
        assert price["meter_id"] == version_id

        response = await client.patch(
            product_url,
            json={"prices": [{"id": price["id"]}, metered_price_payload(live_id)]},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "prices", 1, "meter_id"]

    async def test_archive_removes_an_unused_meter_from_the_draft(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        meter: Meter,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
            external_id="credits",
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(meter, Decimal(1), None, "usd")],
            external_id="pro",
        )
        archive = {"is_archived": True}

        for user_url in (
            f"/v1/benefits/{benefit.id}",
            f"/v1/products/{product.id}",
        ):
            response = await client.patch(f"/v1/meters/{meter.id}", json=archive)

            assert response.status_code == 409
            assert response.json()["error"] == "CatalogMeterInUse"

            await client.delete(user_url)

        response = await client.patch(
            f"/v1/meters/{meter.id}", json={**archive, "name": "Calls"}
        )

        assert response.status_code == 422

        response = await client.patch(f"/v1/meters/{meter.id}", json=archive)

        assert response.status_code == 200
        assert response.json()["is_current"] is True

        draft = await CatalogRepository.from_session(session).get_draft(organization.id)
        assert draft is not None
        await client.post(f"/v1/catalogs/{draft.id}/publish")

        response = await client.get(f"/v1/meters/{meter.id}")
        assert response.json()["is_current"] is False

    async def test_archive_deletes_a_meter_only_the_draft_has(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.post(
            "/v1/meters/",
            json={
                "external_id": "mistake",
                "name": "Mistake",
                "organization_id": str(organization.id),
                "filter": {"conjunction": "and", "clauses": []},
                "aggregation": {"func": "count"},
            },
        )
        meter_url = f"/v1/meters/{response.json()['id']}"

        response = await client.patch(meter_url, json={"is_archived": True})

        assert response.status_code == 200
        response = await client.get(meter_url)
        assert response.status_code == 404
