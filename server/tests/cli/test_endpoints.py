import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.cli.listener import LISTENER_KEY_PREFIX, has_active_listener, mark_active
from polar.models import OAuth2Token, Organization, PersonalAccessToken, User
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole, UserOrganization
from polar.oauth2.constants import CLI_CLIENT_IDS
from polar.redis import Redis
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture


@pytest.mark.anyio
class TestCLIIdentityToken:
    async def test_anonymous(self, client: AsyncClient) -> None:
        assert (await client.post("/v1/cli/identity-token")).status_code == 401

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(self, client: AsyncClient) -> None:
        assert (await client.post("/v1/cli/identity-token")).status_code == 401

    @pytest.mark.auth
    async def test_non_cli_credentials(
        self,
        client: AsyncClient,
        auth_subject: AuthSubject[User],
        other_cli_issuer: str,
    ) -> None:
        for session in (
            auth_subject.session,
            PersonalAccessToken(),
            OAuth2Token(client_id="unrelated"),
            OAuth2Token(client_id=CLI_CLIENT_IDS[other_cli_issuer]),
        ):
            auth_subject.session = session
            assert (await client.post("/v1/cli/identity-token")).status_code == 403

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.user_read}))
    async def test_missing_scope(self, client: AsyncClient, cli_user: User) -> None:
        response = await client.post("/v1/cli/identity-token")
        assert response.status_code == 403
        assert response.json()["error"] == "insufficient_scope"

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.identity_tokens_write}))
    async def test_published_keys(
        self, client: AsyncClient, cli_user: User, cli_issuer: str
    ) -> None:
        response = await client.get(f"{cli_issuer}/.well-known/jwks.json")
        keys = jwt.PyJWKSet.from_dict(response.json())
        ids = set()
        for _ in range(2):
            response = await client.post("/v1/cli/identity-token")
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            body = response.json()
            assert body["expires_in"] == 300
            token = body["id_token"]
            key = keys[jwt.get_unverified_header(token)["kid"]]
            claims = jwt.decode(token, key, issuer=cli_issuer, audience=cli_issuer)
            assert claims == {
                "iss": cli_issuer,
                "aud": cli_issuer,
                "sub": str(cli_user.id),
                "type": "user_identity_assertion",
                "iat": claims["iat"],
                "exp": claims["iat"] + 300,
                "jti": claims["jti"],
            }
            ids.add(claims["jti"])
        assert len(ids) == 2


@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def mock_organization_service(mocker: MockerFixture, org_id: uuid.UUID) -> MagicMock:
    """Mock organization_service.get to return an org with the test org_id."""
    mock_org = MagicMock()
    mock_org.id = org_id
    return mocker.patch(
        "polar.cli.endpoints.organization_service.get",
        return_value=mock_org,
    )


