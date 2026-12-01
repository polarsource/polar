from fastapi import Response

from polar.routing import APIRouter

from .schemas import UCP_VERSION, UCPBusinessProfile, UCPProfile, get_payment_handlers

router = APIRouter(prefix="/.well-known", tags=["well_known"], include_in_schema=False)


@router.get("/ucp", name="well_known.ucp", response_model=UCPProfile)
async def well_known_ucp(response: Response) -> UCPProfile:
    response.headers["Cache-Control"] = "public, max-age=3600"
    return UCPProfile(
        ucp=UCPBusinessProfile(
            version=UCP_VERSION, services={}, payment_handlers=get_payment_handlers()
        )
    )
