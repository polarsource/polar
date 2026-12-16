from uuid import UUID

from polar.exceptions import PolarError
from polar.models import Organization
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession


class DeclarativeConfigManaged(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This organization manages its catalog as code. "
            "Change your config and run `polar config draft`.",
            403,
        )


async def assert_catalog_editable(
    session: AsyncReadSession, organization_id: UUID
) -> Organization:
    repository = OrganizationRepository.from_session(session)
    organization = await repository.get_by_id(
        organization_id, include_blocked=True, include_deleted=True
    )
    assert organization is not None
    if organization.is_config_as_code_enabled:
        raise DeclarativeConfigManaged()
    return organization
