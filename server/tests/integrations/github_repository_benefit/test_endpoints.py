from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from httpx2 import AsyncClient
from httpx_oauth.oauth2 import OAuth2Token
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.exceptions import Unauthorized
from polar.integrations.github_repository_benefit.endpoints import (
    get_decoded_token_state,
)
from polar.integrations.github_repository_benefit.service import github_oauth_client
from polar.kit import jwt
from polar.kit.utils import utc_now
from polar.models import OAuthAccount, User
from polar.models.user import OAuthPlatform
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
class TestGetDecodedTokenState:
    async def test_expired_state_raises_unauthorized(self) -> None:
        expired_state = await jwt.encode(
            data={"return_to": "/"},
            type="github_repository_benefit_oauth",
            expires_at=utc_now() - timedelta(minutes=1),
        )
        token_data = OAuth2Token({"access_token": "ghu_test"})

        with pytest.raises(Unauthorized):
            await get_decoded_token_state((token_data, expired_state))


@pytest.mark.anyio
class TestUserAuthorize:
    @pytest.mark.auth
    async def test_prompts_for_account_selection(self, client: AsyncClient) -> None:
        response = await client.get(
            "/v1/integrations/github_repository_benefit/user/authorize",
            params={"return_to": "/dashboard"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        query = parse_qs(urlparse(response.headers["location"]).query)
        assert query["prompt"] == ["select_account"]
        assert query["scope"] == ["user user.email"]


@pytest.mark.anyio
class TestUserCallback:
    @pytest.mark.auth
    async def test_access_token_missing_from_response_redirects_with_error(
        self,
        client: AsyncClient,
        session: AsyncSession,
        user: User,
        mocker: MockerFixture,
    ) -> None:
        state = await jwt.encode(
            data={"return_to": "/dashboard"},
            type="github_repository_benefit_oauth",
        )
        mocker.patch.object(
            github_oauth_client,
            "get_access_token",
            new=AsyncMock(
                return_value={
                    "error": "bad_verification_code",
                    "error_description": "The code passed is incorrect or expired.",
                }
            ),
        )

        response = await client.get(
            "/v1/integrations/github_repository_benefit/user/callback",
            params={"state": state, "code": "invalid-code"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert "error=Failed+to+get+access+token" in response.headers["location"]

        result = await session.execute(
            select(OAuthAccount).where(OAuthAccount.user_id == user.id)
        )
        assert result.scalars().all() == []

    @pytest.mark.auth
    async def test_switching_account_redirects_with_confirmation(
        self,
        client: AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        mocker: MockerFixture,
    ) -> None:
        oauth_account = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            account_id="1",
            account_email="old@example.com",
            account_username="old",
            user=user,
        )
        await oauth_account.set_tokens(access_token="old", refresh_token="old")
        await save_fixture(oauth_account)

        mocker.patch.object(
            github_oauth_client,
            "get_access_token",
            return_value=OAuth2Token(
                {"access_token": "new", "refresh_token": "new", "expires_in": 3600}
            ),
        )
        github_client = MagicMock()
        github_client.rest.users.async_get_authenticated = AsyncMock(
            return_value=MagicMock(
                status_code=200, parsed_data=MagicMock(id=2, login="new")
            )
        )
        mocker.patch(
            "polar.integrations.github.client.get_client", return_value=github_client
        )
        mocker.patch(
            "polar.integrations.github_repository_benefit.service.github_user_service.fetch_authenticated_user_primary_email",
            return_value=("new@example.com", True),
        )
        state = await jwt.encode(
            data={"return_to": "/dashboard?create_benefit=true"},
            type="github_repository_benefit_oauth",
        )

        response = await client.get(
            "/v1/integrations/github_repository_benefit/user/callback",
            params={"state": state, "code": "valid-code"},
            follow_redirects=False,
        )

        assert response.status_code == 303
        assert parse_qs(urlparse(response.headers["location"]).query) == {
            "create_benefit": ["true"],
            "toast": ["true"],
            "status": ["Now connected as @new (was @old)"],
        }
