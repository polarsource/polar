import contextlib
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any, Unpack, cast

import structlog
from githubkit.exception import (
    RateLimitExceeded,
    RequestError,
    RequestFailed,
    RequestTimeout,
)

from polar.auth.models import Agent, AuthSubject, is_user
from polar.integrations.github import client as github
from polar.integrations.github_repository_benefit.service import (
    GitHubRepositoryInstallationError,
    github_repository_benefit_user_service,
)
from polar.logging import Logger
from polar.models import Benefit, Customer, Member, Organization, Platform, User
from polar.models.benefit_grant import BenefitGrantScopeArgs
from polar.models.customer import CustomerOAuthPlatform

from ..base.service import (
    BenefitActionRequiredError,
    BenefitPropertiesValidationError,
    BenefitRetriableError,
    BenefitServiceProtocol,
)
from .properties import (
    BenefitGitHubRepositoryProperties,
    BenefitGrantGitHubRepositoryProperties,
)

if TYPE_CHECKING:
    from githubkit import AppInstallationAuthStrategy, GitHub
    from githubkit.versions.latest.models import RepositoryInvitation


log: Logger = structlog.get_logger()


class RepositoryNotAccessibleError(BenefitActionRequiredError):
    """The repository is gone, or the GitHub App isn't installed on it anymore."""


