import typing
import uuid
from math import ceil

import structlog
from fastapi import Depends
from reauth.authentication_session import (
    AnyOf,
    AuthenticationSession,
    IfEnrolled,
    InvalidPolicyHistoryException,
    Policy,
    Sequence,
)
from reauth.factors.email_otp import EmailOTPEnrollment
from reauth.factors.totp import TOTPEnrollment as TOTPEnrollmentDataclass
from reauth.factors.totp import TOTPFactor as TOTPFactorBase
from reauth.integrations.sqlalchemy.backup_codes import (
    SQLAlchemyBackupCodesFactor as BackupCodesFactor,
)
from reauth.integrations.sqlalchemy.email_otp import SQLAlchemyEmailOTPFactor
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from polar.auth.repository import auth_table
from polar.config import settings
from polar.email.schemas import LoginCodeEmail, LoginCodeProps
from polar.email.sender import enqueue_email_template
from polar.kit.auth_tokens import get_verifier
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import AuthenticationSession as AuthenticationSessionModel
from polar.models import BackupCodesEnrollment, EmailOTP, TOTPEnrollment
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncSession, get_db_session
from polar.sso.repository import OrganizationSSOConnectionRepository
from polar.user.repository import UserRepository

from .oauth2.apple import AppleFactor, get_apple_factor
from .oauth2.github import GitHubFactor, get_github_factor
from .oauth2.google import GoogleFactor, get_google_factor
from .oauth2.state import OAuth2StateService, get_oauth2_state_service
from .repository import EmailOTPRepository
from .sso.factor import SSOFactorMixin, build_sso_factor

if typing.TYPE_CHECKING:
    from .schemas import EmailOTPRequest

log: Logger = structlog.get_logger()


class EmailOTPFactor(SQLAlchemyEmailOTPFactor):
    def __init__(self, session: AsyncSession, connection: AsyncConnection) -> None:
        self.session = session
        super().__init__(
            connection,
            auth_table(EmailOTP),
            authentication_session_table=auth_table(AuthenticationSessionModel),
            verifier=get_verifier("email_otp"),
            code_length=settings.EMAIL_OTP_CODE_LENGTH,
            lifetime=settings.EMAIL_OTP_TTL,
        )

    async def get_enrollment(self, identity_id: uuid.UUID) -> EmailOTPEnrollment | None:
        user_repository = UserRepository.from_session(self.session)
        user = await user_repository.get_by_id(identity_id, for_update=True)
        if user is None:
            return None
        return EmailOTPEnrollment(id=user.id, email=user.email, identity_id=identity_id)

    async def request(
        self, request: "EmailOTPRequest", authentication_session: AuthenticationSession
    ) -> None:
        user_repository = UserRepository.from_session(self.session)
        user = await user_repository.get_by_email(request.email)
        signup = user is None

        code, email_otp = await self.create(
            identity_id=user.id if user else None,
            email=request.email,
            authentication_session_id=authentication_session.id,
        )

        if (
            email_otp.email == settings.APP_REVIEW_EMAIL
            and settings.APP_REVIEW_OTP_CODE is not None
        ):
            log.info("App review login, hard-coding OTP code")
            code = settings.APP_REVIEW_OTP_CODE
            assert email_otp.id is not None
            await EmailOTPRepository.from_session(self.session).set_code_verifier(
                email_otp.id, await self.verifier.create(code)
            )

        delta = email_otp.expires_at - int(utc_now().timestamp())
        code_lifetime_minutes = ceil(delta / 60)

        domain = settings.frontend_hostname
        subject = "Sign up to Polar" if signup else "Sign in to Polar"
        enqueue_email_template(
            LoginCodeEmail(
                props=LoginCodeProps(
                    email=email_otp.email,
                    code=code,
                    code_lifetime_minutes=code_lifetime_minutes,
                    domain=domain,
                )
            ),
            to_email_addr=email_otp.email,
            subject=subject,
            unsuppress=True,
        )

        if settings.is_development():
            log.info(
                "\n"
                "╔══════════════════════════════════════════════════════════╗\n"
                "║                                                          ║\n"
                f"║                   🔑 LOGIN CODE: {code}                  ║\n"
                "║                                                          ║\n"
                "╚══════════════════════════════════════════════════════════╝"
            )


