import uuid
from uuid import UUID

import pytest
from dateutil.relativedelta import relativedelta
from httpx2 import AsyncClient

from polar.auth.models import AuthSubject
from polar.auth.permission import PERMISSION_DENIED_MESSAGE, OrganizationPermission
from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.strategies.license_keys.schemas import (
    BenefitLicenseKeyActivationCreateProperties,
    BenefitLicenseKeysCreateProperties,
)
from polar.kit.pagination import PaginationParams
from polar.kit.utils import generate_uuid, utc_now
from polar.kit.versioning import APIVersion
from polar.license_key.repository import LicenseKeyRepository
from polar.license_key.service import VALIDATION_RECORD_INTERVAL
from polar.license_key.service import license_key as license_key_service
from polar.models import (
    Customer,
    LicenseKey,
    LicenseKeyActivation,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.license_key import LicenseKeyStatus
from polar.models.user_organization import OrganizationRole
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.version import V2026_04, V2026_10, V2027_01
from tests.fixtures.auth import CUSTOMER_AUTH_SUBJECT, AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.license_key import TestLicenseKey
from tests.fixtures.random_objects import create_member, create_order


@pytest.mark.anyio
class TestLicenseKeyEndpoints:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_get_non_existing_404s(
        self,
        session: AsyncSession,
        client: AsyncClient,
    ) -> None:
        random_id = generate_uuid()
        response = await client.get(f"/v1/license-keys/{random_id}")
        assert response.status_code == 404

    async def test_get_unauthorized_401(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        assert await repository.get_by_id(UUID(granted["license_key_id"])) is not None

        response = await client.get(f"/v1/license-keys/{id}")
        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_get_authorized(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.get(f"/v1/license-keys/{lk.id}")
        assert response.status_code == 200
        data = response.json()
        assert data.get("benefit_id") == str(benefit.id)
        assert data.get("key").startswith("TESTING")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_update(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        expires = utc_now() + relativedelta(months=1)
        expires_at = expires.strftime("%Y-%m-%dT%H:%M:%S")
        response = await client.patch(
            f"/v1/license-keys/{lk.id}",
            json={
                "usage": 4,
                "limit_usage": 10,
                "limit_activations": 5,
                "expires_at": expires_at,
            },
        )
        assert response.status_code == 200
        updated = response.json()
        assert updated["usage"] == 4
        assert updated["limit_usage"] == 10
        assert updated["limit_activations"] == 5
        assert updated["expires_at"] == expires_at

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_rotate(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        old_key = lk.key

        response = await client.post(f"/v1/license-keys/{lk.id}/rotate")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(lk.id)
        assert data["key"] != old_key
        assert data["key"].startswith("TESTING-")
        assert data["status"] == "granted"
        assert data["benefit_id"] == str(benefit.id)

        refreshed = await repository.get_by_id(lk.id)
        assert refreshed is not None
        assert refreshed.key == data["key"]
        assert (
            await repository.get_by_organization_and_key(organization.id, old_key)
            is None
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_rotate_revoked_400(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        lk.status = LicenseKeyStatus.revoked
        await save_fixture(lk)

        response = await client.post(f"/v1/license-keys/{lk.id}/rotate")
        assert response.status_code == 400
        assert response.json() == {
            "error": "RotateNotPermitted",
            "detail": (
                "License key cannot be rotated in its current status. "
                "Current status: revoked. "
                "Allowed statuses: disabled, granted."
            ),
        }

    async def test_rotate_unauthorized_401(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(f"/v1/license-keys/{lk.id}/rotate")
        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_list(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        keys, count = await license_key_service.list(
            session,
            auth_subject,
            organization_id=[organization.id],
            pagination=PaginationParams(1, 50),
        )
        assert count >= 2

        response = await client.get(
            f"/v1/license-keys/?organization_id={organization.id!s}",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["pagination"]["total_count"] == count

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_list_filter_by_status(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted_a = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        _, granted_b = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )

        repository = LicenseKeyRepository.from_session(session)
        revoked_lk = await repository.get_by_id(UUID(granted_b["license_key_id"]))
        assert revoked_lk is not None
        revoked_lk.status = LicenseKeyStatus.revoked
        session.add(revoked_lk)
        await session.flush()

        response = await client.get(
            f"/v1/license-keys/?organization_id={organization.id!s}"
            f"&status={LicenseKeyStatus.granted.value}",
        )
        assert response.status_code == 200
        data = response.json()
        ids = {item["id"] for item in data["items"]}
        assert granted_a["license_key_id"] in ids
        assert granted_b["license_key_id"] not in ids

        response = await client.get(
            f"/v1/license-keys/?organization_id={organization.id!s}"
            f"&status={LicenseKeyStatus.revoked.value}",
        )
        assert response.status_code == 200
        data = response.json()
        ids = {item["id"] for item in data["items"]}
        assert granted_b["license_key_id"] in ids
        assert granted_a["license_key_id"] not in ids

        response = await client.get(
            f"/v1/license-keys/?organization_id={organization.id!s}"
            f"&status={LicenseKeyStatus.granted.value}"
            f"&status={LicenseKeyStatus.revoked.value}",
        )
        assert response.status_code == 200
        data = response.json()
        ids = {item["id"] for item in data["items"]}
        assert granted_a["license_key_id"] in ids
        assert granted_b["license_key_id"] in ids

    @pytest.mark.parametrize(
        "activate_path",
        [
            "/v1/customer-portal/license-keys/activate",
            "/v1/license-keys/activate",
        ],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_get_activation(
        self,
        activate_path: str,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        activate = await client.post(
            activate_path,
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "label": "testing activation",
            },
        )
        assert activate.status_code == 200
        data = activate.json()
        activation_id = data["id"]

        response = await client.get(
            f"v1/license-keys/{lk.id}/activations/{activation_id}",
        )
        data = response.json()
        assert data["id"] == activation_id
        assert data["license_key"]["id"] == str(lk.id)

    @pytest.mark.parametrize(
        "activate_path",
        [
            "/v1/customer-portal/license-keys/activate",
            "/v1/license-keys/activate",
        ],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_activate_limit_reached(
        self,
        activate_path: str,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        for label in ("first", "second"):
            activate = await client.post(
                activate_path,
                json={
                    "key": lk.key,
                    "organization_id": str(organization.id),
                    "label": label,
                },
            )
            assert activate.status_code == 200

        activate = await client.post(
            activate_path,
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "label": "third",
            },
        )
        assert activate.status_code == 403
        data = activate.json()
        assert "activation limit already reached" in data["detail"]

    @pytest.mark.parametrize(
        "activate_path",
        [
            "/v1/customer-portal/license-keys/activate",
            "/v1/license-keys/activate",
        ],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_activate_license_without_activations_returns_descriptive_error(
        self,
        activate_path: str,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that activating a license without activations returns a descriptive error."""
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                # No activations property - this license doesn't support activations
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        activate = await client.post(
            activate_path,
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "label": "testing activation",
                "conditions": {},
                "meta": {},
            },
        )
        assert activate.status_code == 403
        data = activate.json()
        assert "does not support activations" in data["detail"]
        assert "Use the /validate endpoint instead" in data["detail"]

    @pytest.mark.parametrize(
        "activate_path",
        [
            "/v1/customer-portal/license-keys/activate",
            "/v1/license-keys/activate",
        ],
    )
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_activate_expired_license_key_should_fail(
        self,
        activate_path: str,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        """Test that activating an expired license key should fail."""
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        lk.expires_at = utc_now() - relativedelta(days=1)
        session.add(lk)
        await session.flush()

        activate = await client.post(
            activate_path,
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "label": "testing activation of expired key",
            },
        )

        assert activate.status_code == 403, (
            f"Expected 403 but got {activate.status_code}. Response: {activate.json()}"
        )


@pytest.mark.anyio
class TestCustomerUpdateGrant:
    @pytest.mark.parametrize(
        "preserved_status",
        [LicenseKeyStatus.disabled, LicenseKeyStatus.revoked],
    )
    async def test_preserves_status_on_benefit_update(
        self,
        preserved_status: LicenseKeyStatus,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=1, enable_customer_admin=True
                ),
            ),
        )

        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        lk.status = preserved_status
        session.add(lk)
        await session.flush()

        benefit.properties = {
            **benefit.properties,
            "activations": {"limit": 5, "enable_customer_admin": True},
        }
        await save_fixture(benefit)

        await license_key_service.customer_grant(
            session,
            customer=customer,
            benefit=benefit,
            license_key_id=lk.id,
        )

        await session.refresh(lk)
        assert lk.status == preserved_status
        assert lk.limit_activations == 5

    @pytest.mark.parametrize(
        ("initial_status", "expected_status"),
        [
            (LicenseKeyStatus.revoked, LicenseKeyStatus.granted),
            (LicenseKeyStatus.disabled, LicenseKeyStatus.disabled),
        ],
    )
    async def test_regrant_only_unrevokes_revoked(
        self,
        initial_status: LicenseKeyStatus,
        expected_status: LicenseKeyStatus,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )

        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        lk.status = initial_status
        session.add(lk)
        await session.flush()

        await license_key_service.customer_grant(
            session,
            customer=customer,
            benefit=benefit,
            license_key_id=lk.id,
            regrant=True,
        )

        await session.refresh(lk)
        assert lk.status == expected_status


@pytest.fixture
async def license_key_external_ids(
    session: AsyncSession,
    redis: Redis,
    save_fixture: SaveFixture,
    organization: Organization,
    product: Product,
    customer: Customer,
) -> LicenseKey:
    customer.external_id = "usr_1337"
    await save_fixture(customer)
    benefit, granted = await TestLicenseKey.create_benefit_and_grant(
        session,
        redis,
        save_fixture,
        customer=customer,
        organization=organization,
        product=product,
        properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
    )
    benefit.external_id = "pro_license"
    await save_fixture(benefit)
    repository = LicenseKeyRepository.from_session(session)
    lk = await repository.get_by_id(UUID(granted["license_key_id"]))
    assert lk is not None
    return lk


@pytest.fixture
async def license_key_organization_second(
    session: AsyncSession,
    redis: Redis,
    save_fixture: SaveFixture,
    organization_second: Organization,
    product_organization_second: Product,
    customer_organization_second: Customer,
) -> LicenseKey:
    _, granted = await TestLicenseKey.create_benefit_and_grant(
        session,
        redis,
        save_fixture,
        customer=customer_organization_second,
        organization=organization_second,
        product=product_organization_second,
        properties=BenefitLicenseKeysCreateProperties(prefix="second"),
    )
    repository = LicenseKeyRepository.from_session(session)
    lk = await repository.get_by_id(UUID(granted["license_key_id"]))
    assert lk is not None
    return lk


@pytest.mark.anyio
class TestListLicenseKeys:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/license-keys/")

        assert response.status_code == 401


@pytest.mark.anyio
class TestGetLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(f"/v1/license-keys/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.get(
            f"/v1/license-keys/{license_key_organization_second.id}"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestUpdateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.patch(f"/v1/license-keys/{uuid.uuid4()}")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.patch(
            f"/v1/license-keys/{license_key_organization_second.id}",
            json={"usage": 1},
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestRotateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(f"/v1/license-keys/{uuid.uuid4()}/rotate")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.post(
            f"/v1/license-keys/{license_key_organization_second.id}/rotate"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestGetActivation:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get(
            f"/v1/license-keys/{uuid.uuid4()}/activations/{uuid.uuid4()}"
        )

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_access_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.get(
            f"/v1/license-keys/{license_key_organization_second.id}"
            f"/activations/{uuid.uuid4()}"
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestValidateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/license-keys/validate")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_validate_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_organization_second.key,
                "organization_id": str(license_key_organization_second.organization_id),
            },
        )

        assert response.status_code == 404

    @pytest.mark.auth
    async def test_negative_increment_usage_rejected(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_organization_second.key,
                "organization_id": str(license_key_organization_second.organization_id),
                "increment_usage": -1000,
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    async def test_omitted_increment_usage(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                limit_usage=10,
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": lk.key,
                "organization_id": str(lk.organization_id),
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["usage"] == 0

    @pytest.mark.auth
    async def test_records_validation_once_per_interval(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        payload = {"key": lk.key, "organization_id": str(lk.organization_id)}

        first = await client.post("/v1/license-keys/validate", json=payload)
        second = await client.post("/v1/license-keys/validate", json=payload)

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["validations"] == 1
        assert first.json()["last_validated_at"] is not None
        assert second.json()["validations"] == 1
        assert second.json()["last_validated_at"] == first.json()["last_validated_at"]

        lk.last_validated_at = utc_now() - VALIDATION_RECORD_INTERVAL
        await save_fixture(lk)

        third = await client.post("/v1/license-keys/validate", json=payload)

        assert third.status_code == 200
        assert third.json()["validations"] == 2
        assert third.json()["last_validated_at"] > first.json()["last_validated_at"]

    @pytest.mark.api_version(V2026_04, V2026_10)
    async def test_returns_seat_member(
        self,
        api_version: APIVersion,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="seat-member@example.com",
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        lk.member_id = member.id
        await save_fixture(lk)

        response = await client.post(
            "/v1/customer-portal/license-keys/validate",
            json={"key": lk.key, "organization_id": str(lk.organization_id)},
        )

        assert response.status_code == 200
        data = response.json()

        if api_version >= V2026_10:
            assert data["member_id"] == str(member.id)
            assert data["member"]["email"] == "seat-member@example.com"
            assert data["customer"]["email"] == customer.email
        else:
            assert "member" not in response.json()

    async def test_returns_subscription(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        grant_repository = BenefitGrantRepository.from_session(session)
        grant = await grant_repository.get_by_property_and_organization(
            organization.id, "license_key_id", granted["license_key_id"]
        )
        assert grant is not None

        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/customer-portal/license-keys/validate",
            json={"key": lk.key, "organization_id": str(lk.organization_id)},
            headers={"Polar-Version": str(V2027_01)},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["subscription_id"] == str(grant.subscription_id)
        assert data["subscription"]["id"] == str(grant.subscription_id)
        assert data["subscription"]["current_period_end"] is not None
        assert data["order_id"] is None
        assert data["order"] is None

    async def test_returns_order(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        grant_repository = BenefitGrantRepository.from_session(session)
        grant = await grant_repository.get_by_property_and_organization(
            organization.id, "license_key_id", granted["license_key_id"]
        )
        assert grant is not None
        order = await create_order(save_fixture, customer=customer, product=product)
        grant.subscription_id = None
        grant.order_id = order.id
        await save_fixture(grant)

        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/customer-portal/license-keys/validate",
            json={"key": lk.key, "organization_id": str(lk.organization_id)},
            headers={"Polar-Version": str(V2027_01)},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["subscription_id"] is None
        assert data["subscription"] is None
        assert data["order_id"] == str(order.id)
        assert data["order"]["id"] == str(order.id)

    async def test_omits_subscription_before_2027_01(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(prefix="testing"),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/customer-portal/license-keys/validate",
            json={"key": lk.key, "organization_id": str(lk.organization_id)},
            headers={"Polar-Version": str(V2026_10)},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["key"] == lk.key
        for field in ("subscription", "subscription_id", "order", "order_id"):
            assert field not in data

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_ids(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_external_ids: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_external_ids.key,
                "organization_id": str(license_key_external_ids.organization_id),
                "external_benefit_id": "pro_license",
                "external_customer_id": "usr_1337",
            },
        )

        assert response.status_code == 200

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    @pytest.mark.parametrize(
        "references",
        [
            {"external_benefit_id": "other_license"},
            {"external_customer_id": "usr_other"},
        ],
    )
    async def test_external_ids_mismatch(
        self,
        references: dict[str, str],
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_external_ids: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_external_ids.key,
                "organization_id": str(license_key_external_ids.organization_id),
                **references,
            },
        )

        assert response.status_code == 404

    @pytest.mark.api_version(V2027_01)
    @pytest.mark.auth
    async def test_external_and_polar_ids(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_external_ids: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_external_ids.key,
                "organization_id": str(license_key_external_ids.organization_id),
                "benefit_id": str(license_key_external_ids.benefit_id),
                "external_benefit_id": "pro_license",
            },
        )

        assert response.status_code == 422

    @pytest.mark.auth
    @pytest.mark.parametrize(
        ("api_version", "expected_status_code"),
        [(V2026_10, 200), (V2027_01, 422)],
    )
    async def test_null_references(
        self,
        api_version: APIVersion,
        expected_status_code: int,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_external_ids: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/validate",
            json={
                "key": license_key_external_ids.key,
                "organization_id": str(license_key_external_ids.organization_id),
                "activation_id": None,
                "benefit_id": None,
                "customer_id": None,
                "increment_usage": None,
            },
            headers={"Polar-Version": str(api_version)},
        )

        assert response.status_code == expected_status_code

    @pytest.mark.api_version(V2027_01)
    async def test_customer_portal_external_ids_mismatch(
        self, client: AsyncClient, license_key_external_ids: LicenseKey
    ) -> None:
        response = await client.post(
            "/v1/customer-portal/license-keys/validate",
            json={
                "key": license_key_external_ids.key,
                "organization_id": str(license_key_external_ids.organization_id),
                "external_customer_id": "usr_other",
            },
        )

        assert response.status_code == 404


@pytest.mark.anyio
class TestActivateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/license-keys/activate")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_activate_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/activate",
            json={
                "key": license_key_organization_second.key,
                "organization_id": str(license_key_organization_second.organization_id),
                "label": "test",
            },
        )

        assert response.status_code == 404

    async def test_returns_subscription(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=1, enable_customer_admin=False
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/customer-portal/license-keys/activate",
            json={
                "key": lk.key,
                "organization_id": str(lk.organization_id),
                "label": "test",
            },
            headers={"Polar-Version": str(V2027_01)},
        )

        assert response.status_code == 200
        assert response.json()["license_key"]["subscription"] is not None

    @pytest.mark.auth
    async def test_finance_role_forbidden(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        user_organization.role = OrganizationRole.finance
        await save_fixture(user_organization)

        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        response = await client.post(
            "/v1/license-keys/activate",
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "label": "finance activation",
            },
        )

        assert response.status_code == 403
        assert (
            response.json()["detail"]
            == PERMISSION_DENIED_MESSAGE[OrganizationPermission.products_manage]
        )
        assert await license_key_service.get_activation_count(session, lk) == 0


@pytest.mark.anyio
class TestDeactivateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/license-keys/deactivate")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_user_cannot_deactivate_other_organization_license_key(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        license_key_organization_second: LicenseKey,
    ) -> None:
        response = await client.post(
            "/v1/license-keys/deactivate",
            json={
                "key": license_key_organization_second.key,
                "organization_id": str(license_key_organization_second.organization_id),
                "activation_id": str(uuid.uuid4()),
            },
        )

        assert response.status_code == 404

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_deactivate(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        activation = LicenseKeyActivation(
            license_key=lk,
            label="test activation",
            conditions={},
            meta={},
        )
        await save_fixture(activation)

        response = await client.post(
            "/v1/license-keys/deactivate",
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "activation_id": str(activation.id),
            },
        )

        assert response.status_code == 204
        assert await license_key_service.get_activation_count(session, lk) == 0

    @pytest.mark.auth
    async def test_finance_role_forbidden(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        user_organization.role = OrganizationRole.finance
        await save_fixture(user_organization)

        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
                activations=BenefitLicenseKeyActivationCreateProperties(
                    limit=2, enable_customer_admin=True
                ),
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None

        activation = LicenseKeyActivation(
            license_key=lk,
            label="existing activation",
            conditions={},
            meta={},
        )
        await save_fixture(activation)

        response = await client.post(
            "/v1/license-keys/deactivate",
            json={
                "key": lk.key,
                "organization_id": str(organization.id),
                "activation_id": str(activation.id),
            },
        )

        assert response.status_code == 403
        assert (
            response.json()["detail"]
            == PERMISSION_DENIED_MESSAGE[OrganizationPermission.products_manage]
        )
        assert await license_key_service.get_activation_count(session, lk) == 1


@pytest.mark.anyio
class TestCustomerPortalRotateLicenseKey:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post(
            f"/v1/customer-portal/license-keys/{uuid.uuid4()}/rotate"
        )

        assert response.status_code == 401

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_rotate(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        benefit, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        old_key = lk.key

        response = await client.post(f"/v1/customer-portal/license-keys/{lk.id}/rotate")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == str(lk.id)
        assert data["key"] != old_key
        assert data["key"].startswith("TESTING-")
        assert data["status"] == "granted"
        assert data["benefit_id"] == str(benefit.id)

        refreshed = await repository.get_by_id(lk.id)
        assert refreshed is not None
        assert refreshed.key == data["key"]
        assert (
            await repository.get_by_organization_and_key(organization.id, old_key)
            is None
        )

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_rotate_revoked_400(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )
        repository = LicenseKeyRepository.from_session(session)
        lk = await repository.get_by_id(UUID(granted["license_key_id"]))
        assert lk is not None
        lk.status = LicenseKeyStatus.revoked
        await save_fixture(lk)

        response = await client.post(f"/v1/customer-portal/license-keys/{lk.id}/rotate")
        assert response.status_code == 400
        assert response.json() == {
            "error": "RotateNotPermitted",
            "detail": (
                "License key cannot be rotated in its current status. "
                "Current status: revoked. "
                "Allowed statuses: disabled, granted."
            ),
        }

    @pytest.mark.auth(CUSTOMER_AUTH_SUBJECT)
    async def test_cannot_rotate_other_customer_license_key(
        self,
        session: AsyncSession,
        redis: Redis,
        client: AsyncClient,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer_second: Customer,
    ) -> None:
        _, granted = await TestLicenseKey.create_benefit_and_grant(
            session,
            redis,
            save_fixture,
            customer=customer_second,
            organization=organization,
            product=product,
            properties=BenefitLicenseKeysCreateProperties(
                prefix="testing",
            ),
        )

        response = await client.post(
            f"/v1/customer-portal/license-keys/{granted['license_key_id']}/rotate"
        )
        assert response.status_code == 404
