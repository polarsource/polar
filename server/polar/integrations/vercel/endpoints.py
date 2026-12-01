from typing import Annotated

from fastapi import Depends, Query

from polar.exceptions import ResourceNotFound
from polar.models import VercelDrain
from polar.openapi import APITag
from polar.postgres import (
    AsyncReadSession,
    AsyncSession,
    get_db_read_session,
    get_db_session,
)
from polar.routing import APIRouter

from . import auth
from .schemas import VercelDrain as VercelDrainSchema
from .schemas import VercelDrainCreate, VercelDrainParams, VercelDrainWithSecret
from .service import VercelDrainAlreadyExists
from .service import vercel_drain as vercel_drain_service

router = APIRouter(
    prefix="/integrations/vercel", tags=["integrations_vercel", APITag.private]
)

DrainNotFound = {
    "description": (
        "The organization has no Vercel drain, or Vercel drains are not enabled for it."
    ),
    "model": ResourceNotFound.schema(),
}


@router.get("/drain", response_model=VercelDrainSchema, responses={404: DrainNotFound})
async def get_drain(
    filters: Annotated[VercelDrainParams, Query()],
    auth_subject: auth.VercelDrainRead,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> VercelDrain:
    drain = await vercel_drain_service.get(
        session, auth_subject, filters.organization_id
    )
    if drain is None:
        raise ResourceNotFound()
    return drain


@router.post(
    "/drain",
    response_model=VercelDrainWithSecret,
    status_code=201,
    responses={
        404: {
            "description": "Vercel drains are not enabled for the organization.",
            "model": ResourceNotFound.schema(),
        },
        409: {"model": VercelDrainAlreadyExists.schema()},
    },
)
async def create_drain(
    drain_create: VercelDrainCreate,
    auth_subject: auth.VercelDrainWrite,
    session: AsyncSession = Depends(get_db_session),
) -> VercelDrainWithSecret:
    drain, secret = await vercel_drain_service.create(
        session, auth_subject, drain_create.organization_id
    )
    return VercelDrainWithSecret.model_validate_overlay(drain, secret=secret)


@router.delete("/drain", status_code=204, responses={404: DrainNotFound})
async def delete_drain(
    filters: Annotated[VercelDrainParams, Query()],
    auth_subject: auth.VercelDrainWrite,
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await vercel_drain_service.delete(session, auth_subject, filters.organization_id)
