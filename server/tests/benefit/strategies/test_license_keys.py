from typing import cast
from uuid import UUID

import pytest
from dateutil.relativedelta import relativedelta
from pytest_mock import MockerFixture

from polar.benefit.grant.repository import BenefitGrantRepository
from polar.benefit.grant.service import benefit_grant as benefit_grant_service
from polar.benefit.strategies.license_keys.properties import (
    BenefitGrantLicenseKeysProperties,
)
from polar.benefit.strategies.license_keys.schemas import (
    BenefitLicenseKeyExpirationProperties,
    BenefitLicenseKeysCreateProperties,
)
from polar.benefit.tasks import benefit_grant, benefit_revoke, benefit_update
from polar.kit.utils import utc_now
from polar.license_key.repository import LicenseKeyRepository
from polar.models import (
    BenefitGrant,
    Customer,
    LicenseKey,
    MemberRole,
    Organization,
    Product,
)
from polar.models.benefit import BenefitType
from polar.models.license_key import LicenseKeyStatus
from polar.postgres import AsyncSession
from polar.redis import Redis
from tests.fixtures.database import SaveFixture
from tests.fixtures.license_key import TestLicenseKey
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_benefit,
    create_member,
    create_order,
    create_subscription,
    set_product_benefits,
)

EXPIRING_PROPERTIES = BenefitLicenseKeysCreateProperties(
    prefix="testing",
    expires=BenefitLicenseKeyExpirationProperties(ttl=1, timeframe="year"),
).model_dump(mode="json")


async def _get_license_key(session: AsyncSession, grant: BenefitGrant) -> LicenseKey:
    properties = cast(BenefitGrantLicenseKeysProperties, grant.properties)
    repository = LicenseKeyRepository.from_session(session)
    license_key = await repository.get_by_id(UUID(properties["license_key_id"]))
    assert license_key is not None
    return license_key


@pytest.mark.anyio
class TestGrantExpiration:
    async def test_subscription_grant_never_sets_expiration(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )

        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        license_key = await _get_license_key(session, grant)
        assert license_key.expires_at is None

    async def test_order_grant_sets_expiration(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        order = await create_order(save_fixture, customer=customer, product=product)

        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, order=order
        )

        license_key = await _get_license_key(session, grant)
        assert license_key.expires_at is not None

    async def test_update_subscription_grant_unsets_expiration(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )
        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )

        license_key = await _get_license_key(session, grant)
        # Simulate a key granted with an expiration before the rule was introduced.
        license_key.expires_at = utc_now() + relativedelta(days=30)
        session.add(license_key)
        await session.flush()

        benefit_grant_repository = BenefitGrantRepository.from_session(session)
        loaded_grant = await benefit_grant_repository.get_by_id(
            grant.id, options=benefit_grant_repository.get_eager_options()
        )
        assert loaded_grant is not None
        await benefit_grant_service.update_benefit_grant(session, redis, loaded_grant)

        license_key = await _get_license_key(session, grant)
        assert license_key.expires_at is None

    async def test_update_order_grant_keeps_expiration_anchored_to_purchase(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        order = await create_order(save_fixture, customer=customer, product=product)
        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, order=order
        )

        license_key = await _get_license_key(session, grant)
        license_key.created_at = utc_now() - relativedelta(months=6)
        session.add(license_key)
        await session.flush()

        benefit_grant_repository = BenefitGrantRepository.from_session(session)
        loaded_grant = await benefit_grant_repository.get_by_id(
            grant.id, options=benefit_grant_repository.get_eager_options()
        )
        assert loaded_grant is not None
        await benefit_grant_service.update_benefit_grant(session, redis, loaded_grant)

        license_key = await _get_license_key(session, grant)
        assert license_key.expires_at == license_key.created_at + relativedelta(years=1)


