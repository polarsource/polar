import time
from datetime import datetime
from typing import cast
from uuid import UUID

import structlog

from polar.email.schemas import OAuth2LeakedTokenEmail, OAuth2LeakedTokenProps
from polar.email.sender import enqueue_email_template
from polar.enums import TokenType
from polar.kit.services import ResourceServiceReader
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import Agent, OAuth2Token, Organization, User
from polar.oauth2.repository import OAuth2TokenRepository, revoke_refresh_token_family
from polar.postgres import AsyncSession
from polar.user_organization.service import (
    user_organization as user_organization_service,
)

log: Logger = structlog.get_logger()


class OAuth2TokenService(ResourceServiceReader[OAuth2Token]):
    async def get_by_access_token(
        self, session: AsyncSession, access_token: str
    ) -> OAuth2Token | None:
        repository = OAuth2TokenRepository.from_session(session)
        token = await repository.get_by_access_token(access_token)

        if token is None:
            return None

        if token.client is None or token.client.is_deleted:
            return None

        if cast(bool, token.is_revoked()):
            return None

        if cast(bool, token.is_expired()):
            return None

        if not token.sub.can_authenticate:
            return None

        return token

    async def delete_expired(
        self, session: AsyncSession, cutoff: datetime | None = None
    ) -> int:
        """Delete a batch of expired tokens and return how many were deleted.

        Call it repeatedly until it returns 0 to delete all of them.
        """
        repository = OAuth2TokenRepository.from_session(session)
        return await repository.delete_expired(cutoff or utc_now())

    async def revoke_for_sso_enforcement(
        self, session: AsyncSession, organization_id: UUID
    ) -> None:
        """Revoke tokens scoped to an organization once it enforces SSO.

        Such tokens were scoped before enforcement (so through a non-SSO session);
        revoking forces the app to re-consent through SSO. Unrestricted tokens are
        handled at request time and are left untouched here.
        """
        repository = OAuth2TokenRepository.from_session(session)
        await repository.revoke_scoped_to_organization(organization_id)

    async def revoke_leaked(
        self,
        session: AsyncSession,
        token: str,
        token_type: TokenType,
        *,
        notifier: str,
        url: str | None = None,
    ) -> bool:
        repository = OAuth2TokenRepository.from_session(session)
        oauth2_token = await repository.get_by_leaked_token(token, token_type)

        if oauth2_token is None:
            return False

        if (
            token_type == TokenType.refresh_token
            and oauth2_token.refresh_token_family_id is not None
        ):
            revoked = await session.run_sync(
                revoke_refresh_token_family,
                oauth2_token.refresh_token_family_id,
                oauth2_token.client_id,
            )
            if not revoked:
                return True
        else:
            if cast(bool, oauth2_token.is_revoked()):
                return True

            now = int(time.time())
            oauth2_token.access_token_revoked_at = now  # pyright: ignore
            oauth2_token.refresh_token_revoked_at = now  # pyright: ignore
            session.add(oauth2_token)

        # Notify
        recipients: list[str]
        match oauth2_token.sub:
            case User() as user:
                recipients = [user.email]
            case Organization() as organization:
                members = await user_organization_service.list_by_org(
                    session, organization.id
                )
                recipients = [member.user.email for member in members]
            case Agent():
                recipients = []

        oauth2_client = oauth2_token.client

        for recipient in recipients:
            enqueue_email_template(
                OAuth2LeakedTokenEmail(
                    props=OAuth2LeakedTokenProps(
                        email=recipient,
                        client_name=cast(str, oauth2_client.client_name),
                        notifier=notifier,
                        url=url or "",
                    )
                ),
                to_email_addr=recipient,
                subject="Security Notice - Your Polar Access Token has been leaked",
            )

        log.info(
            "Revoke leaked access token and refresh token",
            id=oauth2_token.id,
            token_type=token_type,
            notifier=notifier,
            url=url,
        )

        return True


oauth2_token = OAuth2TokenService(OAuth2Token)
