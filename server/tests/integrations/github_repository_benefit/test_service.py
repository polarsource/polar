from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from githubkit.exception import RequestFailed
from httpx_oauth.oauth2 import OAuth2Token
from pytest_mock import MockerFixture

from polar.exceptions import ResourceAlreadyExists
from polar.integrations.github_repository_benefit.service import (
    GitHubRepositoryBenefitInvalidAccessToken,
    github_repository_benefit_user_service,
)
from polar.integrations.github_repository_benefit.types import SimpleUser
from polar.models import OAuthAccount, User
from polar.models.user import OAuthPlatform
from polar.postgres import AsyncSession
from polar.user.repository import UserRepository
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
class TestGetBillingPlan:
    async def test_github_exception_logged_with_context(
        self, mocker: MockerFixture
    ) -> None:
        """Test that GitHubException is properly logged with context"""
        # Create mock OAuth account
        oauth = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            account_id="12345",
        )

        # Create mock installation
        installation = MagicMock()
        installation.id = 60276577
        installation.target_type = "Organization"
        # Mock the account as a SimpleUser-like object
        mock_account = MagicMock(spec=SimpleUser)
        mock_account.login = "test-org"
        mock_account.id = 123
        installation.account = mock_account

        # Mock redis
        redis = MagicMock()

        # Mock the GitHub client to raise an exception
        mock_client = MagicMock()
        mock_response = AsyncMock()
        mock_response.side_effect = RequestFailed(
            MagicMock(status_code=403, json=lambda: {"message": "Forbidden"})
        )
        mock_client.rest.orgs.async_get = mock_response

        mocker.patch(
            "polar.integrations.github.client.get_app_installation_client",
            return_value=mock_client,
        )

        # Mock the logger to verify it's called with proper context
        mock_log = mocker.patch(
            "polar.integrations.github_repository_benefit.service.log"
        )

        # Call the method
        result = await github_repository_benefit_user_service.get_billing_plan(
            redis, oauth, installation
        )

        # Verify the result still returns an organization object with empty plan
        assert result is not None
        assert result.name == "test-org"
        assert result.is_personal is False
        assert result.plan_name == ""
        assert result.is_free is False

        # Verify log.exception was called with the right context
        assert mock_log.exception.called
        call_kwargs = mock_log.exception.call_args[1]
        assert call_kwargs["installation_id"] == 60276577
        assert call_kwargs["organization"] == "test-org"
        assert call_kwargs["error_type"] == "RequestFailed"

    async def test_unexpected_exception_logged_with_context(
        self, mocker: MockerFixture
    ) -> None:
        """Test that unexpected exceptions are properly logged with context"""
        # Create mock OAuth account
        oauth = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            account_id="12345",
        )

        # Create mock installation
        installation = MagicMock()
        installation.id = 60276577
        installation.target_type = "Organization"
        # Mock the account as a SimpleUser-like object
        mock_account = MagicMock(spec=SimpleUser)
        mock_account.login = "test-org"
        mock_account.id = 123
        installation.account = mock_account

        # Mock redis
        redis = MagicMock()

        # Mock the GitHub client to raise an unexpected exception
        mock_client = MagicMock()
        mock_response = AsyncMock()
        mock_response.side_effect = ValueError("Unexpected error")
        mock_client.rest.orgs.async_get = mock_response

        mocker.patch(
            "polar.integrations.github.client.get_app_installation_client",
            return_value=mock_client,
        )

        # Mock the logger to verify it's called with proper context
        mock_log = mocker.patch(
            "polar.integrations.github_repository_benefit.service.log"
        )

        # Call the method
        result = await github_repository_benefit_user_service.get_billing_plan(
            redis, oauth, installation
        )

        # Verify the result still returns an organization object with empty plan
        assert result is not None
        assert result.name == "test-org"
        assert result.is_personal is False
        assert result.plan_name == ""
        assert result.is_free is False

        # Verify log.exception was called with the right context
        assert mock_log.exception.called
        call_kwargs = mock_log.exception.call_args[1]
        assert call_kwargs["installation_id"] == 60276577
        assert call_kwargs["organization"] == "test-org"
        assert call_kwargs["error_type"] == "ValueError"
        assert call_kwargs["error_message"] == "Unexpected error"


