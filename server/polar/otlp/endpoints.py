from fastapi import Depends, Request, Response

from polar.openapi import APITag
from polar.postgres import AsyncSession, get_db_session
from polar.redis import Redis, get_redis
from polar.routing import APIRouter

from . import auth
from .service import otlp as otlp_service

router = APIRouter(prefix="/otlp/v1", tags=["otlp", APITag.private])


@router.post("/traces", include_in_schema=False)
async def export_traces(
    request: Request,
    auth_subject: auth.OTLPWrite,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    encoding = await otlp_service.ingest_traces(
        session,
        redis,
        auth_subject,
        body=await request.body(),
        content_type=request.headers.get("content-type"),
        content_encoding=request.headers.get("content-encoding"),
    )
    return Response(content=encoding.empty_response, media_type=encoding)
