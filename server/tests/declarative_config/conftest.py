import pytest

from polar.auth.models import AuthSubject
from polar.catalog.publish import catalog_publish as catalog_publish_service
from polar.declarative_config.schemas import (
    Config,
    ConfigApplyResult,
    ConfigCatalog,
)
from polar.declarative_config.service import (
    declarative_config as declarative_config_service,
)
from polar.models import Agent, Catalog, Organization, Platform, User
from polar.postgres import AsyncSession
from polar.redis import Redis
from tests.fixtures.database import SaveFixture


async def apply_and_publish(
    session: AsyncSession,
    redis: Redis,
    auth_subject: AuthSubject[Platform | User | Organization | Agent],
    config: Config,
) -> ConfigApplyResult:
    result = await declarative_config_service.apply(
        session, redis, auth_subject, config
    )
    if result.catalog is not None:
        draft = await session.get_one(Catalog, result.catalog.after.id)
        organization = await session.get_one(Organization, draft.organization_id)
        published = await catalog_publish_service.publish_draft(
            session, auth_subject, organization, draft
        )
        result.catalog.after = ConfigCatalog.model_validate(published)
    return result


@pytest.fixture
async def meter_cycling_enabled(
    save_fixture: SaveFixture, organization: Organization
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "meter_cycling_enabled": True,
    }
    await save_fixture(organization)
