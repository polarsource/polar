import pytest
from reauth.factors.backup_codes import (
    AlreadyUsedBackupCodeException,
    InvalidBackupCodeException,
)
from sqlalchemy import select

from polar.auth.factors import TOTPFactor, get_backup_codes_factor
from polar.config import settings
from polar.kit.auth_tokens import get_verifier
from polar.kit.crypto import get_token_hash_candidates
from polar.models import (
    TOTPEnrollment,
    User,
)
from polar.postgres import AsyncSession


@pytest.mark.anyio
class TestBackupCodesFactorVerify:
    @pytest.fixture
    def rotated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            settings, "HASH_SECRETS", {"k1": "retired", "k2": "current"}
        )
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k2")

    async def test_rewrapped_code_uses_original_key(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "HASH_SECRETS", {"k1": "a" * 32, "k2": "b" * 32})
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k2")
        code = "AAAAAAAAAA"
        digest = get_token_hash_candidates(code)["k1"].split("$")[1]
        stored = f"hmac-sha256$1$raw-k1${digest}"
        verifier = get_verifier("backup_codes")
        assert await verifier.verify_and_update(code, stored) == (
            True,
            await verifier.create(code),
        )

    async def test_new_enrollment_survives_key_rotation(
        self,
        session: AsyncSession,
        user: User,
        rotated: None,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k1")
        factor = await get_backup_codes_factor(session)
        codes, enrollment = await factor.enroll(user.id)
        assert enrollment.codes[0] == await get_verifier("backup_codes").create(
            codes[0]
        )

        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "k2")
        factor = await get_backup_codes_factor(session)
        verified = await factor.verify(user.id, codes[0])

        current = await get_verifier("backup_codes").create(codes[0])
        assert verified.codes == [current, *enrollment.codes[1:]]
        assert verified.used_codes == [current]
        with pytest.raises(AlreadyUsedBackupCodeException):
            await factor.verify(user.id, codes[0])

    async def test_rejects_an_unknown_code(
        self, session: AsyncSession, user: User
    ) -> None:
        factor = await get_backup_codes_factor(session)
        await factor.enroll(user.id)
        with pytest.raises(InvalidBackupCodeException):
            await factor.verify(user.id, "invalid")


@pytest.mark.anyio
class TestTOTPFactorInsert:
    async def test_secret_round_trips_through_encryption(
        self, session: AsyncSession, user: User
    ) -> None:
        factor = TOTPFactor(session)

        enrollment = await factor.enroll(user.id)

        totp = await session.scalar(
            select(TOTPEnrollment).where(TOTPEnrollment.identity_id == user.id)
        )
        assert totp is not None
        assert totp.secret_encrypted is not None
        stored = await factor.get_by_identity_id(user.id)
        assert stored is not None
        assert stored.secret == enrollment.secret
