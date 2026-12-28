from typing import TYPE_CHECKING

import logfire
import structlog
from githubkit.exception import GitHubException, RequestFailed
from httpx_oauth.oauth2 import OAuth2Token, RefreshTokenError
from sqlalchemy.exc import IntegrityError

import polar.integrations.github.client as github
from polar.config import settings
from polar.exceptions import PolarError, ResourceAlreadyExists
from polar.integrations.github.oauth import GitHubOAuth2TLS13
from polar.integrations.github.service.user import github_user as github_user_service
from polar.integrations.github_repository_benefit.schemas import (
    GitHubInvitesBenefitOrganization,
    GitHubInvitesBenefitRepository,
)
from polar.logging import Logger
from polar.models import OAuthAccount, User
from polar.models.user import OAuthPlatform
from polar.postgres import AsyncSession
from polar.redis import Redis

from .types import SimpleUser

if TYPE_CHECKING:
    from . import types

log: Logger = structlog.get_logger()

github_oauth_client = GitHubOAuth2TLS13(
    settings.GITHUB_REPOSITORY_BENEFITS_CLIENT_ID,
    settings.GITHUB_REPOSITORY_BENEFITS_CLIENT_SECRET,
)


class GitHubError(PolarError): ...


class GitHubRepositoryBenefitAccountNotConnected(GitHubError):
    def __init__(self, user: User) -> None:
        self.user = user
        message = "You don't have a GitHubRepositoryBenefit account connected."
        super().__init__(message, 401)


class GitHubRepositoryBenefitExpiredAccessToken(GitHubError):
    def __init__(self, user: User) -> None:
        self.user = user
        message = "The access token is expired and no refresh token is available."
        super().__init__(message, 401)


class GitHubRepositoryRefreshTokenError(GitHubError):
    def __init__(self) -> None:
        message = (
            "An error occurred while refreshing the access token. "
            "Please reconnect your account."
        )
        super().__init__(message, 401)


class GitHubRepositoryBenefitInvalidAccessToken(GitHubError):
    def __init__(self) -> None:
        message = (
            "Your GitHub access token is no longer valid. "
            "Please reconnect your account."
        )
        super().__init__(message, 401)


class GitHubRepositoryBenefitNoAccess(GitHubError):
    def __init__(self) -> None:
        message = (
            "The user does not have access to this resource, or it's not bee installed"
        )
        super().__init__(message, 401)


class GitHubRepositoryInstallationError(GitHubError):
    def __init__(self) -> None:
        message = (
            "An error occurred while accessing the GitHub repository installation."
        )
        super().__init__(message, 401)


