from collections.abc import AsyncIterator
from unittest.mock import MagicMock

import httpx2
import pytest
from fastapi import FastAPI
from httpx2 import AsyncClient
from pytest_mock import MockerFixture

from polar.auth.authentication_session import TOKEN_PREFIX
from polar.auth.factors import TOTPFactor, get_backup_codes_factor
from polar.auth.models import AuthSubject
from polar.auth.repository import UserSessionRepository
from polar.auth.scope import Scope
from polar.config import settings
from polar.kit.auth_tokens import get_token_provider
from polar.kit.utils import utc_now
from polar.models import AuthenticationSession, Organization, User
from polar.postgres import AsyncSession
from tests.auth.oauth2.test_router import create_sso_domain
from tests.fixtures.auth import make_session_stale
from tests.fixtures.base import IsolatedSessionTestClient
from tests.fixtures.database import SaveFixture


@pytest.fixture
async def cookie_client(
    app: FastAPI, session: AsyncSession
) -> AsyncIterator[httpx2.AsyncClient]:
    # https://test matches the Secure session cookies' domain
    async with IsolatedSessionTestClient(
        session=session,
        auto_expunge=False,
        transport=httpx2.ASGITransport(app=app),
        base_url="https://test",
    ) as client:
        yield client


async def create_completable_authentication_session(
    save_fixture: SaveFixture, user: User
) -> str:
    token = await get_token_provider(TOKEN_PREFIX).generate()
    authentication_session = AuthenticationSession(
        token_identifier=token.identifier,
        token_verifier=token.verifier,
        expires_at=int(utc_now().timestamp()) + 900,
        verified_factors=["email_otp"],
        pending_factors=None,
        context={},
        identity_id=user.id,
    )
    await save_fixture(authentication_session)
    return token.token