async def _unauthorized_paginate(*args: object, **kwargs: object) -> AsyncIterator[Any]:
    raise RequestFailed(
        MagicMock(status_code=401, json=lambda: {"message": "Bad credentials"})
    )
    yield


@pytest.mark.anyio
class TestListUserInstallations:
    async def test_unauthorized_raises_invalid_access_token(
        self, mocker: MockerFixture
    ) -> None:
        oauth = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            account_id="12345",
        )
        mocker.patch.object(oauth, "get_access_token", AsyncMock(return_value="ghu"))

        mock_client = MagicMock()
        mock_client.paginate = _unauthorized_paginate
        mocker.patch(
            "polar.integrations.github.client.get_client", return_value=mock_client
        )

        with pytest.raises(GitHubRepositoryBenefitInvalidAccessToken) as e:
            await github_repository_benefit_user_service.list_user_installations(oauth)
        assert e.value.status_code == 401


@pytest.mark.anyio
class TestListRepositories:
    async def test_unauthorized_raises_invalid_access_token(
        self, mocker: MockerFixture
    ) -> None:
        oauth = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            account_id="12345",
        )
        mocker.patch.object(oauth, "get_access_token", AsyncMock(return_value="ghu"))

        installation = MagicMock()
        installation.id = 60276577
        installation.account = MagicMock(spec=SimpleUser)
        installation.account.login = "test-org"
        installation.account.id = 123

        mock_client = MagicMock()
        mock_client.paginate = _unauthorized_paginate
        mocker.patch(
            "polar.integrations.github.client.get_client", return_value=mock_client
        )

        with pytest.raises(GitHubRepositoryBenefitInvalidAccessToken) as e:
            await github_repository_benefit_user_service.list_repositories(
                oauth, [installation]
            )
        assert e.value.status_code == 401


@pytest.mark.anyio
class TestUpdateOAuthAccount:
    async def test_reconnect_replaces_other_accounts(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        for account_id in ("1", "2"):
            oauth_account = OAuthAccount(
                platform=OAuthPlatform.github_repository_benefit,
                account_id=account_id,
                account_email=f"{account_id}@example.com",
                account_username=f"old-{account_id}",
                user=user,
            )
            await oauth_account.set_tokens(access_token="old", refresh_token="old")
            await save_fixture(oauth_account)

        session.expunge_all()
        reloaded_user = await UserRepository.from_session(session).get_by_id(user.id)
        assert reloaded_user is not None

        github_client = MagicMock()
        github_client.rest.users.async_get_authenticated = AsyncMock(
            return_value=MagicMock(
                status_code=200, parsed_data=MagicMock(id=2, login="reconnected")
            )
        )
        mocker.patch(
            "polar.integrations.github.client.get_client", return_value=github_client
        )
        mocker.patch(
            "polar.integrations.github_repository_benefit.service.github_user_service.fetch_authenticated_user_primary_email",
            return_value=("2@example.com", True),
        )
        token_data = OAuth2Token(
            {"access_token": "new", "refresh_token": "new", "expires_in": 3600}
        )

        with pytest.raises(ResourceAlreadyExists):
            await github_repository_benefit_user_service.create_oauth_account(
                session, reloaded_user, token_data
            )
        await github_repository_benefit_user_service.update_oauth_account(
            session, reloaded_user, token_data
        )

        account = await github_repository_benefit_user_service.get_oauth_account(
            session, reloaded_user
        )
        assert reloaded_user.oauth_accounts == [account]
        assert account.account_id == "2"
        assert account.account_username == "reconnected"
        assert await account.get_access_token() == "new"
