from datetime import timedelta

import pytest
import time_machine

from polar.kit.utils import utc_now
from polar.models import Customer, PaymentRecoverySession
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.postgres import AsyncSession
from polar.shared_payment_token.repository import PaymentRecoverySessionRepository
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_payment_method


@pytest.mark.anyio
async def test_cleanup_keeps_nonce_until_proof_expires(
    session: AsyncSession, save_fixture: SaveFixture, customer: Customer
) -> None:
    payment_method = await create_payment_method(
        save_fixture, customer, type=SHARED_PAYMENT_TOKEN_TYPE
    )
    now = utc_now()
    recovery = PaymentRecoverySession(
        payment_method_id=payment_method.id,
        token="expired_token_hash",
        expires_at=now - timedelta(minutes=1),
        proof_nonce="live_proof",
        proof_expires_at=now + timedelta(minutes=1),
    )
    await save_fixture(recovery)
    repository = PaymentRecoverySessionRepository.from_session(session)

    await repository.delete_expired()
    assert await session.get(PaymentRecoverySession, recovery.id) is not None

    with time_machine.travel(now + timedelta(minutes=2)):
        await repository.delete_expired()
    assert await session.get(PaymentRecoverySession, recovery.id) is None
