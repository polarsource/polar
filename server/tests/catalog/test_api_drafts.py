from decimal import Decimal

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.catalog.repository import (
    CatalogBenefitRepository,
    CatalogMeterRepository,
    CatalogProductRepository,
    CatalogRepository,
)
from polar.enums import SubscriptionRecurringInterval
from polar.models import Catalog, Organization, Product, UserOrganization
from polar.models.benefit import BenefitType
from polar.models.custom_field import CustomFieldType
from polar.models.webhook_endpoint import WebhookEventType
from polar.postgres import AsyncSession
from polar.product.repository import ProductRepository
from polar.version import V2027_01
from polar.webhook.service import webhook as webhook_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_benefit,
    create_custom_field,
    create_meter,
    create_product,
    set_product_benefits,
)


async def _get_draft(session: AsyncSession, organization: Organization) -> Catalog:
    draft = await CatalogRepository.from_session(session).get_draft(organization.id)
    assert draft is not None
    return draft


async def _get_product(
    session: AsyncSession, catalog: Catalog, external_id: str
) -> Product:
    (product,) = await CatalogProductRepository.from_session(
        session
    ).get_products_by_external_ids(
        catalog.id,
        [external_id],
        options=ProductRepository.from_session(session).get_eager_options(),
    )
    return product


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestMeter:
    async def test_update_gives_benefits_and_products_a_draft_version(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="tokens"
        )
        credits = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.meter_credit,
            external_id="credits",
            properties={"meter_id": str(meter.id), "units": 10, "rollover": False},
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            prices=[(meter, Decimal(1), None, "usd")],
        )
        await set_product_benefits(save_fixture, product=product, benefits=[credits])
        send = mocker.spy(webhook_service, "send")

        response = await client.patch(
            f"/v1/meters/{meter.id}", json={"name": "Tokens v2"}
        )

        assert response.status_code == 200
        assert [call.args[2] for call in send.call_args_list] == [
            WebhookEventType.product_created,
            WebhookEventType.benefit_created,
        ]
        json = response.json()
        assert json["id"] != str(meter.id)
        assert json["name"] == "Tokens v2"

        draft = await _get_draft(session, organization)
        (draft_credits,) = [
            member.benefit
            for member in await CatalogBenefitRepository.from_session(
                session
            ).get_all_by_catalog(draft.id)
        ]
        assert draft_credits.id != credits.id
        assert draft_credits.properties.get("meter_id") == json["id"]

        draft_product = await _get_product(session, draft, "pro")
        assert draft_product.id != product.id
        assert [b.id for b in draft_product.benefits] == [draft_credits.id]
        assert [str(getattr(p, "meter_id")) for p in draft_product.prices] == [
            json["id"]
        ]

        live = await CatalogRepository.from_session(session).get_live(organization.id)
        assert live is not None
        live_product = await _get_product(session, live, "pro")
        assert [b.id for b in live_product.benefits] == [credits.id]
        assert [getattr(p, "meter_id") for p in live_product.prices] == [meter.id]

        response = await client.post(f"/v1/catalogs/{draft.id}/publish")

        assert response.status_code == 200

    @pytest.mark.parametrize("external_id", ["tokens-v2", None])
    async def test_update_external_id_rejected(
        self,
        external_id: str | None,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="tokens"
        )

        response = await client.patch(
            f"/v1/meters/{meter.id}", json={"external_id": external_id}
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "external_id"]

    async def test_archive_leaves_draft_catalog(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture, organization=organization, external_id="tokens"
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            prices=[(meter, Decimal(1), None, "usd")],
        )

        response = await client.patch(
            f"/v1/meters/{meter.id}", json={"is_archived": True}
        )

        assert response.status_code == 422

        response = await client.patch(
            f"/v1/products/{product.id}", json={"is_archived": True}
        )
        assert response.status_code == 200
        response = await client.patch(
            f"/v1/meters/{meter.id}", json={"is_archived": True}
        )

        assert response.status_code == 200
        assert response.json()["archived_at"] is None
        draft = await _get_draft(session, organization)
        assert [
            member.external_id
            for member in await CatalogMeterRepository.from_session(
                session
            ).get_all_by_catalog(draft.id)
        ] == []


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestProduct:
    async def test_updates_announce_the_draft_version_once_as_created(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        send = mocker.spy(webhook_service, "send")

        response = await client.patch(
            f"/v1/products/{product.id}", json={"name": "Pro v2"}
        )
        assert response.status_code == 200
        response = await client.patch(
            f"/v1/products/{product.id}", json={"name": "Pro v3"}
        )

        assert response.status_code == 200
        calls = [(call.args[2], call.args[3].name) for call in send.call_args_list]
        assert calls == [
            (WebhookEventType.product_created, "Pro v2"),
            (WebhookEventType.product_updated, "Pro v3"),
        ]


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.auth
@pytest.mark.usefixtures("catalog_versioning_enabled")
class TestCustomField:
    async def test_update_slug_rejected(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        custom_field = await create_custom_field(
            save_fixture,
            type=CustomFieldType.text,
            slug="company",
            organization=organization,
        )

        response = await client.patch(
            f"/v1/custom-fields/{custom_field.id}",
            json={"type": "text", "slug": "employer"},
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "slug"]

    async def test_delete_draft_version_discards_draft(
        self,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/custom-fields/",
            json={
                "type": "text",
                "slug": "company",
                "name": "Company",
                "organization_id": str(organization.id),
                "properties": {},
            },
        )
        assert response.status_code == 201

        response = await client.delete(f"/v1/custom-fields/{response.json()['id']}")

        assert response.status_code == 204
        repository = CatalogRepository.from_session(session)
        assert await repository.get_draft(organization.id) is None
