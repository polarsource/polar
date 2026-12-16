import collections.abc
import dataclasses
import inspect
import threading
import time
import typing

import anyio
import httpx2

from polar_sdk._errors import PolarError
from polar_sdk.auth.providers import PolarCLI

_T_co = typing.TypeVar(
    "_T_co", bound=str | collections.abc.Awaitable[str], covariant=True
)


class IdentityTokenProvider(typing.Protocol[_T_co]):
    def __call__(self, audience: str, /) -> _T_co: ...


@dataclasses.dataclass(frozen=True, kw_only=True)
class WorkloadIdentity(typing.Generic[_T_co]):
    provider: IdentityTokenProvider[_T_co]
    organization_id: str | None = None
    organization_external_id: str | None = None
    platform_id: str | None = None
    audience: str | None = None
    scopes: collections.abc.Sequence[str] | None = None

    def __post_init__(self) -> None:
        if self.organization_external_id == "":
            raise ValueError("organization_external_id cannot be empty")
        if self.organization_external_id and not self.platform_id:
            raise ValueError("organization_external_id requires platform_id")
        targets = (self.organization_id, self.platform_id)
        if targets.count(None) != 1 or "" in targets:
            raise ValueError("Provide exactly one of organization_id or platform_id")

    def _resource(self, base_url: str) -> str:
        if self.platform_id:
            platform = f"{base_url}/v1/platforms/{self.platform_id}"
            if self.organization_external_id:
                return (
                    f"{platform}/organizations/external/{self.organization_external_id}"
                )
            return platform
        return f"{base_url}/v1/organizations/{self.organization_id}"


class _Exchange(httpx2.Auth, typing.Generic[_T_co]):
    def __init__(self, identity: WorkloadIdentity[_T_co], base_url: str) -> None:
        self.identity = identity
        self.base_url = base_url.rstrip("/")
        if isinstance(identity.provider, PolarCLI) and identity.audience not in (
            None,
            self.base_url,
        ):
            raise ValueError("The Polar CLI audience must match the Polar API base URL")
        self.resource = identity._resource(self.base_url)
        self.audience = identity.audience or self.base_url
        self.token = ""
        self.refresh_at = 0.0

    def _request(self, subject_token: str) -> httpx2.Request:
        data = {
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
            "subject_token": subject_token,
            "resource": self.resource,
        }
        if self.identity.scopes:
            data["scope"] = " ".join(self.identity.scopes)
        return httpx2.Request("POST", f"{self.base_url}/v1/oauth2/token", data=data)

    def _store(self, response: httpx2.Response) -> None:
        if not response.is_success:
            raise PolarError(
                f"Workload identity exchange failed (HTTP {response.status_code})"
            )
        data = response.json()
        self.token = data["access_token"]
        self.refresh_at = time.monotonic() + data["expires_in"] - 60


class SyncExchange(_Exchange[str]):
    def __init__(self, identity: WorkloadIdentity[str], client: httpx2.Client) -> None:
        super().__init__(identity, str(client.base_url))
        self.client = client
        self.lock = threading.Lock()

    def sync_auth_flow(
        self, request: httpx2.Request
    ) -> collections.abc.Generator[httpx2.Request, httpx2.Response, None]:
        if "Authorization" not in request.headers:
            with self.lock:
                if time.monotonic() >= self.refresh_at:
                    token = self.identity.provider(self.audience)
                    self._store(self.client.send(self._request(token), auth=None))
                request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


class AsyncExchange(_Exchange[str | collections.abc.Awaitable[str]]):
    def __init__(
        self,
        identity: WorkloadIdentity[str | collections.abc.Awaitable[str]],
        client: httpx2.AsyncClient,
    ) -> None:
        super().__init__(identity, str(client.base_url))
        self.client = client
        self.lock = anyio.Lock()

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> collections.abc.AsyncGenerator[httpx2.Request, httpx2.Response]:
        if "Authorization" not in request.headers:
            async with self.lock:
                if time.monotonic() >= self.refresh_at:
                    result = await anyio.to_thread.run_sync(
                        self.identity.provider, self.audience
                    )
                    token = await result if inspect.isawaitable(result) else result
                    self._store(await self.client.send(self._request(token), auth=None))
                request.headers["Authorization"] = f"Bearer {self.token}"
        yield request