class BenefitGitHubRepositoryService(
    BenefitServiceProtocol[
        BenefitGitHubRepositoryProperties, BenefitGrantGitHubRepositoryProperties
    ]
):
    async def grant(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantGitHubRepositoryProperties,
        *,
        update: bool = False,
        attempt: int = 1,
        member: Member | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantGitHubRepositoryProperties:
        bound_logger = log.bind(
            benefit_id=str(benefit.id),
            user_id=str(customer.id),
        )
        bound_logger.debug("Grant benefit")

        properties = self._get_properties(benefit)
        repository_owner = properties["repository_owner"]
        repository_name = properties["repository_name"]
        permission = properties["permission"]

        async with self._get_github_app_client(
            repository_owner, repository_name
        ) as client:
            # If we already granted this benefit, make sure we revoke the previous config
            if update and grant_properties:
                bound_logger.debug("Grant benefit update")
                previous_repository_owner = grant_properties.get("repository_owner")
                previous_repository_name = grant_properties.get("repository_name")
                previous_permission = grant_properties.get("permission")
                granted_account_id = grant_properties.get("granted_account_id")
                # The repository, the permission or the account changed: revoke first
                if (
                    (
                        previous_repository_owner is not None
                        and repository_owner != previous_repository_owner
                    )
                    or (
                        previous_repository_name is not None
                        and repository_name != previous_repository_name
                    )
                    or (
                        previous_permission is not None
                        and permission != previous_permission
                    )
                    or (
                        granted_account_id is not None
                        and grant_properties.get("account_id") != granted_account_id
                    )
                ):
                    bound_logger.debug(
                        "Revoke before granting because repository, permission or account changed"
                    )
                    try:
                        await self.revoke(
                            benefit,
                            customer,
                            grant_properties,
                            attempt=attempt,
                            member=member,
                        )
                    except RepositoryNotAccessibleError:
                        # We can't act on the previous repository anymore:
                        # it shouldn't prevent access to the new one
                        bound_logger.warning(
                            "Previous repository not accessible, skipping revoke",
                            repository_owner=previous_repository_owner,
                            repository_name=previous_repository_name,
                        )

            if (account_id := grant_properties.get("account_id")) is None:
                raise BenefitActionRequiredError(
                    "The customer needs to connect their GitHub account"
                )

            # Check member's OAuth accounts first, fall back to customer
            oauth_account = None
            if member is not None:
                oauth_account = await member.get_oauth_account(
                    account_id, CustomerOAuthPlatform.github
                )
            if oauth_account is None:
                oauth_account = await customer.get_oauth_account(
                    account_id, CustomerOAuthPlatform.github
                )

            if oauth_account is None or oauth_account.account_username is None:
                raise BenefitActionRequiredError(
                    "The customer needs to connect their GitHub account"
                )

            try:
                # GitHub doesn't resend an expired invitation: delete it first
                if update:
                    invitation = await self._get_invitation(
                        client,
                        repository_owner=repository_owner,
                        repository_name=repository_name,
                        user_id=int(oauth_account.account_id),
                    )
                    if invitation is not None and invitation.expired:
                        bound_logger.info("Removing expired invitation")
                        await client.rest.repos.async_delete_invitation(
                            repository_owner, repository_name, invitation.id
                        )

                await client.rest.repos.async_add_collaborator(
                    owner=repository_owner,
                    repo=repository_name,
                    username=oauth_account.account_username,
                    data={"permission": permission},
                )
            except RateLimitExceeded as e:
                raise BenefitRetriableError(int(e.retry_after.total_seconds())) from e
            except RequestFailed as e:
                if e.response.is_client_error:
                    raise
                raise BenefitRetriableError() from e
            except (RequestTimeout, RequestError) as e:
                raise BenefitRetriableError() from e

            bound_logger.debug("Benefit granted")

            # Store repository, permission and account ID to compare on update
            return {
                **grant_properties,
                "repository_owner": repository_owner,
                "repository_name": repository_name,
                "permission": permission,
                "granted_account_id": account_id,
            }

    async def cycle(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantGitHubRepositoryProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
    ) -> BenefitGrantGitHubRepositoryProperties:
        return grant_properties

    async def revoke(
        self,
        benefit: Benefit,
        customer: Customer,
        grant_properties: BenefitGrantGitHubRepositoryProperties,
        *,
        attempt: int = 1,
        member: Member | None = None,
        **scope: Unpack[BenefitGrantScopeArgs],
    ) -> BenefitGrantGitHubRepositoryProperties:
        bound_logger = log.bind(
            benefit_id=str(benefit.id),
            customer_id=str(customer.id),
        )

        # The benefit may point to another repository since the grant
        properties = self._get_properties(benefit)
        repository_owner = grant_properties.get(
            "repository_owner", properties["repository_owner"]
        )
        repository_name = grant_properties.get(
            "repository_name", properties["repository_name"]
        )

        async with self._get_github_app_client(
            repository_owner, repository_name
        ) as client:
            if (account_id := grant_properties.get("granted_account_id")) is None:
                raise BenefitActionRequiredError(
                    "The benefit was never granted to the customer"
                )

            # Check member's OAuth accounts first, fall back to customer
            oauth_account = None
            if member is not None:
                oauth_account = await member.get_oauth_account(
                    account_id, CustomerOAuthPlatform.github
                )
            if oauth_account is None:
                oauth_account = await customer.get_oauth_account(
                    account_id, CustomerOAuthPlatform.github
                )

            if oauth_account is None or oauth_account.account_username is None:
                raise BenefitActionRequiredError(
                    "The customer needs to connect their GitHub account"
                )

            try:
                invitation = await self._get_invitation(
                    client,
                    repository_owner=repository_owner,
                    repository_name=repository_name,
                    user_id=int(oauth_account.account_id),
                )
            except RequestFailed as e:
                if e.response.status_code != 404:
                    raise
                raise RepositoryNotAccessibleError(
                    "The repository is not accessible anymore"
                ) from e

            if invitation is not None:
                bound_logger.debug("Invitation not yet accepted, removing it")
                revoke_request = client.rest.repos.async_delete_invitation(
                    repository_owner, repository_name, invitation.id
                )
            else:
                bound_logger.debug("Invitation not found, removing the user")
                revoke_request = client.rest.repos.async_remove_collaborator(
                    repository_owner, repository_name, oauth_account.account_username
                )

            # Unlike above, a 404 here may mean that the invitation was just accepted
            # or the user renamed: let it raise so we retry, instead of leaving access
            try:
                await revoke_request
            except RateLimitExceeded as e:
                raise BenefitRetriableError(int(e.retry_after.total_seconds())) from e
            except RequestFailed as e:
                if e.response.is_client_error:
                    raise
                raise BenefitRetriableError() from e
            except (RequestTimeout, RequestError) as e:
                raise BenefitRetriableError() from e

            bound_logger.debug("Benefit revoked")

            # Keep account_id in case we need to re-grant later
            return {
                "account_id": grant_properties.get("account_id"),
            }

    async def requires_update(
        self, benefit: Benefit, previous_properties: BenefitGitHubRepositoryProperties
    ) -> bool:
        new_properties = self._get_properties(benefit)
        return (
            new_properties["repository_owner"]
            != previous_properties["repository_owner"]
            or new_properties["repository_name"]
            != previous_properties["repository_name"]
            or new_properties["permission"] != previous_properties["permission"]
        )

    async def validate_properties(
        self,
        auth_subject: AuthSubject[Platform | User | Organization | Agent],
        organization: Organization,
        properties: dict[str, Any],
    ) -> BenefitGitHubRepositoryProperties:
        if not is_user(auth_subject):
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "invalid_auth_subject",
                        "msg": (
                            "This benefit needs a user's linked GitHub account; "
                            "create it with a user token."
                        ),
                        "loc": ("repository_owner",),
                        "input": properties["repository_owner"],
                    }
                ]
            )

        user = auth_subject.subject

        repository_owner = properties["repository_owner"]
        repository_name = properties["repository_name"]

        oauth = await github_repository_benefit_user_service.get_oauth_account(
            self.session, user
        )
        if not oauth:
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "invalid_user_auth",
                        "msg": "You have not authenticated with the github_repository_benefit app",
                        "loc": ("repository_owner",),
                        "input": repository_owner,  # ?
                    }
                ]
            )

        try:
            installation = await github_repository_benefit_user_service.get_repository_installation(
                owner=repository_owner, name=repository_name
            )
        except GitHubRepositoryInstallationError as e:
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "no_repository_installation_found",
                        "msg": "Could not find a installation for this repository.",
                        "loc": ("repository_name",),
                        "input": repository_name,
                    }
                ]
            ) from e

        client = github.get_client(access_token=await oauth.get_access_token())
        try:
            repository = await client.rest.repos.async_get(
                owner=repository_owner, repo=repository_name
            )
            permissions = repository.parsed_data.permissions
        except RateLimitExceeded:
            raise
        except RequestFailed as e:
            if e.response.status_code not in {403, 404}:
                raise
            permissions = None

        if not permissions or not permissions.admin:
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "no_repository_acccess",
                        "msg": "You need admin access to this repository.",
                        "loc": ("repository_name",),
                        "input": repository_name,
                    }
                ]
            )

        plan = await github_repository_benefit_user_service.get_billing_plan(
            self.redis, oauth, installation
        )
        if not plan or plan.is_personal:
            raise BenefitPropertiesValidationError(
                [
                    {
                        "type": "personal_organization_repository",
                        "msg": "For security reasons, "
                        "repositories on personal organizations are not supported.",
                        "loc": ("repository_name",),
                        "input": repository_name,
                    }
                ]
            )

        return cast(
            BenefitGitHubRepositoryProperties,
            {
                **properties,
            },
        )

    async def _get_invitation(
        self,
        client: "GitHub[Any]",
        *,
        repository_owner: str,
        repository_name: str,
        user_id: int,
    ) -> "RepositoryInvitation | None":
        async for invitation in client.paginate(
            client.rest.repos.async_list_invitations,
            owner=repository_owner,
            repo=repository_name,
        ):
            if invitation.invitee and invitation.invitee.id == user_id:
                return invitation

        return None

    @contextlib.asynccontextmanager
    async def _get_github_app_client(
        self, repository_owner: str, repository_name: str
    ) -> AsyncIterator["GitHub[AppInstallationAuthStrategy]"]:
        try:
            installation = await github_repository_benefit_user_service.get_repository_installation(
                owner=repository_owner, name=repository_name
            )
        except GitHubRepositoryInstallationError as e:
            cause = e.__cause__
            error_class = (
                RepositoryNotAccessibleError
                if isinstance(cause, RequestFailed)
                and cause.response.status_code == 404
                else BenefitActionRequiredError
            )
            raise error_class(
                "The benefit has no longer access to the repository. "
                "Please check that the GitHub App is still installed on the repository."
            ) from e
        async with github.get_app_installation_client(installation.id) as client:
            yield client
