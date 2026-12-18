import pytest
from pytest_mock import MockerFixture
from reauth.factors.oauth2.base import OAuth2Account

from polar.auth.exceptions import GetEmailError, UnverifiedEmailError
from polar.auth.oauth2.factor import get_verified_email
from polar.auth.oauth2.github import GitHubFactor
from polar.auth.oauth2.state import OAuth2StateService
from polar.postgres import AsyncSession


@pytest.mark.anyio
class TestGitHubGetEmail:
    async def test_no_primary_email(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        oauth_account: OAuth2Account,
    ) -> None:
        factor = GitHubFactor(session, OAuth2StateService(await session.connection()))
        oauth_account.provider = "github"
        mocker.patch.object(factor, "get_emails", return_value=[])

        with pytest.raises(GetEmailError):
            await get_verified_email(factor, oauth_account)

    @pytest.mark.parametrize("verified", [True, False])
    async def test_primary_email_verification(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        oauth_account: OAuth2Account,
        verified: bool,
    ) -> None:
        factor = GitHubFactor(session, OAuth2StateService(await session.connection()))
        oauth_account.provider = "github"
        mocker.patch.object(
            factor,
            "get_emails",
            return_value=[
                {
                    "email": "secondary@example.com",
                    "primary": False,
                    "verified": True,
                    "visibility": "private",
                },
                {
                    "email": "jane@example.com",
                    "primary": True,
                    "verified": verified,
                    "visibility": "private",
                },
            ],
        )

        if verified:
            assert await get_verified_email(factor, oauth_account) == "jane@example.com"
        else:
            with pytest.raises(UnverifiedEmailError):
                await get_verified_email(factor, oauth_account)