@pytest.fixture
def mock_subscribe(mocker: MockerFixture) -> MagicMock:
    """Mock subscribe to yield controlled messages, capturing on_iteration."""

    async def fake_subscribe(
        redis: Any,
        channels: list[str],
        request: Any,
        on_iteration: Any = None,
    ) -> AsyncGenerator[Any, Any]:
        # Call on_iteration once to simulate a loop tick
        if on_iteration is not None:
            await on_iteration()
        yield json.dumps({"key": "some.event", "payload": {}})

    return mocker.patch(
        "polar.cli.endpoints.subscribe",
        side_effect=fake_subscribe,
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("role", "expected_status"),
    [
        (OrganizationRole.member, 403),
        (OrganizationRole.finance, 403),
        (OrganizationRole.admin, 200),
        (OrganizationRole.owner, 200),
    ],
)
class TestCLIWebhookPermissions:
    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.webhooks_read}))
    async def test_listen(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        mock_subscribe: MagicMock,
        role: OrganizationRole,
        expected_status: int,
    ) -> None:
        user_organization.role = role
        await save_fixture(user_organization)

        response = await client.get(
            f"/v1/cli/listen/{user_organization.organization_id}"
        )

        assert response.status_code == expected_status
        assert mock_subscribe.called is (expected_status == 200)

    @pytest.mark.auth(AuthSubjectFixture(scopes={Scope.webhooks_write}))
    async def test_trigger(
        self,
        client: AsyncClient,
        user_organization: UserOrganization,
        save_fixture: SaveFixture,
        redis: Redis,
        mocker: MockerFixture,
        role: OrganizationRole,
        expected_status: int,
    ) -> None:
        user_organization.role = role
        await save_fixture(user_organization)
        await mark_active(redis, user_organization.organization_id)
        publish = mocker.patch("polar.cli.service.publish_webhook_event")

        response = await client.post(
            f"/v1/cli/trigger/{user_organization.organization_id}",
            json={"event": "order.paid"},
        )

        assert response.status_code == expected_status
        assert publish.called is (expected_status == 200)


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(scopes={Scope.webhooks_write}))
@pytest.mark.parametrize("role", [OrganizationRole.admin, OrganizationRole.owner])
async def test_cli_webhooks_hide_blocked_organization_with_api_access(
    client: AsyncClient,
    organization: Organization,
    user_organization: UserOrganization,
    save_fixture: SaveFixture,
    redis: Redis,
    mock_subscribe: MagicMock,
    mocker: MockerFixture,
    role: OrganizationRole,
) -> None:
    user_organization.role = role
    await save_fixture(user_organization)
    organization.set_status(OrganizationStatus.BLOCKED)
    organization.capabilities = {**organization.capabilities, "api_access": True}
    await save_fixture(organization)

    listen = await client.get(f"/v1/cli/listen/{organization.id}")
    assert listen.status_code == 404
    mock_subscribe.assert_not_called()
    assert not await has_active_listener(redis, organization.id)

    await mark_active(redis, organization.id)
    publish = mocker.patch("polar.cli.service.publish_webhook_event")
    trigger = await client.post(
        f"/v1/cli/trigger/{organization.id}", json={"event": "order.paid"}
    )
    assert trigger.status_code == 404
    publish.assert_not_called()


@pytest.mark.anyio
@pytest.mark.auth(AuthSubjectFixture(scopes={Scope.webhooks_read}))
async def test_cli_webhooks_hide_inaccessible_organization(
    client: AsyncClient, organization: Organization, mock_subscribe: MagicMock
) -> None:
    listen = await client.get(f"/v1/cli/listen/{organization.id}")
    trigger = await client.post(
        f"/v1/cli/trigger/{organization.id}", json={"event": "order.paid"}
    )

    assert listen.status_code == 404
    assert trigger.status_code == 404


@pytest.fixture
def mock_auth_subject() -> AsyncMock:
    subject = AsyncMock()
    return subject


@pytest.fixture
def mock_request() -> AsyncMock:
    return AsyncMock()


