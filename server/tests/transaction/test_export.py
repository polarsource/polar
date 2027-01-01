import csv
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from polar.kit.utils import utc_now
from polar.models import Account
from polar.models.transaction import PlatformFeeType
from polar.postgres import AsyncSession
from polar.transaction.export import TransactionExportColumn, generate_csv
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_balance_transaction
from tests.transaction.conftest import create_transaction


@pytest.mark.anyio
async def test_reversal_status(
    session: AsyncSession, save_fixture: SaveFixture, account: Account
) -> None:
    held = await create_balance_transaction(save_fixture, account=account, amount=5000)
    released = await create_balance_transaction(
        save_fixture,
        account=account,
        amount=6000,
        created_at=utc_now() - timedelta(days=8),
    )
    await create_balance_transaction(
        save_fixture, account=account, amount=-5000, balance_reversal_transaction=held
    )
    await create_balance_transaction(
        save_fixture,
        account=account,
        amount=-6000,
        balance_reversal_transaction=released,
    )
    fee = await create_transaction(
        save_fixture,
        account=account,
        amount=-1500,
        platform_fee_type=PlatformFeeType.dispute,
    )
    fee.balance_reversal_transaction = held
    await session.flush()

    lines = [
        line
        async for line in generate_csv(
            session,
            account,
            type=None,
            exclude_platform_fees=False,
            created_after=None,
            created_before=None,
            timezone=ZoneInfo("UTC"),
            columns=[
                TransactionExportColumn.net_amount,
                TransactionExportColumn.status,
            ],
        )
    ]
    statuses = {float(row["Net"]): row["Status"] for row in csv.DictReader(lines)}
    assert statuses == {
        50: "pending",
        -50: "pending",
        60: "available",
        -60: "available",
        -15: "available",
    }