@pytest.mark.anyio
class TestComplete:
    async def test_anonymous(self, cookie_client: httpx2.AsyncClient) -> None:
        response = await cookie_client.get("/v1/auth/complete")

        assert response.status_code == 401
        assert response.json()["error"] == "InvalidAuthenticationSession"

    async def test_non_ascii_cookie(self, cookie_client: httpx2.AsyncClient) -> None:
        non_ascii_cookie = (
            settings.AUTHENTICATION_SESSION_COOKIE_KEY.encode()
            + b"=token-\xe4\xb8\xad\xe6\x96\x87"
        )
        response = await cookie_client.get(
            "/v1/auth/complete", headers=[(b"cookie", non_ascii_cookie)]
        )

        assert response.status_code == 401
        assert response.json()["error"] == "InvalidAuthenticationSession"

    async def test_valid(
        self,
        cookie_client: httpx2.AsyncClient,
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        token = await create_completable_authentication_session(save_fixture, user)
        cookie_client.cookies.set(settings.AUTHENTICATION_SESSION_COOKIE_KEY, token)

        response = await cookie_client.get("/v1/auth/complete")

        assert response.status_code == 303
        user_session = await UserSessionRepository.from_session(session).get_by_token(
            response.cookies[settings.USER_SESSION_COOKIE_KEY]
        )
        assert user_session is not None
        assert user_session.authenticated_at is None
        assert Scope.identity_tokens_write not in user_session.scopes
        assert Scope.platform_webhooks_read not in user_session.scopes
        assert Scope.platform_webhooks_write not in user_session.scopes

    @pytest.mark.auth
    async def test_replay_with_user_session(
        self,
        cookie_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        token = await create_completable_authentication_session(save_fixture, user)
        cookie_client.cookies.set(settings.AUTHENTICATION_SESSION_COOKIE_KEY, token)

        first = await cookie_client.get("/v1/auth/complete")
        assert first.status_code == 303

        cookie_client.cookies.clear()
        replay = await cookie_client.get("/v1/auth/complete")

        assert replay.status_code == 303
        assert replay.headers["location"] == settings.generate_frontend_url(
            settings.FRONTEND_DEFAULT_RETURN_PATH
        )


@pytest.mark.anyio
class TestLogout:
    async def test_default_redirect(self, cookie_client: httpx2.AsyncClient) -> None:
        response = await cookie_client.get("/v1/auth/logout")

        assert response.status_code == 307
        assert response.headers["location"] == settings.generate_frontend_url(
            settings.FRONTEND_DEFAULT_RETURN_PATH
        )

    async def test_return_to(self, cookie_client: httpx2.AsyncClient) -> None:
        response = await cookie_client.get(
            "/v1/auth/logout", params={"return_to": "/agent/claim?token=abc"}
        )

        assert response.status_code == 307
        assert response.headers["location"] == settings.generate_frontend_url(
            "/agent/claim?token=abc"
        )

    async def test_unsafe_return_to(self, cookie_client: httpx2.AsyncClient) -> None:
        response = await cookie_client.get(
            "/v1/auth/logout", params={"return_to": "https://evil.com"}
        )

        assert response.status_code == 307
        assert response.headers["location"] == settings.generate_frontend_url(
            settings.FRONTEND_DEFAULT_RETURN_PATH
        )


@pytest.mark.anyio
class TestTOTPEnroll:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/totp")

        assert response.status_code == 401

    @pytest.mark.auth
    async def test_stale_session(
        self, client: AsyncClient, auth_subject: AuthSubject[User]
    ) -> None:
        make_session_stale(auth_subject)

        response = await client.post("/v1/auth/totp")

        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.auth
    async def test_fresh_session(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/totp")

        assert response.status_code == 201
        json = response.json()
        assert json["secret"]
        assert json["provisioning_uri"]


@pytest.mark.anyio
class TestTOTPEnable:
    @pytest.mark.auth
    async def test_stale_session(
        self, client: AsyncClient, auth_subject: AuthSubject[User]
    ) -> None:
        make_session_stale(auth_subject)

        response = await client.post("/v1/auth/totp/enable", json={"code": "123456"})

        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.auth
    async def test_fresh_session_not_enrolled(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/totp/enable", json={"code": "123456"})

        assert response.status_code == 403
        assert response.json()["error"] != "SessionNotFreshError"


@pytest.mark.anyio
class TestTOTPDelete:
    @pytest.mark.auth
    async def test_stale_session(
        self, client: AsyncClient, auth_subject: AuthSubject[User]
    ) -> None:
        make_session_stale(auth_subject)

        response = await client.delete("/v1/auth/totp")

        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.auth
    async def test_fresh_session_not_enrolled(self, client: AsyncClient) -> None:
        response = await client.delete("/v1/auth/totp")

        assert response.status_code == 404


@pytest.mark.anyio
class TestBackupCodesEnroll:
    @pytest.mark.auth
    async def test_stale_session(
        self, client: AsyncClient, auth_subject: AuthSubject[User]
    ) -> None:
        make_session_stale(auth_subject)

        response = await client.post("/v1/auth/backup-codes")

        assert response.status_code == 403
        assert response.json()["error"] == "SessionNotFreshError"

    @pytest.mark.auth
    async def test_fresh_session(self, client: AsyncClient) -> None:
        response = await client.post("/v1/auth/backup-codes")

        assert response.status_code == 201
        assert len(response.json()["codes"]) > 0


async def request_email_otp(
    client: httpx2.AsyncClient,
    mocker: MockerFixture,
    email: str,
    *,
    sso_discovery: bool = True,
    organization: Organization | None = None,
) -> tuple[httpx2.Response, MagicMock]:
    mocker.patch("polar.auth.endpoints.verify_turnstile")
    enqueue_email_template = mocker.patch("polar.auth.factors.enqueue_email_template")

    if organization is None:
        start = await client.post(
            "/v1/auth/start",
            json={"return_to": "/dashboard", "sso_discovery": sso_discovery},
        )
    else:
        start = await client.post(
            f"/v1/auth/{organization.slug}/start", json={"return_to": "/dashboard"}
        )
    assert start.status_code == 201

    response = await client.post(
        "/v1/auth/email-otp/request",
        json={"email": email, "cf-turnstile-response": "turnstile-token"},
    )
    return response, enqueue_email_template


@pytest.mark.anyio
class TestEmailOTPRequest:
    async def test_without_sso(
        self, login_client: httpx2.AsyncClient, mocker: MockerFixture
    ) -> None:
        response, enqueue_email_template = await request_email_otp(
            login_client, mocker, "jane@acme.com"
        )

        assert response.status_code == 202
        enqueue_email_template.assert_called_once()

    @pytest.mark.parametrize(
        "setup",
        [
            {"verified": False},
            {"sso_enforced": False},
            {"connection_enabled": False},
        ],
    )
    async def test_sso_not_enforced_for_domain(
        self,
        setup: dict[str, bool],
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_sso_domain(save_fixture, organization, **setup)

        response, enqueue_email_template = await request_email_otp(
            login_client, mocker, "jane@acme.com"
        )

        assert response.status_code == 202
        enqueue_email_template.assert_called_once()

    async def test_sso_required(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_sso_domain(save_fixture, organization)

        response, enqueue_email_template = await request_email_otp(
            login_client, mocker, "Jane@ACME.com"
        )

        assert response.status_code == 409
        assert response.json() == {
            "error": "SSORequired",
            "detail": "This email domain signs in through single sign-on.",
            "redirect_url": settings.generate_frontend_url(
                f"/auth/sso/{organization.slug}?return_to=%2Fdashboard"
            ),
        }
        enqueue_email_template.assert_not_called()

    async def test_sso_discovery_disabled(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        await create_sso_domain(save_fixture, organization)

        response, enqueue_email_template = await request_email_otp(
            login_client, mocker, "jane@acme.com", sso_discovery=False
        )

        assert response.status_code == 202
        enqueue_email_template.assert_called_once()


@pytest.mark.anyio
class TestEmailOTPVerify:
    async def test_login_time_is_final_factor_time(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        user: User,
        session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "USER_SESSION_COOKIE_DOMAIN", None)
        _, enqueue = await request_email_otp(login_client, mocker, user.email)
        before = utc_now()
        verified = await login_client.post(
            "/v1/auth/email-otp/verify",
            json={"code": enqueue.call_args.args[0].props.code},
        )
        after = utc_now()
        assert verified.status_code == 200
        complete = await login_client.get("/v1/auth/complete")
        login = await UserSessionRepository.from_session(session).get_by_token(
            complete.cookies[settings.USER_SESSION_COOKIE_KEY]
        )
        assert login is not None
        assert login.authenticated_at is not None
        assert before <= login.authenticated_at <= after
        assert login.amr == ["otp"]

    async def test_optional_sso_email_login_uses_standard_completion(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        organization: Organization,
        user: User,
    ) -> None:
        await create_sso_domain(save_fixture, organization, sso_enforced=False)
        _, enqueue = await request_email_otp(
            login_client, mocker, user.email, organization=organization
        )
        verified = await login_client.post(
            "/v1/auth/email-otp/verify",
            json={"code": enqueue.call_args.args[0].props.code},
        )
        assert verified.json()["available_factors"] == []
        scoped = await login_client.get(f"/v1/auth/{organization.slug}/complete")
        assert "error=" in scoped.headers["location"]
        complete = await login_client.get("/v1/auth/complete")
        assert complete.headers["location"] == settings.generate_frontend_url(
            "/dashboard"
        )

    @pytest.mark.parametrize(
        "second_factors", [("totp",), ("backup_codes",), ("totp", "backup_codes")]
    )
    async def test_requires_an_enrolled_second_factor(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        monkeypatch: pytest.MonkeyPatch,
        session: AsyncSession,
        user: User,
        second_factors: tuple[str, ...],
    ) -> None:
        monkeypatch.setattr(settings, "USER_SESSION_COOKIE_DOMAIN", None)
        if "totp" in second_factors:
            totp = TOTPFactor(session)
            enrollment = await totp.enroll(user.id)
            enrollment.enabled = True
            await totp.update(enrollment)
        if "backup_codes" in second_factors:
            backup_codes = await get_backup_codes_factor(session)
            codes, _ = await backup_codes.enroll(user.id)

        _, enqueue = await request_email_otp(login_client, mocker, user.email)
        response = await login_client.post(
            "/v1/auth/email-otp/verify",
            json={"code": enqueue.call_args.args[0].props.code},
        )
        assert {f["type"] for f in response.json()["available_factors"]} == set(
            second_factors
        )
        incomplete = await login_client.get("/v1/auth/complete")
        assert "error=" in incomplete.headers["location"]

        if "backup_codes" in second_factors:
            verified = await login_client.post(
                "/v1/auth/backup-codes/verify", json={"code": codes[0]}
            )
            assert verified.json()["available_factors"] == []
            complete = await login_client.get("/v1/auth/complete")
            assert settings.USER_SESSION_COOKIE_KEY in complete.cookies

    async def test_resend_invalidates_the_first_code(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        monkeypatch: pytest.MonkeyPatch,
        user: User,
    ) -> None:
        monkeypatch.setattr(settings, "APP_REVIEW_EMAIL", user.email)
        monkeypatch.setattr(settings, "APP_REVIEW_OTP_CODE", "123456")
        await request_email_otp(login_client, mocker, user.email)
        monkeypatch.setattr(settings, "APP_REVIEW_OTP_CODE", "654321")
        response = await login_client.post(
            "/v1/auth/email-otp/request",
            json={"email": user.email, "cf-turnstile-response": "turnstile-token"},
        )
        assert response.status_code == 202

        response = await login_client.post(
            "/v1/auth/email-otp/verify", json={"code": "123456"}
        )
        assert response.status_code == 403
        response = await login_client.post(
            "/v1/auth/email-otp/verify", json={"code": "654321"}
        )
        assert response.status_code == 200

    async def test_app_review_login(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        monkeypatch: pytest.MonkeyPatch,
        user: User,
    ) -> None:
        monkeypatch.setattr(settings, "USER_SESSION_COOKIE_DOMAIN", None)
        monkeypatch.setattr(settings, "APP_REVIEW_EMAIL", user.email)
        monkeypatch.setattr(settings, "APP_REVIEW_OTP_CODE", "123456")
        response, enqueue = await request_email_otp(login_client, mocker, user.email)
        assert response.status_code == 202
        assert enqueue.call_args.args[0].props.code == "123456"
        response = await login_client.post(
            "/v1/auth/email-otp/verify", json={"code": "123456"}
        )
        assert response.status_code == 200
        response = await login_client.get("/v1/auth/complete")
        assert response.status_code == 303
        assert settings.USER_SESSION_COOKIE_KEY in login_client.cookies

    async def test_blocked_user(
        self,
        login_client: httpx2.AsyncClient,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        user: User,
    ) -> None:
        user.blocked_at = utc_now()
        await save_fixture(user)

        _, enqueue_email_template = await request_email_otp(
            login_client, mocker, user.email
        )
        code = enqueue_email_template.call_args.args[0].props.code

        response = await login_client.post(
            "/v1/auth/email-otp/verify", json={"code": code}
        )

        assert response.status_code == 403
        assert response.json()["error"] == "UserCannotAuthenticate"
