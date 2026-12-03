from pathlib import Path
from typing import Any

from fastapi import Depends, Request
from fastapi.responses import FileResponse

from polar.kit.signer import get_published_signers
from polar.routing import APIRouter

from ..authorization_server import AuthorizationServer
from ..dependencies import get_authorization_server
from ..metadata import get_protected_resource_metadata, get_server_metadata

router = APIRouter(prefix="/.well-known", tags=["well_known"], include_in_schema=False)
SECURITY_TXT_PATH = Path(__file__).resolve().parents[4] / "security.txt"


@router.get("/security.txt", name="well_known.security_txt")
async def well_known_security_txt() -> FileResponse:
    return FileResponse(SECURITY_TXT_PATH, media_type="text/plain")


@router.get("/jwks.json", name="well_known.jwks")
async def well_known_jwks() -> dict[str, Any]:
    return {"keys": [signer.public_jwk() for signer in get_published_signers()]}


@router.get("/oauth-authorization-server", name="well_known.oauth_authorization_server")
@router.get("/openid-configuration", name="well_known.openid_configuration")
async def well_known_openid_configuration(
    request: Request,
    authorization_server: AuthorizationServer = Depends(get_authorization_server),
) -> dict[str, Any]:
    def _url_for(name: str) -> str:
        return str(request.url_for(name))

    metadata = get_server_metadata(authorization_server, _url_for)
    return metadata.model_dump(exclude_unset=True)


@router.get(
    "/oauth-protected-resource",
    name="well_known.oauth_protected_resource",
)
async def well_known_oauth_protected_resource() -> dict[str, Any]:
    return get_protected_resource_metadata().model_dump()
