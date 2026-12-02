import asyncio
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, Response
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient
from pytest_mock import MockerFixture
from starlette.types import Message

from polar.app import configure_cors, create_app
from polar.config import settings
from polar.kit import jwt
from polar.kit.signer import get_signer
from polar.kit.versioning import VERSION_HEADER
from polar.version import CURRENT_API_VERSION


def test_security_txt() -> None:
    client = TestClient(create_app(api_router=APIRouter()))

    response = client.get("/.well-known/security.txt")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    assert (
        response.content
        == (Path(__file__).resolve().parents[2] / "security.txt").read_bytes()
    )


class TestSigningKeysStartup:
    def test_requests_use_loaded_keys(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        app = create_app(api_router=APIRouter())
        key_id = settings.LOCAL_JWK_KID

        @app.get("/test-signing-keys")
        async def endpoint() -> str:
            token = await jwt.encode(
                data={"kid": get_signer().kid}, type="discord_oauth"
            )
            claims = await asyncio.to_thread(
                jwt.decode_sync, token=token, type="discord_oauth"
            )
            return str(claims["kid"])

        with TestClient(app) as client:
            monkeypatch.setattr(settings, "LOCAL_JWK_KID", "unconfigured")
            assert client.get("/test-signing-keys").json() == key_id
            assert (
                client.get("/.well-known/jwks.json").json()["keys"][0]["kid"] == key_id
            )

    @pytest.mark.anyio
    async def test_key_load_failure_fails_startup(
        self,
        mocker: MockerFixture,
    ) -> None:
        app = create_app(api_router=APIRouter())
        mocker.patch(
            "polar.middlewares.load_signing_keys",
            side_effect=RuntimeError("KMS unavailable"),
        )
        messages: list[Message] = []

        async def receive() -> Message:
            return {"type": "lifespan.startup"}

        async def send(message: Message) -> None:
            messages.append(message)

        with pytest.raises(RuntimeError, match="KMS unavailable"):
            await app({"type": "lifespan", "state": {}}, receive, send)

        assert [message["type"] for message in messages] == ["lifespan.startup.failed"]


def test_external_cors_allows_and_exposes_version_header() -> None:
    app = FastAPI()
    configure_cors(app)

    @app.get("/")
    async def endpoint(response: Response) -> None:
        response.headers[VERSION_HEADER] = "2026-04"

    client = TestClient(app)
    origin = "https://external.example.com"

    preflight_response = client.options(
        "/",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": VERSION_HEADER,
        },
    )
    assert preflight_response.status_code == 200
    assert (
        VERSION_HEADER.lower()
        in preflight_response.headers["Access-Control-Allow-Headers"].lower()
    )

    response = client.get("/", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["Access-Control-Expose-Headers"] == VERSION_HEADER


@pytest.mark.anyio
async def test_unsupported_polar_version_includes_cors_headers() -> None:
    app = create_app(api_router=APIRouter())
    origin = "https://external.example.com"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for polar_version in ("2025-01", "garbage"):
            response = await client.get(
                "/.well-known/jwks.json",
                headers={"Origin": origin, VERSION_HEADER: polar_version},
            )
            assert response.status_code == 404
            assert response.headers["access-control-allow-origin"] == "*"

        response = await client.get(
            "/.well-known/jwks.json",
            headers={"Origin": origin, VERSION_HEADER: str(CURRENT_API_VERSION)},
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "*"

        preflight = await client.options(
            "/.well-known/jwks.json",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": VERSION_HEADER,
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "*"


@pytest.mark.parametrize("backoffice_enabled", [True, False])
@pytest.mark.parametrize("backoffice_host", [None, "backoffice.example.com"])
def test_backoffice_enabled(
    monkeypatch: pytest.MonkeyPatch,
    backoffice_enabled: bool,
    backoffice_host: str | None,
) -> None:
    monkeypatch.setattr(settings, "BACKOFFICE_ENABLED", backoffice_enabled)
    monkeypatch.setattr(settings, "BACKOFFICE_HOST", backoffice_host)
    client = TestClient(
        create_app(api_router=APIRouter()), base_url="https://backoffice.example.com"
    )
    prefix = "/backoffice" if backoffice_host is None else ""

    response = client.get(f"{prefix}/static/logo.light.svg")

    assert response.status_code == (200 if backoffice_enabled else 404)


@pytest.mark.parametrize("backoffice_host", [None, "backoffice.example.com"])
def test_disabled_backoffice_routes(
    monkeypatch: pytest.MonkeyPatch, backoffice_host: str | None
) -> None:
    monkeypatch.setattr(settings, "BACKOFFICE_ENABLED", False)
    monkeypatch.setattr(settings, "BACKOFFICE_HOST", backoffice_host)
    client = TestClient(
        create_app(api_router=APIRouter()), base_url="https://api.example.com"
    )

    for host in ["api.example.com", "backoffice.example.com"]:
        for path in [
            "/backoffice/",
            "/backoffice/impersonation/end",
            "/impersonation/end",
        ]:
            response = client.get(path, headers={"Host": host})
            assert response.status_code == 404

    if backoffice_host is not None:
        assert (
            settings.generate_backoffice_url("/users")
            == "https://backoffice.example.com/users"
        )
