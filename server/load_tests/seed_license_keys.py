"""
Seed license keys for the license key load test scenarios.

Each key belongs to its own customer and is granted like in production: half
through an active subscription, half through a paid one-time order, each with
its benefit grant. The first key also gets one activation.

Writes to the database configured for this environment, so only point it at a
local or staging database. Prints the environment variables the scenarios need.

Usage:
    uv run python -m load_tests.seed_license_keys --keys 100
"""

import argparse
import asyncio
import sys

from polar.enums import SubscriptionRecurringInterval
from polar.kit.db.postgres import create_async_sessionmaker
from polar.license_key.schemas import LicenseKeyCreate
from polar.models import LicenseKey, LicenseKeyActivation
from polar.models.benefit import BenefitType
from polar.models.license_key import LicenseKeyStatus
from polar.models.subscription import SubscriptionStatus
from polar.postgres import create_async_engine
from tests.fixtures.database import save_fixture_factory
from tests.fixtures.random_objects import (
    create_account,
    create_benefit,
    create_benefit_grant,
    create_customer,
    create_order,
    create_organization,
    create_product,
    create_subscription,
    create_user,
)


async def seed(keys: int, limit_activations: int) -> dict[str, str]:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    async with sessionmaker() as session:
        save_fixture = save_fixture_factory(session)
        user = await create_user(save_fixture)
        account = await create_account(save_fixture, user)
        organization = await create_organization(
            save_fixture, account, name_prefix="loadtest"
        )
        recurring_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        one_time_product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.license_keys,
            properties={
                "prefix": "LOADTEST",
                "expires": None,
                "activations": {
                    "limit": limit_activations,
                    "enable_customer_admin": False,
                },
                "limit_usage": None,
            },
        )

        license_keys: list[LicenseKey] = []
        for index in range(keys):
            customer = await create_customer(
                save_fixture,
                organization=organization,
                email=f"loadtest+{index}@example.com",
            )
            license_key = LicenseKey(
                organization=organization,
                customer=customer,
                benefit=benefit,
                key=LicenseKeyCreate.generate_key(prefix="LOADTEST"),
                status=LicenseKeyStatus.granted,
                limit_activations=limit_activations,
            )
            await save_fixture(license_key)
            properties = {
                "license_key_id": str(license_key.id),
                "display_key": license_key.display_key,
            }
            if index % 2 == 0:
                subscription = await create_subscription(
                    save_fixture,
                    product=recurring_product,
                    customer=customer,
                    status=SubscriptionStatus.active,
                )
                await create_benefit_grant(
                    save_fixture,
                    customer,
                    benefit,
                    granted=True,
                    properties=properties,
                    subscription=subscription,
                )
            else:
                order = await create_order(
                    save_fixture, customer=customer, product=one_time_product
                )
                await create_benefit_grant(
                    save_fixture,
                    customer,
                    benefit,
                    granted=True,
                    properties=properties,
                    order=order,
                )
            license_keys.append(license_key)

        activation = LicenseKeyActivation(
            license_key=license_keys[0], label="loadtest", conditions={}, meta={}
        )
        session.add(activation)
        await session.commit()

        env = {
            "LOAD_TEST_ORGANIZATION_ID": str(organization.id),
            "LOAD_TEST_LICENSE_KEYS": ",".join(lk.key for lk in license_keys),
            "LOAD_TEST_LICENSE_KEY_ACTIVATION_ID": str(activation.id),
        }
    await engine.dispose()
    return env


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keys", type=int, default=100)
    parser.add_argument("--limit-activations", type=int, default=1000)
    args = parser.parse_args()

    env = asyncio.run(seed(args.keys, args.limit_activations))
    for name, value in env.items():
        sys.stdout.write(f'export {name}="{value}"\n')


if __name__ == "__main__":
    main()
