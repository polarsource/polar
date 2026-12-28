import pytest
from pytest_mock import MockerFixture
from reauth.factors.oauth2.base import OAuth2Account

from polar.auth.exceptions import UnverifiedEmailError
from polar.auth.oauth2.apple import AppleFactor
from polar.auth.oauth2.factor import get_verified_email
from polar.auth.oauth2.state import OAuth2StateService
from polar.postgres import AsyncSession


@pytest.mark.anyio
class TestAppleGetEmail:
    @pytest.mark.parametrize("verified", [True, False, None])
    async def test_email_verification(
        self,
        session: AsyncSession,
        mocker: MockerFixture,
        oauth_account: OAuth2Account,
        verified: bool | None,
    ) -> None:
        factor = AppleFactor(session, OAuth2StateService(await session.connection()))
        oauth_account.provider = "apple"
        oauth_account.id_token = "id-token"
        mocker.patch.object(
            factor,
            "get_id_token_claims",
            return_value={
                "sub": oauth_account.account_id,
                "email": "jane@example.com",
                "email_verified": verified,
            },
        )

        if verified:
            assert await get_verified_email(factor, oauth_account) == "jane@example.com"
        else:
            with pytest.raises(UnverifiedEmailError):
                await get_verified_email(factor, oauth_account)
