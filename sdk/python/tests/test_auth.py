import asyncio
import base64
import collections.abc
import hmac
import json
import pathlib
import subprocess
import typing
import urllib.parse
from unittest.mock import ANY, Mock

import boto3
import httpx2
import pytest
from botocore.stub import Stubber

from polar import PolarError
from polar.auth import IdentityTokenProvider, WorkloadIdentity
from polar.auth.providers import AWS, GCP, GitHubActions, PolarCLI, Vercel
from polar.v2026_04 import Polar, PolarAsync


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> collections.abc.Iterator[AWS]:
    sts = boto3.client(
        "sts",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    session = Mock(region_name=None)
    session.client.return_value = sts
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", session)
    monkeypatch.delenv("AWS_REGION", raising=False)
    with Stubber(sts) as stub:
        stub.add_response(
            "get_web_identity_token",
            {"WebIdentityToken": "id-token"},
            {"Audience": ["https://sandbox-api.polar.sh"], "SigningAlgorithm": "RS256"},
        )
        yield AWS()
        session.client.assert_called_once_with("sts", region_name="us-east-1")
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
        if request.url.path == "/v1/events/ingest":
            return httpx2.Response(202)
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
    async with (
        PolarAsync(identity, environment="sandbox", organization_id="org") as polar,
        PolarAsync(
            identity, environment="sandbox", organization_external_id="acme"
        ) as acme,
    ):
        await asyncio.gather(polar.products.list(), acme.products.list())
        await acme.track(name="usage", external_customer_id="alice")
    exchange, first, second, delivery = requests
    assert urllib.parse.parse_qs(exchange.content.decode())["resource"] == [
        "https://sandbox-api.polar.sh/v1/platforms/platform"
    ]
    assert {
        first.headers["polar-organization"],
        second.headers["polar-organization"],
    } == {"org", "external/acme"}
    assert delivery.headers["polar-organization"] == "external/acme"
    assert (
        first.headers["authorization"]
        == second.headers["authorization"]
        == delivery.headers["authorization"]
        == "Bearer polar-token"
    )


@pytest.mark.anyio
async def test_shared_platform_identity(
    monkeypatch: pytest.MonkeyPatch, requests: list[httpx2.Request]
) -> None:
    clock = Mock()
    monkeypatch.setattr("polar.auth.time", clock)
    clock.monotonic.return_value = 100
    provider = Mock(return_value="id")
    identity = WorkloadIdentity(platform_id="platform", provider=provider)
    with (
        Polar(identity, organization_external_id="acme") as acme,
        Polar(identity, organization_id="org") as other,
    ):
        await asyncio.gather(
            asyncio.to_thread(acme.products.list),
            asyncio.to_thread(other.products.list),
        )
    assert provider.call_count == 1
    assert {r.headers["polar-organization"] for r in requests[1:]} == {
        "external/acme",
        "org",
    }

    async with PolarAsync(identity) as reused:
        await reused.products.list()
    with Polar(identity, base_url="https://api.polar.sh/") as client:
        clock.monotonic.return_value += 3539
        client.products.list()
        assert provider.call_count == 1
        clock.monotonic.return_value += 1
        client.products.list()
        assert provider.call_count == 2
    with Polar(identity, environment="sandbox") as sandbox:
        sandbox.products.list()
    assert provider.call_count == 3
    with Polar(WorkloadIdentity(platform_id="platform", provider=provider)) as separate:
        separate.products.list()
    assert provider.call_count == 4


@pytest.mark.anyio
async def test_cancelled_exchange_releases_waiters(
    requests: list[httpx2.Request],
) -> None:
    started = asyncio.Event()

    async def provider(audience: str) -> str:
        if not started.is_set():
            started.set()
            await asyncio.Future()
        return "id"

    identity = WorkloadIdentity(platform_id="platform", provider=provider)
    async with PolarAsync(identity) as first, PolarAsync(identity) as second:
        cancelled = asyncio.create_task(first.products.list())
        await started.wait()
        other = asyncio.create_task(second.products.list())
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        await asyncio.wait_for(other, timeout=2)
    assert len(requests) == 2


def test_async_provider_and_refresh(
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

    async def run() -> None:
        async with PolarAsync(identity) as first, PolarAsync(identity) as second:
            await asyncio.gather(first.products.list(), second.products.list())

    asyncio.run(run())
    clock.monotonic.return_value += 3540
    asyncio.run(run())
    assert audiences == ["custom", "custom"]
    assert urllib.parse.parse_qs(requests[0].content.decode())["resource"] == [
        "https://api.polar.sh/v1/platforms/platform/organizations/external/external"
    ]
    assert urllib.parse.parse_qs(requests[3].content.decode())["subject_token"] == [
        "id-2"
    ]


def test_github_missing_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="id-token: write"):
        GitHubActions()("https://api.polar.sh")


def cli_token(origin: str, jti: str) -> str:
    def encode(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    claims = {
        "iss": origin,
        "aud": origin,
        "sub": "019354d6-571b-7cae-9f88-308b27fa548e",
        "type": "user_identity_assertion",
        "jti": jti,
    }
    header = encode(b'{"alg":"HS256"}')
    payload = f"{header}.{encode(json.dumps(claims).encode())}"
    return f"{payload}.{encode(hmac.digest(b'test', payload.encode(), 'sha256'))}"


@pytest.mark.parametrize(
    ("environment", "origin", "target", "resource"),
    [
        (
            "sandbox",
            "https://sandbox-api.polar.sh",
            {"platform_id": "p"},
            "platforms/p",
        ),
        (
            "production",
            "https://api.polar.sh",
            {"organization_id": "o"},
            "organizations/o",
        ),
        (
            "sandbox",
            "https://sandbox-api.polar.sh",
            {"platform_id": "p", "organization_external_id": "acme"},
            "platforms/p/organizations/external/acme",
        ),
    ],
)
def test_polar_cli(
    environment: typing.Literal["production", "sandbox"],
    origin: str,
    target: dict[str, typing.Any],
    resource: str,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    requests: list[httpx2.Request],
) -> None:
    first, second = cli_token(origin, "1"), cli_token(origin, "2")
    calls = tmp_path / "calls"
    cli = tmp_path / "polar"
    cli.write_text(
        "#!/bin/sh\n"
        'test -z "$POLAR_API_URL$POLAR_ACCESS_TOKEN" || exit 1\n'
        f'if test -f "{calls}"; then echo {second}; else echo {first}; fi\n'
        f'echo "$*" >> "{calls}"\n'
    )
    cli.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("POLAR_API_URL", "https://other.example")
    monkeypatch.setenv("POLAR_ACCESS_TOKEN", "unused")
    clock = Mock()
    monkeypatch.setattr("polar.auth.time", clock)
    clock.monotonic.return_value = 100

    identity = WorkloadIdentity(provider=PolarCLI(), **target)
    with Polar(identity, environment=environment) as polar:
        polar.products.list()
        polar.products.list()
        clock.monotonic.return_value += 3540
        polar.products.list()

    assert (
        calls.read_text().splitlines() == [f"auth identity-token --{environment}"] * 2
    )
    initial, _, _, renewal, _ = requests
    for exchange, token in [(initial, first), (renewal, second)]:
        assert str(exchange.url) == f"{origin}/v1/oauth2/token"
        form = urllib.parse.parse_qs(exchange.content.decode())
        assert form["subject_token"] == [token]
        assert form["resource"] == [f"{origin}/v1/{resource}"]


@pytest.mark.anyio
async def test_cli_retry_after_failed_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    origin = "https://api.polar.sh"
    tokens = [cli_token(origin, "1"), cli_token(origin, "2")]
    run = Mock(
        side_effect=[subprocess.CompletedProcess([], 0, t.encode()) for t in tokens]
    )
    monkeypatch.setattr(subprocess, "run", run)
    exchanged = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v1/oauth2/token":
            exchanged.extend(
                urllib.parse.parse_qs(request.content.decode())["subject_token"]
            )
            if len(exchanged) == 1:
                return httpx2.Response(400)
            return httpx2.Response(
                200, json={"access_token": "access", "expires_in": 3600}
            )
        return httpx2.Response(
            200, json={"items": [], "pagination": {"total_count": 0, "max_page": 1}}
        )

    transport = httpx2.MockTransport(respond)
    monkeypatch.setattr(
        httpx2.AsyncClient, "_transport_for_url", lambda self, url: transport
    )
    identity = WorkloadIdentity(organization_id="org", provider=PolarCLI())
    async with PolarAsync(identity) as polar:
        with pytest.raises(PolarError, match="400"):
            await polar.products.list()
    async with PolarAsync(identity) as retry:
        await retry.products.list()
    assert exchanged == tokens


@pytest.mark.parametrize(
    ("base_url", "audience"),
    [
        ("https://api.polar.sh", "https://sandbox-api.polar.sh"),
        ("https://other.example", "https://api.polar.sh"),
        ("https://other.example", None),
    ],
)
def test_cli_rejects_mismatches_before_launch(
    base_url: str, audience: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    identity = WorkloadIdentity(
        organization_id="org", provider=PolarCLI(), audience=audience
    )
    with (
        pytest.raises(ValueError, match="Polar CLI"),
        Polar(identity, base_url=base_url) as polar,
    ):
        polar.products.list()
    run.assert_not_called()


def test_cli_local(monkeypatch: pytest.MonkeyPatch) -> None:
    token = cli_token("http://127.0.0.1:8000", "1")
    run = Mock(return_value=subprocess.CompletedProcess([], 0, token.encode()))
    monkeypatch.setattr(subprocess, "run", run)
    assert PolarCLI()("http://127.0.0.1:8000") == token
    assert run.call_args.args[0] == ["polar", "auth", "identity-token", "--local"]


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (FileNotFoundError(), "Install the Polar CLI"),
        (subprocess.TimeoutExpired("polar", 5, output=b"secret"), "timed out"),
        (
            subprocess.CompletedProcess([], 1, b"secret", b"secret"),
            "polar auth login --sandbox --new-session",
        ),
        (subprocess.CompletedProcess([], 0, b""), "Update the Polar CLI"),
        (subprocess.CompletedProcess([], 0, b"secret\nhelp"), "Update the Polar CLI"),
    ],
)
def test_cli_errors(
    result: object, message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = Mock(side_effect=[result])
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(PolarError, match=message) as error:
        PolarCLI()("https://sandbox-api.polar.sh")
    assert "secret" not in str(error.value)
    assert run.call_count == 1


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
