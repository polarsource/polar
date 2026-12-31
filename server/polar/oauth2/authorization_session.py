import hashlib
import json
import secrets
import time

from authlib.oauth2.rfc6749 import OAuth2Request
from authlib.oauth2.rfc6749.errors import InvalidRequestError
from authlib.oidc.core import AuthorizationSessionMixin
from sqlalchemy.orm import Session
from starlette.requests import Request

from polar.auth.models import AuthSubject
from polar.models import OAuth2Grant, User, UserSession
from polar.redis import Redis

from .requests import StarletteOAuth2Request
from .service.oauth2_grant import oauth2_grant as oauth2_grant_service
from .sub_type import SubType, SubTypeValue

REQUEST_TTL = 600


def _key(request: Request, binding: str) -> str:
    params = sorted(request.query_params.multi_items())
    digest = hashlib.sha256(json.dumps([binding, params]).encode()).hexdigest()
    return f"oauth2:authorization:{digest}"


class PolarAuthorizationSession(AuthorizationSessionMixin):
    def __init__(self, session: Session, subject: AuthSubject[User] | None) -> None:
        super().__init__()
        self.session = session
        self.user = subject.subject if subject else None
        login = subject.session if subject else None
        assert login is None or isinstance(login, UserSession)
        self.login = login
        self.consent: OAuth2Grant | None = None
        self.started_at: float | None = time.time()

    async def resume(self, redis: Redis, request: Request) -> None:
        state = request.query_params.get("state")
        if request.method == "POST":
            form = await request.form()
            if (
                set(form) - {"action", "organizations", "authorization_request"}
                or len(form.getlist("authorization_request")) > 1
            ):
                raise InvalidRequestError(state=state)
            handle = form.get("authorization_request")
            if handle is None:
                return
            assert self.login is not None
            binding = f"consent:{self.login.id}:{handle}"
        else:
            browser = request.headers.get("Polar-Login-Resume")
            if browser is None:
                return
            binding = f"login:{browser}"

        # Claim before validation so two concurrent submissions cannot both succeed.
        started = await redis.getdel(_key(request, binding))
        if started is None:
            raise InvalidRequestError(
                "Authorization request expired or already used.", state=state
            )
        self.started_at = float(started)

    async def save(self, redis: Redis, request: Request, binding: str) -> None:
        assert self.started_at is not None
        await redis.set(
            _key(request, binding),
            self.started_at,
            exat=int(self.started_at) + REQUEST_TTL,
        )

    async def start_consent(self, redis: Redis, request: Request) -> str:
        assert self.login is not None
        handle = secrets.token_urlsafe()
        await self.save(redis, request, f"consent:{self.login.id}:{handle}")
        return handle

    def get_user(self) -> SubTypeValue | None:
        return (SubType.user, self.user) if self.user is not None else None

    def get_request_time(self, request: OAuth2Request) -> float | None:
        return self.started_at

    def end_request(self, request: OAuth2Request) -> None:
        self.started_at = None

    def get_interaction_time(
        self, request: OAuth2Request, interaction: str
    ) -> float | None:
        if interaction == "login" and self.login and self.login.authenticated_at:
            return self.login.authenticated_at.timestamp()
        # Explicit consent ends this request. A grant in another tab cannot satisfy it.
        return None

    def is_interaction_done(self, request: OAuth2Request, interaction: str) -> bool:
        # Authlib rounds to whole seconds, which can accept a login before the request.
        when = self.get_interaction_time(request, interaction)
        return (
            when is not None
            and request.request_time is not None
            and when >= request.request_time
        )

    def get_amr(self) -> list[str] | None:
        return self.login.amr if self.login else None

    def is_consent_needed(self, request: OAuth2Request) -> bool:
        assert self.user is not None
        assert request.scope
        assert isinstance(request, StarletteOAuth2Request)
        single = request.requires_single_organization
        if request.client.first_party and not single:
            return False
        self.consent = oauth2_grant_service.get_by_sub_and_client_id(
            self.session,
            sub_type=SubType.user,
            sub_id=self.user.id,
            client_id=request.client.client_id,
        )
        return (
            self.consent is None
            or (single and len(self.consent.organization_scopes) != 1)
            or not set(request.scope.split()).issubset(self.consent.scopes)
        )
