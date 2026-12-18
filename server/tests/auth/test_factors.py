from unittest.mock import MagicMock

import pytest
from reauth.factors.backup_codes import (
    AlreadyUsedBackupCodeException,
    InvalidBackupCodeException,
)
from sqlalchemy import select

from polar.auth.factors import TOTPFactor, get_backup_codes_factor, get_org_factors
from polar.auth.oauth2.state import OAuth2StateService
from polar.config import settings
from polar.exceptions import ResourceNotFound
from polar.kit.auth_tokens import get_verifier
from polar.kit.crypto import get_token_hash_candidates
from polar.models import (
    Organization,
    OrganizationSSOConnection,
    TOTPEnrollment,
    User,
)
from polar.models.organization_sso_connection import (
    OIDCAuthMethod,
    OIDCConfiguration,
    OrganizationSSOConnectionType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


async def enable_sso(
    save_fixture: SaveFixture, organization: Organization, *, enabled: bool = True
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "sso_enabled": enabled,
    }
    await save_fixture(organization)


async def create_sso_connection(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    enabled: bool,
) -> OrganizationSSOConnection:
    configuration: OIDCConfiguration = {
        "issuer": "https://idp.example.com",
        "client_id": "client-id",
        "auth_method": OIDCAuthMethod.client_secret,
        "authorization_parameters": {},
    }
    id = OrganizationSSOConnection.generate_id()
    connection = OrganizationSSOConnection(
        id=id,
        client_secret_encrypted=await OrganizationSSOConnection.encrypt_client_secret(
            id, "secret"
        ),
        organization=organization,
        type=OrganizationSSOConnectionType.oidc,
        configuration=configuration,
        enabled=enabled,
    )
    await save_fixture(connection)
    return connection


@pytest.mark.anyio
class TestGetOrgFactors:
    async def test_unknown_slug(self, session: AsyncSession) -> None:
        with pytest.raises(ResourceNotFound):
            await get_org_factors(
                slug="does-not-exist",
                base_factors=set(),
                session=session,
                state_service=OAuth2StateService(await session.connection()),
            )

    async def test_only_enabled_connections_become_factors(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        assert organization.slug is not None
        await enable_sso(save_fixture, organization)
        enabled = await create_sso_connection(save_fixture, organization, enabled=True)
        await create_sso_connection(save_fixture, organization, enabled=False)

        factors = await get_org_factors(
            slug=organization.slug,
            base_factors=set(),
            session=session,
            state_service=OAuth2StateService(await session.connection()),
        )

        assert {factor.identifier for factor in factors} == {str(enabled.id)}

    async def test_offers_base_factors_when_not_enforced(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        assert organization.slug is not None
        await enable_sso(save_fixture, organization)
        connection = await create_sso_connection(
            save_fixture, organization, enabled=True
        )
        base_factor = MagicMock()

        factors = await get_org_factors(
            slug=organization.slug,
            base_factors={base_factor},
            session=session,
            state_service=OAuth2StateService(await session.connection()),
        )

        assert base_factor in factors
        assert any(
            factor.identifier == str(connection.id)
            for factor in factors
            if factor is not base_factor
        )

    async def test_excludes_base_factors_when_enforced(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        assert organization.slug is not None
        await enable_sso(save_fixture, organization)
        connection = await create_sso_connection(
            save_fixture, organization, enabled=True
        )
        organization.sso_enforced = True
        await save_fixture(organization)
        base_factor = MagicMock()

        factors = await get_org_factors(
            slug=organization.slug,
            base_factors={base_factor},
            session=session,
            state_service=OAuth2StateService(await session.connection()),
        )

        assert base_factor not in factors
        assert {factor.identifier for factor in factors} == {str(connection.id)}

    async def test_no_sso_factors_when_feature_disabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        assert organization.slug is not None
        await create_sso_connection(save_fixture, organization, enabled=True)
        base_factor = MagicMock()

        factors = await get_org_factors(
            slug=organization.slug,
            base_factors={base_factor},
            session=session,
            state_service=OAuth2StateService(await session.connection()),
        )

        assert factors == {base_factor}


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