@pytest.mark.anyio
class TestRevokeRegrant:
    async def test_reuses_and_unrevokes_key(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        subscription = await create_subscription(
            save_fixture, product=product, customer=customer
        )

        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        original_key = await _get_license_key(session, grant)

        revoked = await benefit_grant_service.revoke_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        revoked_key = await _get_license_key(session, revoked)
        assert revoked_key.id == original_key.id
        assert revoked_key.status == LicenseKeyStatus.revoked

        regranted = await benefit_grant_service.grant_benefit(
            session, redis, customer, benefit, subscription=subscription
        )
        regranted_key = await _get_license_key(session, regranted)
        assert regranted_key.id == original_key.id
        assert regranted_key.status == LicenseKeyStatus.granted

    async def test_survives_worker_grant_revoke_cycle(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            properties=EXPIRING_PROPERTIES,
        )
        await set_product_benefits(save_fixture, product=product, benefits=[benefit])
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        session.expunge_all()
        await benefit_grant(customer.id, benefit.id, subscription_id=subscription.id)
        granted = await TestLicenseKey.get_customer_licenses(session, customer)
        assert len(granted) == 1
        original_id = granted[0].id

        session.expunge_all()
        await benefit_revoke(customer.id, benefit.id, subscription_id=subscription.id)
        revoked = await TestLicenseKey.get_customer_licenses(session, customer)
        assert revoked[0].status == LicenseKeyStatus.revoked

        session.expunge_all()
        await benefit_grant(customer.id, benefit.id, subscription_id=subscription.id)
        regranted = await TestLicenseKey.get_customer_licenses(session, customer)
        assert len(regranted) == 1
        assert regranted[0].id == original_id
        assert regranted[0].status == LicenseKeyStatus.granted


@pytest.mark.anyio
class TestVersionMove:
    @pytest.mark.parametrize(
        ("new_limit_usage", "expected_limit_usage"),
        [
            pytest.param(20, 20, id="changed_limits_are_applied"),
            pytest.param(10, 50, id="unchanged_limits_keep_key_values"),
        ],
    )
    async def test_keeps_key_on_new_benefit_version(
        self,
        new_limit_usage: int,
        expected_limit_usage: int,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        customer: Customer,
        organization: Organization,
        product: Product,
        product_second: Product,
    ) -> None:
        previous = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            external_id="license",
            is_current=False,
            properties=BenefitLicenseKeysCreateProperties(limit_usage=10).model_dump(),
        )
        current = await create_benefit(
            save_fixture,
            type=BenefitType.license_keys,
            organization=organization,
            external_id="license",
            properties=BenefitLicenseKeysCreateProperties(
                limit_usage=new_limit_usage
            ).model_dump(),
        )
        await set_product_benefits(save_fixture, product=product, benefits=[previous])
        await set_product_benefits(
            save_fixture, product=product_second, benefits=[current]
        )
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        owner = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
        )
        grant = await benefit_grant_service.grant_benefit(
            session, redis, customer, previous, member=owner, subscription=subscription
        )
        original = await _get_license_key(session, grant)
        original.usage = 7
        original.limit_usage = 50
        await save_fixture(original)
        original_key = original.key
        enqueue_job = mocker.patch("polar.benefit.grant.service.enqueue_job")

        await benefit_grant_service.enqueue_benefits_grants(
            session, "grant", customer, product_second, subscription=subscription
        )
        enqueue_job.assert_called_once_with("benefit.update", benefit_grant_id=grant.id)
        await session.flush()
        session.expunge_all()
        await benefit_update(grant.id)

        [license_key] = await TestLicenseKey.get_customer_licenses(session, customer)
        moved = await BenefitGrantRepository.from_session(session).get_by_id(grant.id)
        assert moved is not None
        assert (moved.benefit_id, moved.is_granted) == (current.id, True)
        assert (
            license_key.id,
            license_key.key,
            license_key.benefit_id,
            license_key.status,
            license_key.usage,
            license_key.limit_usage,
        ) == (
            original.id,
            original_key,
            current.id,
            LicenseKeyStatus.granted,
            7,
            expected_limit_usage,
        )
