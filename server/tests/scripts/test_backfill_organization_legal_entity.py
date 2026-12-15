from typing import Any

import pytest

from polar.kit.db.postgres import AsyncSession
from polar.models import Organization, User
from scripts.backfill_organization_legal_entity import backfill_statement
from scripts.helper import run_batched_update
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_organization,
    create_payout_account,
)


async def _organization(
    save_fixture: SaveFixture,
    user: User,
    *,
    payout_account_data: dict[str, Any] | None = None,
    legal_entity: dict[str, str] | None = None,
) -> Organization:
    organization = await create_organization(
        save_fixture,
        await create_account(save_fixture, user),
        legal_entity=legal_entity,
    )
    organization.name = "Acme"
    await save_fixture(organization)
    if payout_account_data is not None:
        payout_account = await create_payout_account(save_fixture, organization, user)
        payout_account.data = payout_account_data
        await save_fixture(payout_account)
    return organization


@pytest.mark.anyio
async def test_backfills_legal_entity_from_stripe_business_type(
    session: AsyncSession, save_fixture: SaveFixture, user: User
) -> None:
    individual = await _organization(
        save_fixture, user, payout_account_data={"business_type": "individual"}
    )
    company = await _organization(
        save_fixture,
        user,
        payout_account_data={
            "business_type": "company",
            "company": {"name": "Acme Corporation Ltd."},
        },
    )
    non_profit_without_name = await _organization(
        save_fixture, user, payout_account_data={"business_type": "non_profit"}
    )
    unknown = await _organization(
        save_fixture, user, payout_account_data={"business_type": None}
    )
    no_payout_account = await _organization(save_fixture, user)
    already_set = await _organization(
        save_fixture,
        user,
        payout_account_data={"business_type": "company"},
        legal_entity={"type": "individual"},
    )
    modified_at = company.modified_at

    updated = await run_batched_update(
        backfill_statement(), batch_size=1, sleep_seconds=0, session=session
    )

    assert updated == 3
    organizations = (
        individual,
        company,
        non_profit_without_name,
        unknown,
        no_payout_account,
        already_set,
    )
    for organization in organizations:
        await session.refresh(organization)
    assert individual.legal_entity == {"type": "individual"}
    assert company.legal_entity == {
        "type": "company",
        "registered_name": "Acme Corporation Ltd.",
    }
    assert company.modified_at == modified_at
    assert non_profit_without_name.legal_entity == {
        "type": "company",
        "registered_name": "Acme",
    }
    assert unknown.legal_entity is None
    assert no_payout_account.legal_entity is None
    assert already_set.legal_entity == {"type": "individual"}