class GitHubRepositoryBenefitUserService:
    async def create_oauth_account(
        self, session: AsyncSession, user: User, oauth2_token_data: OAuth2Token
    ) -> OAuthAccount:
        access_token = oauth2_token_data["access_token"]

        client = github.get_client(access_token=access_token)
        user_data = await client.rest.users.async_get_authenticated()
        github.ensure_expected_response(user_data)

        account_id = user_data.parsed_data.id
        account_username = user_data.parsed_data.login

        (
            account_email,
            email_is_verified,
        ) = await github_user_service.fetch_authenticated_user_primary_email(
            client=client
        )

        oauth_account = OAuthAccount(
            platform=OAuthPlatform.github_repository_benefit,
            expires_at=oauth2_token_data["expires_at"],
            account_id=str(account_id),
            account_email=account_email,
            account_username=account_username,
            user=user,
        )
        await oauth_account.set_tokens(
            access_token=access_token,
            refresh_token=oauth2_token_data["refresh_token"],
        )

        try:
            async with session.begin_nested():
                session.add(oauth_account)
            await session.flush()
        except IntegrityError as e:
            raise ResourceAlreadyExists() from e

        await self._delete_other_oauth_accounts(session, user, oauth_account)

        return oauth_account

    async def update_oauth_account(
        self, session: AsyncSession, user: User, oauth2_token_data: OAuth2Token
    ) -> OAuthAccount:
        access_token = oauth2_token_data["access_token"]

        client = github.get_client(access_token=access_token)
        user_data = await client.rest.users.async_get_authenticated()
        github.ensure_expected_response(user_data)

        account_id = str(user_data.parsed_data.id)
        await session.refresh(user, {"oauth_accounts"})
        account = next(
            (
                oauth_account
                for oauth_account in user.oauth_accounts
                if oauth_account.platform == OAuthPlatform.github_repository_benefit
                and oauth_account.account_id == account_id
            ),
            None,
        )
        if account is None:
            raise GitHubRepositoryBenefitAccountNotConnected(user)

        (
            account_email,
            _,
        ) = await github_user_service.fetch_authenticated_user_primary_email(
            client=client
        )

        await account.set_tokens(
            access_token=access_token,
            refresh_token=oauth2_token_data["refresh_token"],
        )
        account.expires_at = oauth2_token_data["expires_at"]
        account.account_email = account_email
        account.account_username = user_data.parsed_data.login

        session.add(account)
        await self._delete_other_oauth_accounts(session, user, account)

        return account

    async def _delete_other_oauth_accounts(
        self, session: AsyncSession, user: User, current_account: OAuthAccount
    ) -> None:
        for account in user.oauth_accounts:
            if (
                account.platform == OAuthPlatform.github_repository_benefit
                and account.id != current_account.id
            ):
                await session.delete(account)

        await session.flush()
        await session.refresh(user, {"oauth_accounts"})

    async def get_oauth_account(
        self, session: AsyncSession, user: User
    ) -> OAuthAccount:
        account = user.get_oauth_account(OAuthPlatform.github_repository_benefit)
        if account is None:
            raise GitHubRepositoryBenefitAccountNotConnected(user)

        if account.is_access_token_expired():
            refresh_token = await account.get_refresh_token()
            if refresh_token is None:
                raise GitHubRepositoryBenefitExpiredAccessToken(user)

            try:
                refreshed_token_data = await github_oauth_client.refresh_token(
                    refresh_token
                )
            except RefreshTokenError as e:
                raise GitHubRepositoryRefreshTokenError() from e

            await account.set_tokens(
                access_token=refreshed_token_data["access_token"],
                refresh_token=refreshed_token_data["refresh_token"],
            )
            account.expires_at = refreshed_token_data["expires_at"]
            session.add(account)
            await session.flush()

            log.info(
                "github.auth.refresh.succeeded",
                user_id=account.user_id,
                platform=account.platform,
            )

        return account

    async def list_user_installations(
        self, oauth: OAuthAccount
    ) -> list["types.Installation"]:
        client = github.get_client(access_token=await oauth.get_access_token())

        def map_installations_func(
            r: github.Response["types.UserInstallationsGetResponse200"],
        ) -> list["types.Installation"]:
            return r.parsed_data.installations

        installations: list[types.Installation] = []
        try:
            async for install in client.paginate(
                client.rest.apps.async_list_installations_for_authenticated_user,
                map_func=map_installations_func,
            ):
                installations.append(install)
        except RequestFailed as e:
            logfire.error(
                "github_repository_benefit.list_installations.unauthorized",
                oauth_account_id=str(oauth.id),
                user_id=str(oauth.user_id),
                account_id=oauth.account_id,
                token_expires_at=str(oauth.expires_at),
                response_status=e.response.status_code,
                error_type=type(e).__name__,
            )
            if e.response.status_code == 401:
                raise GitHubRepositoryBenefitInvalidAccessToken() from e
            raise

        return installations

    async def list_orgs_with_billing_plans(
        self,
        redis: Redis,
        oauth: OAuthAccount,
        installations: list["types.Installation"],
    ) -> list[GitHubInvitesBenefitOrganization]:
        res: list[GitHubInvitesBenefitOrganization] = []

        for i in installations:
            if b := await self.get_billing_plan(redis, oauth, i):
                res.append(b)

        return res

    async def get_billing_plan(
        self, redis: Redis, oauth: OAuthAccount, installation: "types.Installation"
    ) -> GitHubInvitesBenefitOrganization | None:
        if installation.account is None:
            return None
        if not isinstance(installation.account, SimpleUser):
            return None

        plan: (
            types.PublicUserPropPlan
            | types.PrivateUserPropPlan
            | types.OrganizationFullPropPlan
            | None
        ) = None

        if installation.target_type == "User":
            user_client = github.get_client(access_token=await oauth.get_access_token())
            user_response = await user_client.rest.users.async_get_authenticated()
            if user_response.parsed_data and user_response.parsed_data.plan:
                plan = user_response.parsed_data.plan

        elif installation.target_type == "Organization":
            try:
                org_client = github.get_app_installation_client(installation.id)
                org_response = await org_client.rest.orgs.async_get(
                    installation.account.login
                )
                if (
                    org_response
                    and org_response.parsed_data
                    and org_response.parsed_data.plan
                ):
                    plan = org_response.parsed_data.plan
            except GitHubException as e:
                log.exception(
                    "failed to get github org plan",
                    installation_id=installation.id,
                    organization=installation.account.login,
                    error_type=type(e).__name__,
                    error_message=str(e),
                )
            except Exception as e:
                log.exception(
                    "unexpected error getting github org plan",
                    installation_id=installation.id,
                    organization=installation.account.login,
                    error_type=type(e).__name__,
                    error_message=str(e),
                )

        plan_name = plan.name if plan else ""

        return GitHubInvitesBenefitOrganization(
            name=installation.account.login,
            is_personal=installation.target_type == "User",
            plan_name=plan_name,
            is_free=plan_name.lower() == "free",
        )

    async def list_repositories(
        self,
        oauth: OAuthAccount,
        installations: list["types.Installation"],
    ) -> list[GitHubInvitesBenefitRepository]:
        client = github.get_client(access_token=await oauth.get_access_token())

        """
        Load user accessible installations from GitHub API
        Finds the union between app installations and the users user-to-server token.
        """

        res: list[GitHubInvitesBenefitRepository] = []

        def map_repos_func(
            r: github.Response[
                "types.UserInstallationsInstallationIdRepositoriesGetResponse200"
            ],
        ) -> list[
            "types.UserInstallationsInstallationIdRepositoriesGetResponse200PropRepositoriesItems"
        ]:
            return r.parsed_data.repositories

        # get repos
        for install in installations:
            if install.account is None:
                continue
            if not isinstance(install.account, SimpleUser):
                continue

            try:
                async for repo in client.paginate(
                    client.rest.apps.async_list_installation_repos_for_authenticated_user,
                    map_func=map_repos_func,
                    installation_id=install.id,
                ):
                    res.append(
                        GitHubInvitesBenefitRepository(
                            repository_owner=install.account.login,
                            repository_name=repo.name,
                        )
                    )
            except RequestFailed as e:
                if e.response.status_code == 401:
                    logfire.error(
                        "github_repository_benefit.list_repos.unauthorized",
                        oauth_account_id=str(oauth.id),
                        user_id=str(oauth.user_id),
                        account_id=oauth.account_id,
                        installation_id=install.id,
                        installation_owner_id=install.account.id,
                        token_expires_at=str(oauth.expires_at),
                        response_status=e.response.status_code,
                        error_type=type(e).__name__,
                    )
                    raise GitHubRepositoryBenefitInvalidAccessToken() from e

        return res

    async def get_repository_installation(
        self, *, owner: str, name: str
    ) -> "types.Installation":
        with github.get_app_client() as app_client:
            try:
                repo_install = await app_client.rest.apps.async_get_repo_installation(
                    owner, name
                )
                return repo_install.parsed_data
            except RequestFailed as e:
                raise GitHubRepositoryInstallationError() from e


github_repository_benefit_user_service = GitHubRepositoryBenefitUserService()
