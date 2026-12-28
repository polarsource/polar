import pytest
from pytest_mock import MockerFixture
from reauth.authentication_session import Sequence
from starlette.requests import Request

from polar.auth.authentication_session import (
    get_authentication_session_service,
    get_optional_authentication_session,
)
from polar.auth.factors import AuthenticationPolicy, TOTPFactor
from polar.auth.oauth2.state import OAuth2StateService
from polar.config import settings
from polar.postgres import AsyncSession


@pytest.fixture
async def policy(session: AsyncSession) -> AuthenticationPolicy:
    return AuthenticationPolicy(
        session,
        Sequence(TOTPFactor(session)),
        OAuth2StateService(await session.connection()),
    )


@pytest.mark.anyio
class TestUpdate:
    async def test_persists_context(
        self, session: AsyncSession, policy: AuthenticationPolicy
    ) -> None:
        service = await get_authentication_session_service(session, policy)
        token, authentication_session = await service.start()
        authentication_session.context = {"foo": "bar"}
        await service.update(authentication_session)
        assert (await service.validate(token)).context == {"foo": "bar"}

    async def test_rotates_verifier(
        self,
        session: AsyncSession,
        policy: AuthenticationPolicy,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            settings, "HASH_SECRETS", {"old": "a" * 32, "new": "b" * 32}
        )
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "old")
        service = await get_authentication_session_service(session, policy)
        token, original = await service.start()
        monkeypatch.setattr(settings, "CURRENT_HASH_SECRET_ID", "new")
        service = await get_authentication_session_service(session, policy)
        updated = await service.validate(token)
        assert updated.token_identifier == original.token_identifier
        assert updated.token_verifier != original.token_verifier
        monkeypatch.setattr(settings, "HASH_SECRETS", {"new": "b" * 32})
        service = await get_authentication_session_service(session, policy)
        assert (await service.validate(token)).id == original.id


@pytest.mark.anyio
class TestGetOptionalAuthenticationSession:
    async def test_non_ascii_cookie_returns_none(
        self, session: AsyncSession, policy: AuthenticationPolicy, mocker: MockerFixture
    ) -> None:
        cookie = f"{settings.AUTHENTICATION_SESSION_COOKIE_KEY}=token-中文".encode()
        request = Request({"type": "http", "headers": [(b"cookie", cookie)]})
        service = await get_authentication_session_service(session, policy)
        validate_mock = mocker.patch.object(service, "validate")

        result = await get_optional_authentication_session(request, service)

        assert result is None
        validate_mock.assert_not_called()
