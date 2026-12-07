import json
import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.scope import Scope
from polar.declarative_config.schemas import config_file_json_schema
from polar.kit.utils import utc_now
from polar.meter.unit import MeterUnit
from polar.models import Organization, UserOrganization
from polar.models.benefit import BenefitType
from polar.models.user_organization import OrganizationRole
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession
from polar.version import CURRENT_API_VERSION
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_benefit,
    create_event,
    create_meter,
)

METER = {
    "external_id": "sdk-tool-calls",
    "name": "SDK - Tool Calls",
    "filter": {
        "conjunction": "and",
        "clauses": [{"property": "name", "operator": "eq", "value": "tool_call"}],
    },
    "aggregation": {"func": "count"},
    "unit": "custom",
    "custom_label": "call",
}

COMPANY_FIELD = {"type": "text", "slug": "company", "name": "Company", "properties": {}}


@pytest.mark.anyio
class TestInit:
    @pytest.mark.auth
    @pytest.mark.usefixtures("reducer_billing_enabled")
    async def test_valid(
        self,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/init", json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 204
        updated_organization = await OrganizationRepository.from_session(
            session
        ).get_by_id(organization.id)
        assert updated_organization is not None
        assert updated_organization.is_config_as_code_enabled

    @pytest.mark.auth
    async def test_reducer_billing_disabled(
        self,
        session: AsyncSession,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/init", json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "CatalogReducerBillingRequired"
        updated_organization = await OrganizationRepository.from_session(
            session
        ).get_by_id(organization.id)
        assert updated_organization is not None
        assert not updated_organization.is_config_as_code_enabled
        assert not updated_organization.is_reducer_billing_enabled


@pytest.mark.anyio
class TestFileSchema:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/config/schema")

        assert response.status_code == 200
        assert response.headers["cache-control"] == "public, max-age=3600"
        assert response.json() == config_file_json_schema(CURRENT_API_VERSION)

    @pytest.mark.parametrize(
        ("version", "lists_auto_proration"),
        [("2026-10", False), ("2027-01", True)],
    )
    async def test_version(
        self, version: str, lists_auto_proration: bool, client: AsyncClient
    ) -> None:
        response = await client.get("/v1/config/schema", params={"version": version})

        assert response.status_code == 200
        subscriptions = response.json()["$defs"]["ConfigSettingsSubscriptions"]
        assert (
            '"auto"' in json.dumps(subscriptions["properties"]["proration_behavior"])
        ) is lists_auto_proration

    async def test_ignores_version_header(self, client: AsyncClient) -> None:
        response = await client.get(
            "/v1/config/schema", headers={"Polar-Version": "2027-01"}
        )

        assert response.json() == config_file_json_schema(CURRENT_API_VERSION)

    @pytest.mark.parametrize("version", ["2020-01", "latest"])
    async def test_unknown_version(self, version: str, client: AsyncClient) -> None:
        response = await client.get("/v1/config/schema", params={"version": version})

        assert response.status_code == 404


@pytest.mark.anyio
class TestDraft:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/config/draft", json={"meters": [METER]})

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_enabled(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [METER],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 403
        assert response.json()["error"] == "ConfigAsCodeNotEnabled"

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_valid(
        self,
        mocker: MockerFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [METER],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 200
        json = response.json()
        assert json["changes"] == [
            {
                "resource": "meter",
                "external_id": "sdk-tool-calls",
                "action": "created",
            }
        ]
        assert json["removed"] == []
        assert json["catalog"]["before"] is None
        # A draft is named when published.
        assert json["catalog"]["after"]["name"] is None

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_member_role(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")
        user_organization.role = OrganizationRole.member
        await save_fixture(user_organization)

        response = await client.post(
            "/v1/config/draft",
            json={"meters": [METER], "organization_id": str(organization.id)},
        )

        assert response.status_code == 200

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_organization_token(
        self, mocker: MockerFixture, client: AsyncClient
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        response = await client.post("/v1/config/draft", json={"meters": [METER]})

        assert response.status_code == 200

    @pytest.mark.auth(AuthSubjectFixture(subject="agent"))
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_agent_custom_fields(self, client: AsyncClient) -> None:
        response = await client.post(
            "/v1/config/draft", json={"custom_fields": [COMPANY_FIELD]}
        )

        assert response.status_code == 200
        assert response.json()["changes"] == [
            {"resource": "custom_field", "external_id": "company", "action": "created"}
        ]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization", scopes={Scope.meters_write}),
        AuthSubjectFixture(subject="agent", scopes={Scope.meters_write}),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_without_catalogs_write(
        self, mocker: MockerFixture, client: AsyncClient
    ) -> None:
        mocker.patch("polar.meter.service.enqueue_job")

        response = await client.post("/v1/config/draft", json={"meters": [METER]})

        assert response.status_code == 200

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unknown_key(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [{**METER, "agregation": {"func": "count"}}],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "meters", 0, "agregation"]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_invalid_external_id(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [{**METER, "external_id": "tool calls"}],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "meters", 0, "external_id"]
        assert error["type"] == "string_pattern_mismatch"

    @pytest.mark.parametrize(
        "price",
        [
            pytest.param(
                {
                    "amount_type": "metered_unit",
                    "meter": "sdk-tool-calls",
                    "unit_amount": "0.5",
                },
                id="metered_unit",
            ),
            pytest.param(
                {
                    "amount_type": "metered_tiers",
                    "meter": "sdk-tool-calls",
                    "tiers": {
                        "type": "graduated",
                        "tiers": [{"bound": None, "unit_amount": "0.5"}],
                    },
                },
                id="metered_tiers",
            ),
        ],
    )
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_one_time_product_metered_price(
        self,
        price: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [METER],
                "products": [
                    {
                        "external_id": "pack",
                        "name": "Pack",
                        "prices": [price],
                    }
                ],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "products", 0]

    @pytest.mark.parametrize(
        "product",
        [
            pytest.param(
                {
                    "external_id": "pack",
                    "name": "Pack",
                    "trial_interval": "day",
                    "trial_interval_count": 14,
                    "prices": [{"amount_type": "fixed", "price_amount": 0}],
                },
                id="one_time",
            ),
            pytest.param(
                {
                    "external_id": "pro",
                    "name": "Pro",
                    "recurring_interval": "month",
                    "trial_interval": "day",
                    "prices": [{"amount_type": "fixed", "price_amount": 2000}],
                },
                id="missing_count",
            ),
            pytest.param(
                {
                    "external_id": "pro",
                    "name": "Pro",
                    "recurring_interval": "month",
                    "trial_payment_setup_required": False,
                    "prices": [{"amount_type": "fixed", "price_amount": 2000}],
                },
                id="payment_setup_without_trial",
            ),
        ],
    )
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_invalid_trial(
        self,
        product: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "products": [product],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "products", 0]

    @pytest.mark.parametrize(
        "product",
        [
            pytest.param(
                {
                    "external_id": "pack",
                    "name": "Pack",
                    "meter_interval": "day",
                    "prices": [{"amount_type": "fixed", "price_amount": 0}],
                },
                id="one_time",
            ),
            pytest.param(
                {
                    "external_id": "pro",
                    "name": "Pro",
                    "recurring_interval": "month",
                    "meter_interval_count": 1,
                    "prices": [{"amount_type": "fixed", "price_amount": 2000}],
                },
                id="missing_interval",
            ),
            pytest.param(
                {
                    "external_id": "pro",
                    "name": "Pro",
                    "recurring_interval": "month",
                    "meter_interval": "week",
                    "prices": [{"amount_type": "fixed", "price_amount": 2000}],
                },
                id="not_dividing",
            ),
        ],
    )
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_invalid_meter_cycle(
        self,
        product: dict[str, Any],
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "products": [product],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 422
        [error] = response.json()["detail"]
        assert error["loc"] == ["body", "products", 0]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_duplicate_external_ids(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/draft",
            json={
                "meters": [METER, {**METER, "name": "Duplicate"}],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 409
        json = response.json()
        assert json["error"] == "ConfigInvalid"
        [error] = json["detail"]
        assert error["type"] == "duplicate_external_id"
        assert error["loc"] == ["body", "meters", 1, "external_id"]


@pytest.mark.anyio
class TestValidate:
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_empty_config(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/validate", json={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        assert response.json() == {
            "changes": [],
            "removed": [],
            "catalog": None,
            "settings": None,
            "issues": [],
        }

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_billed_meter_change_gets_a_new_version(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        event = await create_event(save_fixture, organization=organization)
        await create_meter(
            save_fixture,
            organization=organization,
            external_id="sdk-tool-calls",
            last_billed_event=event,
        )

        response = await client.post(
            "/v1/config/validate",
            json={"meters": [METER], "organization_id": str(organization.id)},
        )

        assert response.status_code == 200
        json = response.json()
        assert [change["action"] for change in json["changes"]] == ["updated"]
        assert [(issue["severity"], issue["type"]) for issue in json["issues"]] == [
            ("warning", "unknown_event"),
        ]
        assert json["catalog"] is not None

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_diff_for_updated_and_created_meters(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="my-meter"
        )
        renamed_meter = {
            "external_id": "my-meter",
            "name": "Renamed",
            "filter": {
                "conjunction": "and",
                "clauses": [
                    {"property": "name", "operator": "eq", "value": METER_TEST_EVENT}
                ],
            },
            "aggregation": {"func": "count"},
        }

        response = await client.post(
            "/v1/config/validate",
            json={
                "meters": [renamed_meter, METER],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 200
        updated, created = response.json()["changes"]
        assert updated["diff"] == [
            {"field": "name", "before": "My Meter", "after": "Renamed"}
        ]
        assert created["action"] == "created"
        assert {
            "field": "name",
            "before": None,
            "after": "SDK - Tool Calls",
        } in created["diff"]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unknown_catalog(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/validate",
            params={"catalog_id": str(uuid.uuid4())},
            json={"meters": [METER], "organization_id": str(organization.id)},
        )

        assert response.status_code == 404
        assert response.json()["error"] == "CatalogNotFound"


@pytest.mark.anyio
class TestExport:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/config/")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_not_enabled(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_meter(save_fixture, organization=organization, external_id="calls")

        response = await client.get(
            "/v1/config/", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["enabled"] is False
        assert [meter["external_id"] for meter in json["config"]["meters"]] == ["calls"]
        assert not organization.is_config_as_code_enabled

    @pytest.mark.auth
    async def test_not_enabled_unsupported_resources(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.license_keys,
            description="License key",
            properties={},
        )

        response = await client.get(
            "/v1/config/", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 409
        assert response.json()["error"] == "ConfigUnsupportedResources"

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_round_trips_through_plan(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="my-meter",
        )
        meter.user_metadata = {"team": "billing", "weight": 1.5}
        meter.unit = MeterUnit.custom
        meter.custom_label = "call"
        meter.custom_multiplier = 1000
        await save_fixture(meter)
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            name="Other Meter",
            external_id="other-meter",
        )

        response = await client.get(
            "/v1/config/", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["skipped"] == []
        first, second = json["config"]["meters"]
        assert first == {
            "external_id": "my-meter",
            "name": "My Meter",
            "unit": "custom",
            "custom_label": "call",
            "custom_multiplier": 1000,
            "filter": {
                "conjunction": "and",
                "clauses": [
                    {"property": "name", "operator": "eq", "value": METER_TEST_EVENT}
                ],
            },
            "aggregation": {"func": "count"},
            "metadata": {"team": "billing", "weight": 1.5},
        }
        assert second["external_id"] == "other-meter"

        plan_response = await client.post(
            "/v1/config/validate",
            json={**json["config"], "organization_id": str(organization.id)},
        )

        assert plan_response.status_code == 200
        plan = plan_response.json()
        assert [change["action"] for change in plan["changes"]] == [
            "unchanged",
            "unchanged",
        ]
        assert all(issue["severity"] != "error" for issue in plan["issues"])

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_skipped_meters(
        self,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        without_external_id = await create_meter(
            save_fixture, organization=organization, id=uuid.uuid4()
        )
        archived = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="archived-meter",
        )
        archived.archived_at = utc_now()
        await save_fixture(archived)
        invalid = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="invalid-meter",
        )
        invalid.unit = MeterUnit.custom
        await save_fixture(invalid)

        response = await client.get(
            "/v1/config/", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert json["config"]["meters"] == []
        assert json["skipped"] == [
            {
                "resource": "meter",
                "id": str(without_external_id.id),
                "name": "My Meter",
                "reason": "missing_external_id",
                "recurring_interval": None,
                "recurring_interval_count": None,
            },
            {
                "resource": "meter",
                "id": str(archived.id),
                "name": "My Meter",
                "reason": "archived",
                "recurring_interval": None,
                "recurring_interval_count": None,
            },
            {
                "resource": "meter",
                "id": str(invalid.id),
                "name": "My Meter",
                "reason": "invalid",
                "recurring_interval": None,
                "recurring_interval_count": None,
            },
        ]

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_meters_over_limit(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.declarative_config.export.MAXIMUM_METERS", 1)
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="first-meter",
        )
        second = await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="second-meter",
        )

        response = await client.get(
            "/v1/config/", params={"organization_id": str(organization.id)}
        )

        assert response.status_code == 200
        json = response.json()
        assert [meter["external_id"] for meter in json["config"]["meters"]] == [
            "first-meter"
        ]
        assert json["skipped"] == [
            {
                "resource": "meter",
                "id": str(second.id),
                "name": "My Meter",
                "reason": "over_limit",
                "recurring_interval": None,
                "recurring_interval_count": None,
            }
        ]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="organization"),
        AuthSubjectFixture(subject="agent"),
    )
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_organization_token(
        self, save_fixture: SaveFixture, client: AsyncClient, organization: Organization
    ) -> None:
        await create_meter(
            save_fixture, organization=organization, external_id="my-meter"
        )

        response = await client.get("/v1/config/")

        assert response.status_code == 200
        [meter] = response.json()["config"]["meters"]
        assert meter["external_id"] == "my-meter"

    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    @pytest.mark.parametrize(
        ("catalog_id", "status_code"),
        [("00000000-0000-4000-8000-000000000000", 404), ("live", 422)],
    )
    async def test_catalog_selector(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
        catalog_id: str,
        status_code: int,
    ) -> None:
        response = await client.get(
            "/v1/config/",
            params={"organization_id": str(organization.id), "catalog_id": catalog_id},
        )

        assert response.status_code == status_code


@pytest.mark.anyio
class TestPrune:
    @pytest.mark.auth
    @pytest.mark.usefixtures("config_as_code_enabled")
    async def test_unused_meter(
        self,
        client: AsyncClient,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        response = await client.post(
            "/v1/config/prune",
            json={
                "meters": [{**METER, "deprecated": True}],
                "organization_id": str(organization.id),
            },
        )

        assert response.status_code == 200
        assert response.json() == {
            "entries": [
                {
                    "resource": "meter",
                    "external_id": "sdk-tool-calls",
                    "customers_count": 0,
                    "referenced_by": [],
                }
            ]
        }
