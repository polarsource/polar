from fastapi import Request

from polar.exceptions import NotPermitted
from polar.kit.http import get_ip_address
from polar.openapi import APITag
from polar.routing import APIRouter

from .schemas import SalesContactCreate
from .service import contact as contact_service

router = APIRouter(prefix="/contact", tags=["contact", APITag.private])


@router.post(
    "/sales",
    status_code=202,
    response_model=None,
    responses={
        403: {
            "description": "Turnstile verification failed",
            "model": NotPermitted.schema(),
        },
    },
)
async def submit_sales(
    sales_contact_create: SalesContactCreate, request: Request
) -> None:
    await contact_service.submit_sales(sales_contact_create, get_ip_address(request))