@pytest.mark.anyio
class TestListenEndpoint:
    async def test_mark_active_on_connect(
        self,
        redis: Redis,
        org_id: uuid.UUID,
        mock_organization_service: MagicMock,
        mock_subscribe: MagicMock,
        mock_auth_subject: AsyncMock,
        mock_request: AsyncMock,
    ) -> None:
        """mark_active is called immediately when listen() is invoked."""
        from polar.cli.endpoints import listen

        response = await listen(
            id=org_id,
            request=mock_request,
            auth_subject=mock_auth_subject,
            redis=redis,
            session=AsyncMock(),
        )

        # Before consuming the generator, the key should already be set
        assert await has_active_listener(redis, org_id) is True

        # Consume the generator to clean up
        async for _ in response.body_iterator:
            break

    async def test_mark_inactive_on_disconnect(
        self,
        redis: Redis,
        org_id: uuid.UUID,
        mock_organization_service: MagicMock,
        mock_subscribe: MagicMock,
        mock_auth_subject: AsyncMock,
        mock_request: AsyncMock,
    ) -> None:
        """mark_inactive is called when the stream generator finishes."""
        from polar.cli.endpoints import listen

        response = await listen(
            id=org_id,
            request=mock_request,
            auth_subject=mock_auth_subject,
            redis=redis,
            session=AsyncMock(),
        )

        # Fully consume the generator (simulates client disconnect)
        async for _ in response.body_iterator:
            pass

        # After generator is exhausted, key should be deleted
        assert await has_active_listener(redis, org_id) is False

    async def test_mark_inactive_called_on_subscribe_error(
        self,
        redis: Redis,
        org_id: uuid.UUID,
        mock_organization_service: MagicMock,
        mock_auth_subject: AsyncMock,
        mock_request: AsyncMock,
        mocker: MockerFixture,
    ) -> None:
        """mark_inactive is called even when subscribe raises an exception."""

        async def error_subscribe(
            redis: Any,
            channels: list[str],
            request: Any,
            on_iteration: Any = None,
        ) -> AsyncGenerator[Any, Any]:
            yield json.dumps({"key": "event.1", "payload": {}})
            raise ConnectionError("connection lost")

        mocker.patch(
            "polar.cli.endpoints.subscribe",
            side_effect=error_subscribe,
        )

        from polar.cli.endpoints import listen

        response = await listen(
            id=org_id,
            request=mock_request,
            auth_subject=mock_auth_subject,
            redis=redis,
            session=AsyncMock(),
        )

        assert await has_active_listener(redis, org_id) is True

        # Consume the generator — the error in subscribe triggers the finally block
        with pytest.raises(ConnectionError):
            async for _ in response.body_iterator:
                pass

        assert await has_active_listener(redis, org_id) is False

    async def test_refresh_ttl_via_on_iteration(
        self,
        redis: Redis,
        org_id: uuid.UUID,
        mock_organization_service: MagicMock,
        mock_auth_subject: AsyncMock,
        mock_request: AsyncMock,
        mocker: MockerFixture,
    ) -> None:
        """The on_iteration callback passed to subscribe refreshes the TTL."""
        captured_callback: list[Any] = []

        async def capturing_subscribe(
            redis: Any,
            channels: list[str],
            request: Any,
            on_iteration: Any = None,
        ) -> AsyncGenerator[Any, Any]:
            captured_callback.append(on_iteration)
            # Don't yield anything — we just want to capture the callback
            return
            yield  # make it an async generator

        mocker.patch(
            "polar.cli.endpoints.subscribe",
            side_effect=capturing_subscribe,
        )

        from polar.cli.endpoints import listen

        response = await listen(
            id=org_id,
            request=mock_request,
            auth_subject=mock_auth_subject,
            redis=redis,
            session=AsyncMock(),
        )

        # Consume generator to trigger subscribe call
        async for _ in response.body_iterator:
            pass

        assert len(captured_callback) == 1
        assert captured_callback[0] is not None

        # Simulate TTL nearly expired
        key = f"{LISTENER_KEY_PREFIX}:{org_id}"
        await redis.expire(key, 2)
        assert await redis.ttl(key) <= 2

        # Call the captured callback — should refresh TTL
        await captured_callback[0]()
        assert await redis.ttl(key) > 2

    async def test_first_event_is_connected(
        self,
        redis: Redis,
        org_id: uuid.UUID,
        mock_organization_service: MagicMock,
        mock_subscribe: MagicMock,
        mock_auth_subject: AsyncMock,
        mock_request: AsyncMock,
    ) -> None:
        """First SSE event is a 'connected' event with the secret."""
        from polar.cli.endpoints import listen

        response = await listen(
            id=org_id,
            request=mock_request,
            auth_subject=mock_auth_subject,
            redis=redis,
            session=AsyncMock(),
        )

        first_event = await anext(aiter(response.body_iterator))
        assert isinstance(first_event, str)
        data = json.loads(first_event)

        assert data["key"] == "connected"
        assert data["secret"] == str(org_id).replace("-", "")
        assert "ts" in data
