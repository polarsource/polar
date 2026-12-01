import secrets
from uuid import UUID

from polar.auth.models import AuthSubject
from polar.auth.permission import OrganizationPermission
from polar.authz.service import assert_organization_permission
from polar.exceptions import PolarError, ResourceNotFound
from polar.models import Organization, User, VercelDrain
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession, AsyncSession

from .repository import VercelDrainRepository


class VercelDrainAlreadyExists(PolarError):
    def __init__(self) -> None:
        super().__init__("This organization already has a Vercel drain.", 409)


class VercelDrainService:
    async def get(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization],
        organization_id: UUID,
    ) -> VercelDrain | None:
        await self._get_organization(session, auth_subject, organization_id)
        repository = VercelDrainRepository.from_session(session)
        return await repository.get_by_organization_id(organization_id)

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization_id: UUID,
    ) -> tuple[VercelDrain, str]:
        organization = await self._get_organization(
            session, auth_subject, organization_id
        )
        repository = VercelDrainRepository.from_session(session)
        if await repository.get_by_organization_id(organization_id) is not None:
            raise VercelDrainAlreadyExists()

        id = VercelDrain.generate_id()
        secret = secrets.token_urlsafe(32)
        drain = await repository.create(
            VercelDrain(
                id=id,
                organization=organization,
                secret_encrypted=await VercelDrain.encrypt_secret(id, secret),
            ),
            flush=True,
        )
        return drain, secret

    async def delete(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization_id: UUID,
    ) -> None:
        drain = await self.get(session, auth_subject, organization_id)
        if drain is None:
            raise ResourceNotFound()
        repository = VercelDrainRepository.from_session(session)
        await repository.soft_delete(drain)

    async def _get_organization(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization],
        organization_id: UUID,
    ) -> Organization:
        await assert_organization_permission(
            session,
            auth_subject,
            organization_id,
            OrganizationPermission.organization_manage,
        )
        organization = await OrganizationRepository.from_session(session).get_by_id(
            organization_id
        )
        if organization is None or not organization.is_vercel_drain_enabled:
            raise ResourceNotFound()
        return organization


vercel_drain = VercelDrainService()
