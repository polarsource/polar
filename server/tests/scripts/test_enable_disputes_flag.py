from datetime import datetime, timedelta

import pytest

from polar.kit.db.postgres import AsyncSession
from polar.kit.utils import utc_now
from polar.models import Organization, User
from polar.models.dispute import DisputeStatus
from scripts.enable_disputes_flag import (
    enable_statement,
    past_due_once_enabled_statement,
)
from scripts.helper import run_batched_update
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_account,
    create_customer,
    create_dispute,
    create_order,
    create_organization,
    create_payment,
)


async def _organization(
    save_fixture: SaveFixture,
    user: User,
    *,
    feature_settings: dict[str, bool] | None = None,
    dispute_due_by: datetime | None = None,
    dispute_status: DisputeStatus = DisputeStatus.needs_response,
) -> Organization:
    organization = await create_organization(
        save_fixture,
        await create_account(save_fixture, user),
        feature_settings=feature_settings or {},
    )
    if dispute_due_by is not None:
        customer = await create_customer(save_fixture, organization=organization)
        order = await create_order(save_fixture, customer=customer)
        payment = await create_payment(save_fixture, organization, order=order)
        await create_dispute(
            save_fixture,
            order,
            payment,
            status=dispute_status,
            evidence_due_by=dispute_due_by,
            payment_processor_id=str(organization.id),
        )
    return organization


@pytest.mark.anyio
async def test_enables_the_flag_except_where_a_dispute_would_be_past_due(
    session: AsyncSession, save_fixture: SaveFixture, user: User
) -> None:
    soon = utc_now() + timedelta(days=2)
    later = utc_now() + timedelta(days=10)
    no_disputes = await _organization(
        save_fixture, user, feature_settings={"checkout_localization_enabled": True}
    )
    due_later = await _organization(save_fixture, user, dispute_due_by=later)
    resolved = await _organization(
        save_fixture, user, dispute_due_by=soon, dispute_status=DisputeStatus.lost
    )
    held_back = await _organization(save_fixture, user, dispute_due_by=soon)
    modified_at = no_disputes.modified_at

    updated = await run_batched_update(
        enable_statement(), batch_size=1, sleep_seconds=0, session=session
    )

    assert updated == 3
    for organization in (no_disputes, due_later, resolved, held_back):
        await session.refresh(organization)
    assert no_disputes.feature_settings == {
        "checkout_localization_enabled": True,
        "disputes_enabled": True,
    }
    assert no_disputes.modified_at == modified_at
    assert due_later.feature_settings["disputes_enabled"] is True
    assert resolved.feature_settings["disputes_enabled"] is True
    assert "disputes_enabled" not in held_back.feature_settings

    disputes = (await session.scalars(past_due_once_enabled_statement())).all()
    assert [dispute.payment_processor_id for dispute in disputes] == [str(held_back.id)]
