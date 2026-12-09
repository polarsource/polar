import time
from collections.abc import Sequence
from uuid import UUID

from pydantic import MISSING
from sqlalchemy.exc import IntegrityError

from polar.auth.models import AuthSubject
from polar.auth.scope import validate_scopes_within_caller
from polar.exceptions import PolarError
from polar.kit.pagination import PaginationParams, paginate
from polar.models import FederationPolicy, OAuth2Client, Organization, User
from polar.oauth2.constants import (
    FEDERATION_POLICY_CLIENT_ID_PREFIX,
    TOKEN_EXCHANGE_GRANT_TYPE,
)
from polar.oauth2.repository import OAuth2TokenRepository
from polar.postgres import AsyncReadSession, AsyncSession

from .repository import FederationPolicyRepository
from .schemas import FederationPolicyCreate, FederationPolicyUpdate


class FederationPolicyAlreadyExists(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This organization already has a federation policy "
            "for this issuer, audience and subject.",
            409,
        )


class FederationPolicyService:
    async def list(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        pagination: PaginationParams,
    ) -> tuple[Sequence[FederationPolicy], int]:
        repository = FederationPolicyRepository.from_session(session)
        statement = repository.get_statement_by_organization(organization.id).order_by(
            FederationPolicy.created_at.desc()
        )
        return await paginate(session, statement, pagination=pagination)

    async def get(
        self, session: AsyncReadSession, organization: Organization, id: UUID
    ) -> FederationPolicy | None:
        repository = FederationPolicyRepository.from_session(session)
        return await repository.get_by_organization_and_id(organization.id, id)

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        create_schema: FederationPolicyCreate,
    ) -> FederationPolicy:
        validate_scopes_within_caller(auth_subject.scopes, create_schema.scopes)
        scope = " ".join(sorted(set(create_schema.scopes)))
        repository = FederationPolicyRepository.from_session(session)
        id = FederationPolicy.generate_id()
        oauth2_client = OAuth2Client(
            client_id=f"{FEDERATION_POLICY_CLIENT_ID_PREFIX}{id}",
            client_id_issued_at=int(time.time()),
        )
        oauth2_client.set_client_metadata(
            {
                "client_name": "Federation Policy",
                "token_endpoint_auth_method": "none",
                "redirect_uris": [],
                "grant_types": [TOKEN_EXCHANGE_GRANT_TYPE],
                "response_types": [],
                "scope": scope,
            }
        )
        try:
            return await repository.create(
                FederationPolicy(
                    id=id,
                    issuer=create_schema.issuer,
                    audience=create_schema.audience,
                    subject=create_schema.subject,
                    scope=scope,
                    organization=organization,
                    oauth2_client=oauth2_client,
                ),
                flush=True,
            )
        # ix_federation_policies_organization_id_issuer_audience_subject
        except IntegrityError as e:
            raise FederationPolicyAlreadyExists() from e

    async def update(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        federation_policy: FederationPolicy,
        update_schema: FederationPolicyUpdate,
    ) -> FederationPolicy:
        update_dict = update_schema.model_dump(exclude={"scopes"})
        oauth2_client = federation_policy.oauth2_client
        if update_schema.scopes is not MISSING:
            validate_scopes_within_caller(auth_subject.scopes, update_schema.scopes)
            update_dict["scope"] = " ".join(sorted(set(update_schema.scopes)))
            oauth2_client.set_client_metadata(
                {**oauth2_client.client_metadata, "scope": update_dict["scope"]}
            )

        repository = FederationPolicyRepository.from_session(session)
        # Revoke the tokens issued so far: they were granted under the previous policy.
        oauth2_token_repository = OAuth2TokenRepository.from_session(session)
        await oauth2_token_repository.revoke_by_client(oauth2_client.client_id)
        try:
            return await repository.update(
                federation_policy, update_dict=update_dict, flush=True
            )
        # ix_federation_policies_organization_id_issuer_audience_subject
        except IntegrityError as e:
            raise FederationPolicyAlreadyExists() from e

    async def delete(
        self, session: AsyncSession, federation_policy: FederationPolicy
    ) -> None:
        # Delete the client too, so the tokens issued through it are rejected.
        federation_policy.oauth2_client.set_deleted_at()
        repository = FederationPolicyRepository.from_session(session)
        await repository.soft_delete(federation_policy)


federation_policy = FederationPolicyService()
