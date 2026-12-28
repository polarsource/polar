from fastapi import Depends
from reauth.integrations.sqlalchemy.oauth2_state import SQLAlchemyOAuth2StateService
from sqlalchemy.ext.asyncio import AsyncConnection

from polar.auth.repository import auth_table
from polar.config import settings
from polar.kit.auth_tokens import get_token_provider
from polar.models import OAuth2State
from polar.postgres import AsyncSession, get_db_session


class OAuth2StateService(SQLAlchemyOAuth2StateService):
    token_prefix = "polar_oauth2_v2_"

    def __init__(self, connection: AsyncConnection) -> None:
        super().__init__(
            connection,
            auth_table(OAuth2State),
            token_provider=get_token_provider(self.token_prefix),
            lifetime=settings.OAUTH2_SESSION_STATE_TTL,
        )


async def get_oauth2_state_service(
    session: AsyncSession = Depends(get_db_session),
) -> OAuth2StateService:
    return OAuth2StateService(await session.connection())
