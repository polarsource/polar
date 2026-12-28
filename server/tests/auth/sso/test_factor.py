import uuid

import pytest

from polar.auth.oauth2.state import OAuth2StateService
from polar.auth.sso.factor import (
    SSOClientSecretFactor,
    SSOPrivateKeyJWTFactor,
    build_sso_factor,
)
from polar.kit.signer import get_signer
from polar.models import OrganizationSSOConnection
from polar.models.organization_sso_connection import (
    OIDCAuthMethod,
    OIDCConfiguration,
    OrganizationSSOConnectionType,
)
from polar.postgres import AsyncSession


def build_connection(
    configuration: OIDCConfiguration,
) -> OrganizationSSOConnection:
    return OrganizationSSOConnection(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        type=OrganizationSSOConnectionType.oidc,
        configuration=configuration,
        enabled=True,
    )


@pytest.mark.anyio
class TestBuildSSOFactor:
    async def test_client_secret(self, session: AsyncSession) -> None:
        connection = build_connection(
            {
                "issuer": "https://idp.example.com",
                "client_id": "client-id",
                "auth_method": OIDCAuthMethod.client_secret,
                "authorization_parameters": {},
            }
        )
        connection.client_secret_encrypted = (
            await OrganizationSSOConnection.encrypt_client_secret(
                connection.id, "secret"
            )
        )

        factor = await build_sso_factor(
            connection,
            organization_slug="acme",
            state_service=OAuth2StateService(await session.connection()),
        )

        assert isinstance(factor, SSOClientSecretFactor)
        assert factor._client_secret == "secret"
        assert factor.identifier == str(connection.id)
        assert factor.connection_id == connection.id
        assert factor.organization_slug == "acme"
        assert factor.client_id == "client-id"
        assert (
            factor.discovery_endpoint
            == "https://idp.example.com/.well-known/openid-configuration"
        )

    async def test_private_key_jwt(self, session: AsyncSession) -> None:
        connection = build_connection(
            {
                "issuer": "https://idp.example.com",
                "client_id": "client-id",
                "auth_method": OIDCAuthMethod.private_key_jwt,
                "authorization_parameters": {},
            }
        )

        factor = await build_sso_factor(
            connection,
            organization_slug="acme",
            state_service=OAuth2StateService(await session.connection()),
        )

        assert isinstance(factor, SSOPrivateKeyJWTFactor)
        assert factor.identifier == str(connection.id)
        assert factor.connection_id == connection.id
        assert factor.organization_slug == "acme"
        assert factor.client_id == "client-id"
        assert factor._signer is get_signer()

    async def test_issuer_trailing_slash_is_stripped(
        self, session: AsyncSession
    ) -> None:
        connection = build_connection(
            {
                "issuer": "https://idp.example.com/",
                "client_id": "client-id",
                "auth_method": OIDCAuthMethod.client_secret,
                "authorization_parameters": {},
            }
        )
        connection.client_secret_encrypted = (
            await OrganizationSSOConnection.encrypt_client_secret(
                connection.id, "secret"
            )
        )

        factor = await build_sso_factor(
            connection,
            organization_slug="acme",
            state_service=OAuth2StateService(await session.connection()),
        )

        assert (
            factor.discovery_endpoint
            == "https://idp.example.com/.well-known/openid-configuration"
        )
