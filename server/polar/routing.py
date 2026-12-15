from polar.auth.routing import AuthErrorsAPIRoute, DocumentedAuthSubjectAPIRoute
from polar.kit.routing import (
    IncludedInSchemaAPIRoute,
    PaginationAPIRoute,
    ToolAPIRoute,
    TransactionalAPIRoute,
    get_api_router_class,
)
from polar.kit.versioning import VersionedAPIRoute


class APIRoute(
    VersionedAPIRoute,
    TransactionalAPIRoute,
    IncludedInSchemaAPIRoute,
    ToolAPIRoute,
    DocumentedAuthSubjectAPIRoute,
    PaginationAPIRoute,
    AuthErrorsAPIRoute,
):
    pass


APIRouter = get_api_router_class(APIRoute)

__all__ = ["APIRouter"]
