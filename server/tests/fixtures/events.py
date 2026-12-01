from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from polar.authz.types import AccessibleOrganizationID
from polar.event.repository import EventRepository
from polar.models import Event
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from tests.fixtures.random_objects import METER_TEST_EVENT


async def get_all_by_name(session: AsyncSession, name: str) -> Sequence[Event]:
    repository = EventRepository.from_session(session)
    statement = repository.get_base_statement().where(Event.name == name)
    return await repository.get_all(statement)


async def get_all_by_organization(
    session: AsyncSession, organization_id: UUID
) -> Sequence[Event]:
    repository = EventRepository.from_session(session)
    statement = repository.get_statement_by_org_ids(
        {AccessibleOrganizationID(organization_id)}
    )
    return await repository.get_all(statement)


async def stage_event(
    session: AsyncSession,
    organization_id: UUID,
    at: datetime,
    metadata: dict[str, object],
    *,
    customer_id: UUID | None = None,
    external_customer_id: str | None = None,
) -> Event:
    data = {
        "organization_id": organization_id,
        "customer_id": customer_id,
        "external_customer_id": external_customer_id,
        "name": METER_TEST_EVENT,
        "source": EventSource.user,
        "timestamp": at,
        "user_metadata": metadata,
    }
    await EventRepository.from_session(session).insert_staged_batch([data])
    return Event(**data)
