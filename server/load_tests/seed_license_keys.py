"""
Seed license keys for the license key load test scenarios.

Writes to the database configured for this environment, so only point it at a
local or staging database. Prints the environment variables the scenarios need.

Usage:
    uv run python -m load_tests.seed_license_keys --keys 100
"""

import argparse
import asyncio
import sys

from polar.kit.db.postgres import create_async_sessionmaker
from polar.license_key.schemas import LicenseKeyCreate
from polar.models import LicenseKey, LicenseKeyActivation
from polar.models.benefit import BenefitType
from polar.models.license_key import LicenseKeyStatus
from polar.postgres import create_async_engine
from tests.fixtures.database import save_fixture_factory
from tests.fixtures.random_objects import (
    create_account,
    create_benefit,
    create_customer,
    create_organization,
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
        customer = await create_customer(save_fixture, organization=organization)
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

        license_keys = [
            LicenseKey(
                organization=organization,
                customer=customer,
                benefit=benefit,
                key=LicenseKeyCreate.generate_key(prefix="LOADTEST"),
                status=LicenseKeyStatus.granted,
                limit_activations=limit_activations,
            )
            for _ in range(keys)
        ]
        session.add_all(license_keys)
        await session.flush()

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