class TOTPFactor(TOTPFactorBase):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        super().__init__(algorithm="sha1")

    async def get_by_identity_id(
        self, identity_id: uuid.UUID
    ) -> TOTPEnrollmentDataclass | None:
        statement = (
            select(TOTPEnrollment)
            .where(TOTPEnrollment.identity_id == identity_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(statement)
        totp_orm = result.scalar_one_or_none()
        if totp_orm is None:
            return None
        return await totp_orm.to_dataclass()

    async def insert(self, totp: TOTPEnrollmentDataclass) -> uuid.UUID:
        id = TOTPEnrollment.generate_id()
        totp_orm = TOTPEnrollment(
            id=id,
            enabled=totp.enabled,
            secret_encrypted=await TOTPEnrollment.encrypt_secret(id, totp.secret),
            algorithm=totp.algorithm,
            code_length=totp.code_length,
            time_step=totp.time_step,
            last_verified_time_step=totp.last_verified_time_step,
            identity_id=totp.identity_id,
        )
        self.session.add(totp_orm)
        await self.session.flush()
        return totp_orm.id

    async def update(self, totp: TOTPEnrollmentDataclass) -> None:
        statement = (
            update(TOTPEnrollment)
            .where(TOTPEnrollment.id == totp.id)
            .values(
                enabled=totp.enabled,
                algorithm=totp.algorithm,
                code_length=totp.code_length,
                time_step=totp.time_step,
                last_verified_time_step=totp.last_verified_time_step,
            )
        )
        await self.session.execute(statement)
        await self.session.flush()

    async def delete(self, totp: TOTPEnrollmentDataclass) -> None:
        statement = delete(TOTPEnrollment).where(TOTPEnrollment.id == totp.id)
        await self.session.execute(statement)
        await self.session.flush()


async def get_email_otp_factor(
    session: AsyncSession = Depends(get_db_session),
) -> EmailOTPFactor:
    return EmailOTPFactor(session, await session.connection())


async def get_totp_factor(
    session: AsyncSession = Depends(get_db_session),
) -> TOTPFactor:
    return TOTPFactor(session)


async def get_backup_codes_factor(
    session: AsyncSession = Depends(get_db_session),
) -> BackupCodesFactor:
    return BackupCodesFactor(
        await session.connection(),
        auth_table(BackupCodesEnrollment),
        verifier=get_verifier("backup_codes"),
    )


def get_standard_policy(
    email_otp_factor: EmailOTPFactor = Depends(get_email_otp_factor),
    totp_factor: TOTPFactor = Depends(get_totp_factor),
    backup_codes_factor: BackupCodesFactor = Depends(get_backup_codes_factor),
    apple_factor: AppleFactor = Depends(get_apple_factor),
    github_factor: GitHubFactor = Depends(get_github_factor),
    google_factor: GoogleFactor = Depends(get_google_factor),
) -> Sequence:
    return Sequence(
        AnyOf(email_otp_factor, apple_factor, github_factor, google_factor),
        # Lock TOTP before backup codes, as in MFA reset and removal.
        IfEnrolled(AnyOf(totp_factor, backup_codes_factor)),
    )


class AuthenticationPolicy:
    def __init__(
        self,
        session: AsyncSession = Depends(get_db_session),
        standard: Sequence = Depends(get_standard_policy),
        state_service: OAuth2StateService = Depends(get_oauth2_state_service),
    ) -> None:
        self.session = session
        self.standard = standard
        self.state_service = state_service
        self.sso_factors: dict[str, SSOFactorMixin] = {}

    async def __call__(self, authentication_session: AuthenticationSession) -> Policy:
        self.sso_factors = {}
        organization_id = authentication_session.context.get("organization_id")
        if organization_id is None:
            return self.standard

        organization = await OrganizationRepository.from_session(
            self.session
        ).get_by_id(uuid.UUID(organization_id))
        if organization is None or organization.slug is None:
            raise InvalidPolicyHistoryException()

        if organization.is_sso_enabled:
            repository = OrganizationSSOConnectionRepository.from_session(self.session)
            for connection in await repository.get_enabled_by_organization(
                organization.id
            ):
                factor = await build_sso_factor(
                    connection,
                    organization_slug=organization.slug,
                    state_service=self.state_service,
                )
                self.sso_factors[factor.identifier] = factor

        if not organization.sso_enforced:
            return AnyOf(self.standard, *self.sso_factors.values())
        if not self.sso_factors:
            raise InvalidPolicyHistoryException()
        first, *others = self.sso_factors.values()
        return AnyOf(first, *others)
