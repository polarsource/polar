import pytest
from reauth.factors.backup_codes import AlreadyUsedBackupCodeException

from polar.auth.factors import get_backup_codes_factor
from polar.config import settings
from polar.kit.auth_tokens import get_verifier
from polar.kit.crypto import get_token_hash_candidates
from polar.models import BackupCodesEnrollment, User
from polar.postgres import AsyncSession
from scripts.backfill_backup_code_verifiers import backfill
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
async def test_backfill_preserves_redemption_and_rotation(
    session: AsyncSession,
    save_fixture: SaveFixture,
    user: User,
    user_second: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "SECRET", "a" * 32)
    monkeypatch.setattr(settings, "HASH_SECRETS", {"k1": "b" * 32, "k2": "c" * 32})
    monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k2")
    bare = get_token_hash_candidates("AAAAAAAAAA")[None]
    keyed = get_token_hash_candidates("BBBBBBBBBB")["k1"]
    verifier = get_verifier("backup_codes")
    native = await verifier.create("CCCCCCCCCC")
    first = BackupCodesEnrollment(
        identity_id=user.id,
        codes_hashes=[bare, keyed, native],
        used_codes_hashes=[bare],
    )
    second = BackupCodesEnrollment(
        identity_id=user_second.id,
        codes_hashes=[bare, keyed],
        used_codes_hashes=[keyed],
    )
    await save_fixture(first)
    await save_fixture(second)

    assert await backfill(session, execute=False, batch_size=1) == 2
    assert first.codes_hashes == [bare, keyed, native]
    assert await backfill(session, execute=True, batch_size=1) == 2
    assert await backfill(session, execute=True, batch_size=1) == 0
    await session.refresh(first)
    assert first.codes_hashes[2] == native
    assert first.used_codes_hashes == [first.codes_hashes[0]]

    factor = await get_backup_codes_factor(session)
    with pytest.raises(AlreadyUsedBackupCodeException):
        await factor.verify(user.id, "AAAAAAAAAA")
    with pytest.raises(AlreadyUsedBackupCodeException):
        await factor.verify(user_second.id, "BBBBBBBBBB")
    verified = await factor.verify(user.id, "BBBBBBBBBB")
    assert verified.used_codes[-1] == await verifier.create("BBBBBBBBBB")
    await factor.verify(user_second.id, "AAAAAAAAAA")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("codes", "used", "message"),
    [
        (["unknown$" + "a" * 64], [], "Missing or undersized"),
        (["malformed"], [], "Invalid backup code digest"),
        (["a" * 64], ["b" * 64], "Used backup code missing"),
    ],
)
async def test_rejects_unconvertible_enrollments(
    session: AsyncSession,
    save_fixture: SaveFixture,
    user: User,
    codes: list[str],
    used: list[str],
    message: str,
) -> None:
    enrollment = BackupCodesEnrollment(
        identity_id=user.id, codes_hashes=codes, used_codes_hashes=used
    )
    await save_fixture(enrollment)
    with pytest.raises(ValueError, match=message):
        await backfill(session, execute=True, batch_size=1)
    await session.refresh(enrollment)
    assert enrollment.codes_hashes == codes
    assert enrollment.used_codes_hashes == used
