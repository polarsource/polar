from authlib.oauth2.rfc6749 import OAuth2Request
from authlib.oidc.core import AuthorizationSessionMixin
from sqlalchemy.orm import Session

from polar.models import OAuth2Grant, User

from .service.oauth2_grant import oauth2_grant as oauth2_grant_service
from .sub_type import SubType, SubTypeValue


class PolarAuthorizationSession(AuthorizationSessionMixin):
    def __init__(self, session: Session, user: User | None) -> None:
        super().__init__()
        self.session = session
        self.user = user
        self.consent: OAuth2Grant | None = None

    def get_user(self) -> SubTypeValue | None:
        return (SubType.user, self.user) if self.user is not None else None

    def is_consent_needed(self, request: OAuth2Request) -> bool:
        assert self.user is not None
        assert request.scope
        single = (
            request.payload.data.get("sub_type") or request.client.default_sub_type
        ) == SubType.organization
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
