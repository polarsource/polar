import typing
import uuid
from math import ceil

from fastapi import Depends
from reauth.authentication_session import AuthenticationSession
from reauth.factors import FactorBase
from reauth.factors.email_otp import EmailOTPEnrollment
from reauth.integrations.sqlalchemy.email_otp import SQLAlchemyEmailOTPFactor
from sqlalchemy.ext.asyncio import AsyncConnection

from polar.auth.repository import auth_table
from polar.config import settings
from polar.kit.auth_tokens import get_verifier
from polar.kit.utils import utc_now
from polar.member.repository import MemberRepository
from polar.models import (
    CustomerSessionAuthenticationSession as AuthenticationSessionModel,
)
from polar.models import CustomerSessionEmailOTP
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession, get_db_session

from ..service.customer_session import OrganizationDoesNotExist
from ..service.customer_session import customer_session as customer_session_service


class CustomerSessionEmailOTPFactor(SQLAlchemyEmailOTPFactor):
    def __init__(self, session: AsyncSession, connection: AsyncConnection) -> None:
        self.session = session
        super().__init__(
            connection,
            auth_table(CustomerSessionEmailOTP),
            authentication_session_table=auth_table(AuthenticationSessionModel),
            verifier=get_verifier("customer_email_otp"),
            code_length=settings.CUSTOMER_SESSION_CODE_LENGTH,
            lifetime=settings.CUSTOMER_SESSION_CODE_TTL,
        )

    async def get_enrollment(self, identity_id: uuid.UUID) -> EmailOTPEnrollment | None:
        member_repository = MemberRepository.from_session(self.session)
        member = await member_repository.get_by_id(identity_id, for_update=True)
        if member is None:
            return None
        return EmailOTPEnrollment(
            id=member.id, email=member.email, identity_id=identity_id
        )

    async def request(
        self,
        email: str,
        customer_id: uuid.UUID | None,
        authentication_session: AuthenticationSession,
    ) -> None:
        assert authentication_session.context is not None
        organization_id = uuid.UUID(authentication_session.context["organization_id"])
        organization_repository = OrganizationRepository.from_session(self.session)
        organization = await organization_repository.get_by_id(organization_id)
        if organization is None:
            raise OrganizationDoesNotExist(organization_id)

        member = await customer_session_service.get_member(
            self.session, email, organization, customer_id
        )
        code, email_otp = await self.create(
            email=member.email,
            authentication_session_id=authentication_session.id,
            identity_id=member.id,
        )

        delta = email_otp.expires_at - int(utc_now().timestamp())
        customer_session_service.send_code(
            organization, email_otp.email, code, ceil(delta / 60)
        )


async def get_email_otp_factor(
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSessionEmailOTPFactor:
    return CustomerSessionEmailOTPFactor(session, await session.connection())


async def get_factors(
    email_otp_factor: CustomerSessionEmailOTPFactor = Depends(get_email_otp_factor),
) -> set[FactorBase[typing.Any]]:
    return {email_otp_factor}
