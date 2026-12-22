import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.scope import Scope
from polar.catalog.repository import CatalogRepository
from polar.enums import SubscriptionRecurringInterval
from polar.kit.utils import utc_now
from polar.models import (
    Catalog,
    CatalogBenefit,
    CatalogMeter,
    CatalogProduct,
    Customer,
    Meter,
    Organization,
    Product,
    UserOrganization,
)
from polar.models.catalog import CatalogStatus
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.version import V2027_01
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_benefit_grant,
    create_meter,
    create_product,
)


@pytest.fixture
async def catalogs(
    save_fixture: SaveFixture, organization: Organization
) -> tuple[Catalog, Catalog, Catalog]:
    now = utc_now()
    archived = Catalog(
        organization=organization,
        version_hash="a" * 64,
        status=CatalogStatus.archived,
        published_at=now - timedelta(days=1),
    )
    live = Catalog(
        organization=organization,
        name="Spring pricing",
        version_hash="b" * 64,
        status=CatalogStatus.live,
        published_at=now,
        parent=archived,
    )
    draft = Catalog(organization=organization, status=CatalogStatus.draft)
    for catalog in (archived, live, draft):
        await save_fixture(catalog)
    return draft, live, archived


@pytest.mark.anyio
class TestList:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/catalogs/")

        assert response.status_code == 401

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled", "catalogs")
    async def test_not_member(self, client: AsyncClient) -> None:
        response = await client.get("/v1/catalogs/")

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization", "catalogs")
    async def test_config_as_code_disabled(self, client: AsyncClient) -> None:
        response = await client.get("/v1/catalogs/")

        assert response.status_code == 200
        assert response.json()["pagination"]["total_count"] == 0

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_valid(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        catalogs: tuple[Catalog, Catalog, Catalog],
    ) -> None:
        draft, live, archived = catalogs

        response = await client.get("/v1/catalogs/")

        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 3
        assert [
            (item["id"], item["name"], item["status"], item["parent_id"])
            for item in json["items"]
        ] == [
            (str(draft.id), None, "draft", None),
            (str(live.id), "Spring pricing", "live", str(archived.id)),
            (str(archived.id), None, "archived", None),
        ]
        assert all("version_hash" not in item for item in json["items"])

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_status_filter(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, archived = catalogs

        response = await client.get(
            "/v1/catalogs/", params={"status": ["live", "archived"]}
        )

        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [
            str(live.id),
            str(archived.id),
        ]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_published_filter(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, archived = catalogs
        assert live.published_at is not None
        cutoff = (live.published_at - timedelta(hours=1)).isoformat()

        response = await client.get("/v1/catalogs/", params={"published_after": cutoff})

        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [str(live.id)]

        response = await client.get(
            "/v1/catalogs/", params={"published_before": cutoff}
        )

        assert response.status_code == 200
        assert [item["id"] for item in response.json()["items"]] == [str(archived.id)]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_published_filter_requires_utc_offset(
        self, client: AsyncClient
    ) -> None:
        response = await client.get(
            "/v1/catalogs/", params={"published_after": "2026-10-01T00:00:00"}
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_changes(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog],
        product: Product,
        product_second: Product,
        product_one_time: Product,
    ) -> None:
        draft, live, archived = catalogs
        draft.parent = live
        await save_fixture(draft)
        team = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        perk, perk_second, extra = [
            await create_benefit(save_fixture, organization=organization)
            for _ in range(3)
        ]
        calls, calls_second = [
            await create_meter(save_fixture, organization=organization, id=uuid.uuid4())
            for _ in range(2)
        ]
        await save_fixture(CatalogMeter(catalog=live, meter=calls, external_id="calls"))
        await save_fixture(
            CatalogMeter(catalog=draft, meter=calls_second, external_id="calls")
        )
        for catalog, item, external_id in (
            (archived, product, "pro"),
            (archived, product_one_time, "lifetime"),
            (live, product_second, "pro"),
            (live, team, "team"),
            (live, perk, "perk"),
            (draft, product_second, "pro"),
            (draft, team, "team"),
            (draft, perk_second, "perk"),
            (draft, extra, "extra"),
        ):
            await save_fixture(
                CatalogProduct(catalog=catalog, product=item, external_id=external_id)
                if isinstance(item, Product)
                else CatalogBenefit(
                    catalog=catalog, benefit=item, external_id=external_id
                )
            )

        response = await client.get("/v1/catalogs/")

        assert response.status_code == 200
        none = {"added_count": 0, "changed_count": 0, "removed_count": 0}
        assert [item["changes"] for item in response.json()["items"]] == [
            {
                "added_count": 1,
                "changed_count": 2,
                "removed_count": 0,
                "products": none,
                "benefits": {"added_count": 1, "changed_count": 1, "removed_count": 0},
                "meters": {"added_count": 0, "changed_count": 1, "removed_count": 0},
            },
            {
                "added_count": 3,
                "changed_count": 1,
                "removed_count": 1,
                "products": {"added_count": 1, "changed_count": 1, "removed_count": 1},
                "benefits": {"added_count": 1, "changed_count": 0, "removed_count": 0},
                "meters": {"added_count": 1, "changed_count": 0, "removed_count": 0},
            },
            {
                "added_count": 2,
                "changed_count": 0,
                "removed_count": 0,
                "products": {"added_count": 2, "changed_count": 0, "removed_count": 0},
                "benefits": none,
                "meters": none,
            },
        ]


@pytest.mark.anyio
class TestGet:
    async def test_anonymous(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.get(f"/v1/catalogs/{live.id}")

        assert response.status_code == 401

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_not_member(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.get(f"/v1/catalogs/{live.id}")

        assert response.status_code == 404

    @pytest.mark.auth
    @pytest.mark.usefixtures("user_organization", "catalogs")
    async def test_config_as_code_disabled(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.get(f"/v1/catalogs/{live.id}")

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        catalogs: tuple[Catalog, Catalog, Catalog],
        product: Product,
        product_second: Product,
        product_one_time: Product,
    ) -> None:
        draft, live, archived = catalogs
        for catalog, catalog_product, external_id in (
            (archived, product, "pro"),
            (archived, product_one_time, "lifetime"),
            (live, product_second, "pro"),
            (live, product_one_time, "lifetime"),
            (draft, product_second, "pro"),
        ):
            await save_fixture(
                CatalogProduct(
                    catalog=catalog, product=catalog_product, external_id=external_id
                )
            )

        meter = await create_meter(save_fixture, organization=live.organization)
        await save_fixture(CatalogMeter(catalog=live, meter=meter, external_id="calls"))

        response = await client.get(f"/v1/catalogs/{live.id}")

        assert response.status_code == 200
        json = response.json()
        assert json["id"] == str(live.id)
        assert json["parent_id"] == str(archived.id)
        assert json["changes"] == {
            "added_count": 1,
            "changed_count": 1,
            "removed_count": 0,
            "products": {"added_count": 0, "changed_count": 1, "removed_count": 0},
            "benefits": {"added_count": 0, "changed_count": 0, "removed_count": 0},
            "meters": {"added_count": 1, "changed_count": 0, "removed_count": 0},
        }
        assert json["products"] == [
            {"external_id": "lifetime", "product_id": str(product_one_time.id)},
            {"external_id": "pro", "product_id": str(product_second.id)},
        ]
        assert json["meters"] == [{"external_id": "calls", "meter_id": str(meter.id)}]

        response = await client.get(f"/v1/catalogs/{draft.id}")

        json = response.json()
        assert json["products"] == [
            {"external_id": "pro", "product_id": str(product_second.id)}
        ]


@pytest.fixture
async def products_only_draft(
    save_fixture: SaveFixture,
    organization: Organization,
    catalogs: tuple[Catalog, Catalog, Catalog],
) -> Catalog:
    draft, _, _ = catalogs
    product = await create_product(
        save_fixture,
        organization=organization,
        recurring_interval=None,
        is_current=False,
        catalog=draft,
    )
    await save_fixture(
        CatalogProduct(catalog=draft, product=product, external_id="pro")
    )
    return draft


@pytest.fixture
async def benefits_draft(
    save_fixture: SaveFixture,
    organization: Organization,
    products_only_draft: Catalog,
) -> Catalog:
    benefit = await create_benefit(
        save_fixture,
        organization=organization,
        is_current=False,
        catalog=products_only_draft,
    )
    await save_fixture(
        CatalogBenefit(catalog=products_only_draft, benefit=benefit, external_id="beta")
    )
    return products_only_draft


@pytest.fixture
async def meters_draft(
    save_fixture: SaveFixture,
    organization: Organization,
    products_only_draft: Catalog,
) -> Catalog:
    meter = await create_meter(
        save_fixture,
        organization=organization,
        external_id="tool-calls",
        is_current=False,
        catalog=products_only_draft,
    )
    await save_fixture(
        CatalogMeter(catalog=products_only_draft, meter=meter, external_id="tool-calls")
    )
    return products_only_draft


PUBLISHERS = (
    AuthSubjectFixture(subject="user"),
    AuthSubjectFixture(subject="organization"),
    AuthSubjectFixture(subject="agent"),
)


def _with_scopes(*scopes: Scope) -> tuple[AuthSubjectFixture, ...]:
    return tuple(
        AuthSubjectFixture(subject=fixture.subject, scopes=set(scopes))
        for fixture in PUBLISHERS
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
class TestPublish:
    async def test_anonymous(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 401

    @pytest.mark.auth(*_with_scopes(Scope.benefits_write))
    async def test_without_products_write(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 403

    @pytest.mark.auth(*_with_scopes(Scope.products_write))
    async def test_without_catalogs_write(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"
        assert "catalogs:write" in response.headers["www-authenticate"]

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    async def test_unclaimed_agent(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 200
        assert response.json()["status"] == CatalogStatus.live

    @pytest.mark.auth(*_with_scopes(Scope.products_write, Scope.catalogs_write))
    async def test_products_only(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 200
        assert response.json()["status"] == CatalogStatus.live

    @pytest.mark.auth(*_with_scopes(Scope.products_write, Scope.catalogs_write))
    async def test_name(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(
            f"/v1/catalogs/{products_only_draft.id}/publish", json={"name": "BFCM"}
        )

        assert response.status_code == 200
        assert response.json()["name"] == "BFCM"

    @pytest.mark.auth(*_with_scopes(Scope.products_write, Scope.catalogs_write))
    async def test_empty_name(
        self, client: AsyncClient, products_only_draft: Catalog
    ) -> None:
        response = await client.post(
            f"/v1/catalogs/{products_only_draft.id}/publish", json={"name": ""}
        )

        assert response.status_code == 422

    @pytest.mark.auth(*_with_scopes(Scope.products_write, Scope.catalogs_write))
    async def test_benefit_changes_without_benefits_write(
        self, client: AsyncClient, benefits_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{benefits_draft.id}/publish")

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"

    @pytest.mark.auth(*_with_scopes(Scope.products_write, Scope.catalogs_write))
    async def test_removes_live_benefit_without_benefits_write(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        catalogs: tuple[Catalog, Catalog, Catalog],
        products_only_draft: Catalog,
    ) -> None:
        _, live, _ = catalogs
        benefit = await create_benefit(save_fixture, organization=organization)
        await save_fixture(
            CatalogBenefit(catalog=live, benefit=benefit, external_id="beta")
        )

        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"

    @pytest.mark.auth(
        *_with_scopes(Scope.products_write, Scope.catalogs_write, Scope.benefits_write)
    )
    async def test_meter_changes_without_meters_write(
        self, client: AsyncClient, meters_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{meters_draft.id}/publish")

        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"

    @pytest.mark.auth(
        *_with_scopes(Scope.products_write, Scope.catalogs_write, Scope.meters_write)
    )
    async def test_meter_changes(
        self, mocker: MockerFixture, client: AsyncClient, meters_draft: Catalog
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        response = await client.post(f"/v1/catalogs/{meters_draft.id}/publish")

        assert response.status_code == 200
        assert response.json()["status"] == CatalogStatus.live

    @pytest.mark.auth(
        *_with_scopes(Scope.products_write, Scope.catalogs_write, Scope.benefits_write)
    )
    async def test_benefit_changes(
        self, client: AsyncClient, benefits_draft: Catalog
    ) -> None:
        response = await client.post(f"/v1/catalogs/{benefits_draft.id}/publish")

        assert response.status_code == 200
        assert response.json()["status"] == CatalogStatus.live

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("role", "status_code"),
        [
            (OrganizationRole.owner, 200),
            (OrganizationRole.admin, 200),
            (OrganizationRole.member, 403),
            (OrganizationRole.finance, 404),
        ],
    )
    async def test_role(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        user_organization: UserOrganization,
        products_only_draft: Catalog,
        role: OrganizationRole,
        status_code: int,
    ) -> None:
        user_organization.role = role
        await save_fixture(user_organization)

        response = await client.post(f"/v1/catalogs/{products_only_draft.id}/publish")

        assert response.status_code == status_code
        if role == OrganizationRole.member:
            assert response.json()["error"] == "NotPermitted"

    @pytest.mark.auth
    async def test_not_draft(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.post(f"/v1/catalogs/{live.id}/publish")

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogNotDraft"


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
class TestUpdate:
    @pytest.mark.auth
    async def test_renames_published(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.patch(
            f"/v1/catalogs/{live.id}", json={"name": " Launch pricing "}
        )

        assert response.status_code == 200
        assert response.json()["name"] == "Launch pricing"

    @pytest.mark.auth
    async def test_clears_published_name(
        self, client: AsyncClient, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> None:
        _, live, _ = catalogs

        response = await client.patch(f"/v1/catalogs/{live.id}", json={"name": ""})

        assert response.status_code == 422


@pytest.mark.anyio
class TestListRemoved:
    async def test_anonymous(
        self, client: AsyncClient, organization: Organization
    ) -> None:
        response = await client.get(
            "/v1/catalogs/removed", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
    async def test_valid(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        now = utc_now()
        v1, v2, v3 = (
            Catalog(
                organization=organization,
                name=f"v{n}",
                version_hash=str(n) * 64,
                status=CatalogStatus.live if n == 3 else CatalogStatus.archived,
                published_at=now - timedelta(days=4 - n),
            )
            for n in (1, 2, 3)
        )
        for catalog in (v1, v2, v3):
            await save_fixture(catalog)

        calls, unused = [
            await create_meter(
                save_fixture,
                organization=organization,
                id=uuid.uuid4(),
                external_id=external_id,
            )
            for external_id in ("calls", "unused")
        ]
        for meter in (calls, unused):
            await save_fixture(
                CatalogMeter(catalog=v2, meter=meter, external_id=meter.external_id)
            )

        products = {
            external_id: await create_product(
                save_fixture,
                organization=organization,
                name=external_id.title(),
                external_id=external_id,
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[(calls, Decimal(100), None, "usd")]
                if external_id == "pro"
                else [(1000, "usd")],
            )
            for external_id in ("free", "team", "lifetime", "pro")
        }
        for catalog, external_id in (
            (v1, "free"),
            (v3, "free"),
            (v2, "team"),
            (v1, "lifetime"),
            (v1, "pro"),
            (v3, "pro"),
        ):
            await save_fixture(
                CatalogProduct(
                    catalog=catalog,
                    product=products[external_id],
                    external_id=external_id,
                )
            )
        await create_active_subscription(
            save_fixture, product=products["team"], customer=customer
        )
        await create_active_subscription(
            save_fixture, product=products["pro"], customer=customer
        )

        perk = await create_benefit(
            save_fixture, organization=organization, external_id="perk"
        )
        await save_fixture(CatalogBenefit(catalog=v2, benefit=perk, external_id="perk"))
        await create_benefit_grant(save_fixture, customer, perk, granted=True)

        response = await client.get(
            "/v1/catalogs/removed", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        assert [
            (
                item["resource"],
                item["external_id"],
                item["status"],
                item["customers_count"],
                item["first_catalog"]["id"],
                item["last_catalog"]["id"],
                item["last_item_id"],
                item["removed_in_catalog"]["id"],
            )
            for item in response.json()
        ] == [
            (
                "meter",
                "calls",
                "deprecated",
                1,
                *map(str, (v2.id, v2.id, calls.id, v3.id)),
            ),
            (
                "benefit",
                "perk",
                "deprecated",
                1,
                *map(str, (v2.id, v2.id, perk.id, v3.id)),
            ),
            (
                "product",
                "team",
                "deprecated",
                1,
                *map(str, (v2.id, v2.id, products["team"].id, v3.id)),
            ),
            (
                "meter",
                "unused",
                "removed",
                0,
                *map(str, (v2.id, v2.id, unused.id, v3.id)),
            ),
            (
                "product",
                "lifetime",
                "removed",
                0,
                *map(str, (v1.id, v1.id, products["lifetime"].id, v2.id)),
            ),
        ]


@pytest.mark.anyio
@pytest.mark.usefixtures("config_as_code_enabled", "user_organization")
class TestReadScopes:
    @pytest.fixture
    def read_urls(
        self, organization: Organization, catalogs: tuple[Catalog, Catalog, Catalog]
    ) -> list[str]:
        _, live, _ = catalogs
        return [
            "/v1/catalogs/",
            f"/v1/catalogs/{live.id}",
            f"/v1/catalogs/removed?organization_id={organization.id}",
        ]

    @pytest.mark.auth(*_with_scopes(Scope.catalogs_read))
    async def test_catalogs_read(
        self, client: AsyncClient, read_urls: list[str]
    ) -> None:
        for url in read_urls:
            response = await client.get(url)
            assert response.status_code == 200, url

    @pytest.mark.auth(*_with_scopes(Scope.catalogs_write))
    async def test_catalogs_write(
        self, client: AsyncClient, read_urls: list[str]
    ) -> None:
        for url in read_urls:
            response = await client.get(url)
            assert response.status_code == 200, url

    @pytest.mark.auth(*_with_scopes(Scope.products_read, Scope.products_write))
    async def test_products_scopes(
        self, client: AsyncClient, read_urls: list[str]
    ) -> None:
        for url in read_urls:
            response = await client.get(url)
            assert response.status_code == 403, url


@pytest.mark.anyio
@pytest.mark.api_version(V2027_01)
@pytest.mark.usefixtures("user_organization")
class TestEnable:
    @pytest.mark.auth
    async def test_versioning_not_enabled(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)

        response = await client.post(
            "/v1/catalogs/enable",
            json={
                "organization_id": str(organization.id),
                "external_ids": [
                    {"resource": "meter", "id": str(meter.id), "external_id": "calls"}
                ],
            },
        )

        assert response.status_code == 403
        unchanged = await session.get(Meter, meter.id)
        assert unchanged is not None
        assert unchanged.external_id is None
        live = await CatalogRepository.from_session(session).get_live(organization.id)
        assert live is None

    @pytest.mark.auth
    @pytest.mark.usefixtures("catalog_versioning_enabled")
    async def test_adopts_the_catalog_and_sends_api_edits_to_the_draft(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        archived = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
        )

        response = await client.post(
            "/v1/catalogs/enable",
            json={
                "organization_id": str(organization.id),
                "external_ids": [
                    {"resource": "meter", "id": str(meter.id), "external_id": "calls"},
                    {
                        "resource": "product",
                        "id": str(product.id),
                        "external_id": "pro",
                    },
                ],
            },
        )

        assert response.status_code == 204
        archived_product = await session.get(Product, archived.id)
        assert archived_product is not None
        assert archived_product.is_current is False
        response = await client.get(
            "/v1/catalogs/", params={"organization_id": str(organization.id)}
        )
        [live] = response.json()["items"]
        assert live["status"] == "live"
        response = await client.post(
            "/v1/meters/",
            json={
                "external_id": "calls",
                "name": "API calls",
                "organization_id": str(organization.id),
                "filter": {"conjunction": "and", "clauses": []},
                "aggregation": {"func": "count"},
            },
        )

        assert response.status_code == 201
        assert response.json()["id"] != str(meter.id)
        assert response.json()["external_id"] == "calls"

    @pytest.mark.auth(
        AuthSubjectFixture(scopes={Scope.organizations_write, Scope.products_write})
    )
    @pytest.mark.usefixtures("catalog_versioning_enabled")
    async def test_assigning_needs_the_write_scope_of_the_resource(
        self,
        client: AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization)

        response = await client.post(
            "/v1/catalogs/enable",
            json={
                "organization_id": str(organization.id),
                "external_ids": [
                    {"resource": "meter", "id": str(meter.id), "external_id": "calls"}
                ],
            },
        )

        assert response.status_code == 403
        unchanged = await session.get(Meter, meter.id)
        assert unchanged is not None
        assert unchanged.external_id is None
