import typing
import uuid

import httpx
from reauth.factors.oauth2.base import OAuth2Account, OAuth2Exception, OAuth2Factor
from reauth.factors.oauth2.base import OAuth2Enrollment as OAuth2EnrollmentDataclass
from sqlalchemy import select, update

from polar.kit.http import TLS13_CONTEXT
from polar.models import OAuthAccount
from polar.models.user import OAuthPlatform
from polar.postgres import AsyncSession

from ..exceptions import GetEmailError, UnverifiedEmailError

_http_client = httpx.AsyncClient(verify=TLS13_CONTEXT)


async def get_verified_email(
    factor: OAuth2Factor[typing.Any],
    account: OAuth2Account | OAuth2EnrollmentDataclass,
) -> str:
    try:
        email = await factor.get_email(account)
    except (OAuth2Exception, KeyError) as e:
        raise GetEmailError() from e
    if email is None:
        raise GetEmailError()
    if email.verified is not True:
        raise UnverifiedEmailError()
    return email.email


class OAuth2FactorMixin(OAuth2Factor[typing.Any]):
    IDENTIFIER: typing.ClassVar[str]
    SCOPE: typing.ClassVar[list[str]]
    session: AsyncSession

    def _get_client(self) -> httpx.AsyncClient:
        return _http_client

    async def get_enrollment(
        self, identity_id: uuid.UUID
    ) -> OAuth2EnrollmentDataclass | None:
        statement = select(OAuthAccount).where(
            OAuthAccount.platform == self.IDENTIFIER,
            OAuthAccount.user_id == identity_id,
        )
        result = await self.session.execute(
            statement.with_for_update().execution_options(populate_existing=True)
        )
        enrollment_orm = result.scalar_one_or_none()
        if enrollment_orm is None:
            return None
        return await enrollment_orm.to_dataclass(self.SCOPE)

    async def insert(self, enrollment: OAuth2EnrollmentDataclass) -> uuid.UUID:
        profile = await self.get_profile(enrollment.access_token)
        email = await get_verified_email(self, enrollment)
        enrollment_orm = OAuthAccount(
            platform=OAuthPlatform(self.identifier),
            expires_at=enrollment.expires_at,
            refresh_token_expires_at=enrollment.refresh_token_expires_at,
            account_id=enrollment.account_id,
            account_email=email,
            account_username=profile.get("name"),
            user_id=enrollment.identity_id,
        )
        await enrollment_orm.set_tokens(
            access_token=enrollment.access_token,
            refresh_token=enrollment.refresh_token,
        )
        self.session.add(enrollment_orm)
        await self.session.flush()
        return enrollment_orm.id

    async def update(self, enrollment: OAuth2EnrollmentDataclass) -> None:
        assert enrollment.id is not None
        profile = await self.get_profile(enrollment.access_token)
        email = await get_verified_email(self, enrollment)
        statement = (
            update(OAuthAccount)
            .where(
                OAuthAccount.id == enrollment.id,
            )
            .values(
                access_token_encrypted=await OAuthAccount.encrypt_access_token(
                    enrollment.id, enrollment.access_token
                ),
                expires_at=enrollment.expires_at,
                refresh_token_encrypted=await OAuthAccount.encrypt_refresh_token(
                    enrollment.id, enrollment.refresh_token
                ),
                refresh_token_expires_at=enrollment.refresh_token_expires_at,
                account_email=email,
                account_username=profile.get("name"),
            )
        )
        await self.session.execute(statement)
        await self.session.flush()

    async def get_enrollment_by_provider_and_account(
        self, provider: str, account_id: str
    ) -> OAuth2EnrollmentDataclass | None:
        statement = select(OAuthAccount).where(
            OAuthAccount.platform == provider,
            OAuthAccount.account_id == account_id,
        )
        result = await self.session.execute(
            statement.with_for_update().execution_options(populate_existing=True)
        )
        enrollment_orm = result.scalar_one_or_none()
        if enrollment_orm is None:
            return None
        return await enrollment_orm.to_dataclass(self.SCOPE)
