import asyncio
import collections.abc
import json
import urllib.parse
from unittest.mock import ANY, Mock

import boto3
import httpx2
import pytest
from botocore.stub import Stubber

from polar import PolarError
from polar.auth import IdentityTokenProvider, WorkloadIdentity
from polar.auth.providers import AWS, GCP, GitHubActions, Vercel
from polar.{{ ir.versions[0] | format_version }} import Polar, PolarAsync


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> collections.abc.Iterator[AWS]:
    sts = boto3.client(
        "sts",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    monkeypatch.setattr(boto3, "client", lambda service: sts)
    with Stubber(sts) as stub:
        stub.add_response(
            "get_web_identity_token",
            {"WebIdentityToken": "id-token"},
            {"Audience": ["https://sandbox-api.polar.sh"], "SigningAlgorithm": "RS256"},
        )
        yield AWS()
        stub.assert_no_pending_responses()


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> GitHubActions:
    monkeypatch.setenv(
        "ACTIONS_ID_TOKEN_REQUEST_URL", "https://actions.test/token?api-version=2"
    )
    monkeypatch.setenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "job-token")
    return GitHubActions()


@pytest.fixture
def gcp(monkeypatch: pytest.MonkeyPatch) -> collections.abc.Iterator[GCP]:
    fetch = Mock(return_value="id-token")
    monkeypatch.setattr("google.oauth2.id_token.fetch_id_token", fetch)
    yield GCP()
    fetch.assert_called_once_with(ANY, "https://sandbox-api.polar.sh")


@pytest.fixture
def vercel(monkeypatch: pytest.MonkeyPatch) -> Vercel:
    monkeypatch.setattr("vercel.oidc.get_vercel_oidc_token", lambda: "runtime-token")
    return Vercel()


@pytest.fixture(params=["aws", "github", "gcp", "vercel"])
def provider(request: pytest.FixtureRequest) -> IdentityTokenProvider[str]:
    return request.getfixturevalue(request.param)


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[httpx2.Request]:
    sent: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "actions.test":
            assert request.method == "GET"
            assert request.headers["authorization"] == "Bearer job-token"
            assert request.url.params["api-version"] == "2"
            assert request.url.params["audience"] == "https://sandbox-api.polar.sh"
            return httpx2.Response(200, json={"value": "id-token"})
        if request.url.host == "oidc.vercel.com":
            assert request.method == "POST"
            assert request.url.path == "/~token"
            data = json.loads(request.content)
            assert data["token"] == "runtime-token"
            assert data["aud"] == "https://sandbox-api.polar.sh"
            assert data["jti"]
            return httpx2.Response(200, json={"token": "id-token"})
        sent.append(request)
        if request.url.path == "/v1/oauth2/token":
            assert "authorization" not in request.headers
            assert "polar-organization" not in request.headers
            return httpx2.Response(
                200, json={"access_token": "polar-token", "expires_in": 3600}
            )
        return httpx2.Response(
            200, json={"items": [], "pagination": {"total_count": 0, "max_page": 1}}
        )

    for client in (httpx2.Client, httpx2.AsyncClient):
        monkeypatch.setattr(
            client,
            "_transport_for_url",
            lambda self, url: httpx2.MockTransport(respond),
        )
    return sent


def test_sync(
    provider: IdentityTokenProvider[str], requests: list[httpx2.Request]
) -> None:
    identity = WorkloadIdentity(
        organization_id="org", provider=provider, scopes=["products:read"]
    )
    with Polar(identity, environment="sandbox") as polar:
        polar.products.list(request_access_token="override")
        assert len(requests) == 1
        assert requests[0].headers["authorization"] == "Bearer override"
        polar.products.list()
        polar.products.list()
    _, exchange, first, second = requests
    assert str(exchange.url) == "https://sandbox-api.polar.sh/v1/oauth2/token"
    assert urllib.parse.parse_qs(exchange.content.decode()) == {
        "grant_type": ["urn:ietf:params:oauth:grant-type:token-exchange"],
        "subject_token_type": ["urn:ietf:params:oauth:token-type:id_token"],
        "subject_token": ["id-token"],
        "resource": ["https://sandbox-api.polar.sh/v1/organizations/org"],
        "scope": ["products:read"],
    }
    assert (
        first.headers["authorization"]
        == second.headers["authorization"]
        == "Bearer polar-token"
    )


@pytest.mark.anyio
async def test_async(
    provider: IdentityTokenProvider[str], requests: list[httpx2.Request]
) -> None:
    identity = WorkloadIdentity(platform_id="platform", provider=provider)
    async with PolarAsync(
        identity, environment="sandbox", organization_id="org"
    ) as polar:
        await asyncio.gather(polar.products.list(), polar.products.list())
    exchange, first, second = requests
    assert urllib.parse.parse_qs(exchange.content.decode())["resource"] == [
        "https://sandbox-api.polar.sh/v1/platforms/platform"
    ]
    assert first.headers["polar-organization"] == "org"
    assert (
        first.headers["authorization"]
        == second.headers["authorization"]
        == "Bearer polar-token"
    )


@pytest.mark.anyio
async def test_async_provider_and_refresh(
    monkeypatch: pytest.MonkeyPatch, requests: list[httpx2.Request]
) -> None:
    clock = Mock()
    monkeypatch.setattr("polar.auth.time", clock)
    clock.monotonic.return_value = 100
    audiences = []

    async def provider(audience: str) -> str:
        audiences.append(audience)
        return f"id-{len(audiences)}"

    identity = WorkloadIdentity(
        platform_id="platform",
        organization_external_id="external",
        provider=provider,
        audience="custom",
    )
    async with PolarAsync(identity) as polar:
        await polar.products.list()
        clock.monotonic.return_value += 3540
        await polar.products.list()
    assert audiences == ["custom", "custom"]
    assert urllib.parse.parse_qs(requests[0].content.decode())["resource"] == [
        "https://api.polar.sh/v1/platforms/platform/organizations/external/external"
    ]
    assert urllib.parse.parse_qs(requests[2].content.decode())["subject_token"] == [
        "id-2"
    ]


def test_github_missing_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="id-token: write"):
        GitHubActions()("https://api.polar.sh")


def test_exchange_error(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = httpx2.MockTransport(lambda request: httpx2.Response(400))
    monkeypatch.setattr(
        httpx2.Client, "_transport_for_url", lambda self, url: transport
    )
    with (
        Polar(
            WorkloadIdentity(organization_id="org", provider=lambda audience: "id")
        ) as polar,
        pytest.raises(PolarError, match="400"),
    ):
        polar.products.list()


def test_exclusive_targets() -> None:
    with pytest.raises(ValueError):
        WorkloadIdentity(provider=AWS(), organization_id="org", platform_id="platform")
    with pytest.raises(ValueError):
        WorkloadIdentity(provider=AWS(), organization_external_id="external")
    with pytest.raises(ValueError):
        WorkloadIdentity(
            provider=AWS(), organization_id="org", organization_external_id="external"
        )
    with pytest.raises(ValueError):
        WorkloadIdentity(
            provider=AWS(), platform_id="platform", organization_external_id=""
        )
