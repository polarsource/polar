from fastapi import Depends
from reauth.factors.oauth2.google import GoogleOAuth2Factor as GoogleOAuth2FactorBase

from polar.config import settings
from polar.postgres import AsyncSession, get_db_session

from .factor import OAuth2FactorMixin
from .state import OAuth2StateService, get_oauth2_state_service


class GoogleFactor(OAuth2FactorMixin, GoogleOAuth2FactorBase):
    IDENTIFIER = "google"
    SCOPE = ["openid", "email", "profile"]

    def __init__(
        self, session: AsyncSession, state_service: OAuth2StateService
    ) -> None:
        self.session = session
        super().__init__(
            identifier=self.IDENTIFIER,
            state_service=state_service,
            client_id=settings.GOOGLE_CLIENT_ID,
            client_secret=settings.GOOGLE_CLIENT_SECRET,
        )


async def get_google_factor(
    session: AsyncSession = Depends(get_db_session),
    state_service: OAuth2StateService = Depends(get_oauth2_state_service),
) -> GoogleFactor:
    return GoogleFactor(session, state_service)
