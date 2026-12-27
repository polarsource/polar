from functools import cached_property
from typing import Any, Generic, TypeGuard, TypeVar
from uuid import UUID

from polar.enums import RateLimitGroup
from polar.models import (
    Agent,
    Customer,
    CustomerSession,
    Member,
    MemberSession,
    OAuth2Token,
    Organization,
    OrganizationAccessToken,
    PaymentRecoverySession,
    PersonalAccessToken,
    Platform,
    User,
    UserSession,
)

from .scope import Scope

ORGANIZATION_HEADER = "Polar-Organization"


class Anonymous: ...


Subject = (
    Platform
    | User
    | Organization
    | Customer
    | Member
    | Agent
    | PaymentRecoverySession
    | Anonymous
)
SubjectType = (
    type[Platform]
    | type[User]
    | type[Organization]
    | type[Customer]
    | type[Member]
    | type[Agent]
    | type[PaymentRecoverySession]
    | type[Anonymous]
)
Session = (
    UserSession
    | OrganizationAccessToken
    | OAuth2Token
    | PersonalAccessToken
    | CustomerSession
    | MemberSession
)


S = TypeVar("S", bound=Subject, covariant=True)


class AuthSubject(Generic[S]):  # noqa: UP046 # Don't use the new syntax as it allows us to force covariant typing
    subject: S
    scopes: set[Scope]
    session: Session | None
    # Organizations this credential is down-scoped to. ``None`` means
    # unrestricted (all the subject's organizations, resolved live); a set
    # restricts access to those organizations, always intersected with the
    # subject's current membership.
    organization_ids: frozenset[UUID] | None

    def __init__(
        self,
        subject: S,
        scopes: set[Scope],
        session: Session | None,
        organization_ids: frozenset[UUID] | None = None,
    ) -> None:
        self.subject = subject
        self.scopes = scopes
        self.session = session
        self.organization_ids = organization_ids

    @property
    def scoped_organization_id(self) -> UUID | None:
        if self.organization_ids is not None and len(self.organization_ids) == 1:
            return next(iter(self.organization_ids))
        return None

    @cached_property
    def rate_limit_key(self) -> tuple[str, RateLimitGroup]:
        return self.rate_limit_user, self.rate_limit_group

    @cached_property
    def rate_limit_user(self) -> str:
        if isinstance(self.session, OAuth2Token):
            return f"oauth2_client:{self.session.client_id}"

        match self.subject:
            case Platform():
                return f"platform:{self.subject.id}"
            case User():
                return f"user:{self.subject.id}"
            case Organization():
                return f"organization:{self.subject.id}"
            case Customer():
                return f"customer:{self.subject.id}"
            case Member():
                return f"member:{self.subject.id}"
            case Agent():
                return f"agent:{self.subject.id}"
            case PaymentRecoverySession():
                return f"payment_recovery:{self.subject.payment_method_id}"
            case Anonymous():
                return "anonymous"

    @cached_property
    def rate_limit_group(self) -> RateLimitGroup:
        if isinstance(self.session, UserSession):
            return RateLimitGroup.web

        if isinstance(self.subject, Organization):
            return self.subject.effective_rate_limit_group

        if isinstance(self.session, OAuth2Token):
            return self.session.client.rate_limit_group

        return RateLimitGroup.default

    @cached_property
    def log_context(self) -> dict[str, str]:
        baggage: dict[str, str] = {
            "subject_type": self.subject.__class__.__name__,
            "rate_limit_group": self.rate_limit_group.value,
            "rate_limit_user": self.rate_limit_user,
        }
        if isinstance(
            self.subject,
            Platform
            | User
            | Organization
            | Customer
            | Member
            | Agent
            | PaymentRecoverySession,
        ):
            baggage["subject_id"] = str(self.subject.id)

        if self.session:
            baggage["session_type"] = self.session.__class__.__name__

        return baggage


def is_platform[S: Subject](
    auth_subject: AuthSubject[S],
) -> TypeGuard[AuthSubject[Platform]]:
    return isinstance(auth_subject.subject, Platform)


def is_anonymous[S: Subject](
    auth_subject: AuthSubject[S],
) -> TypeGuard[AuthSubject[Anonymous]]:
    return isinstance(auth_subject.subject, Anonymous)


def is_user[S: Subject](auth_subject: AuthSubject[S]) -> TypeGuard[AuthSubject[User]]:
    return isinstance(auth_subject.subject, User)


def is_organization[S: Subject](
    auth_subject: AuthSubject[S],
) -> TypeGuard[AuthSubject[Organization]]:
    return isinstance(auth_subject.subject, Organization)


def is_customer[S: Subject](
    auth_subject: AuthSubject[S],
) -> TypeGuard[AuthSubject[Customer]]:
    return isinstance(auth_subject.subject, Customer)


def is_member[S: Subject](
    auth_subject: AuthSubject[S],
) -> TypeGuard[AuthSubject[Member]]:
    return isinstance(auth_subject.subject, Member)


def is_agent[S: Subject](auth_subject: AuthSubject[S]) -> TypeGuard[AuthSubject[Agent]]:
    return isinstance(auth_subject.subject, Agent)


def is_web_session(auth_subject: AuthSubject[Any]) -> bool:
    """Check if the auth subject is authenticated via a web session (not API token)."""
    return isinstance(auth_subject.session, UserSession)


def is_single_organization_credential(auth_subject: AuthSubject[Any]) -> bool:
    """
    Check if the credential itself is bound to one organization: an organization
    token, an agent, or a user OAuth token down-scoped to exactly one organization.
    Narrowing a request with the ``Polar-Organization`` header does not count.
    """
    if is_organization(auth_subject) or is_agent(auth_subject):
        return True
    credential = auth_subject.session
    return (
        isinstance(credential, OAuth2Token)
        and credential.organization_ids is not None
        and len(credential.organization_ids) == 1
    )


__all__ = [
    # Re-export subject types for convenience
    "Agent",
    "Anonymous",
    "AuthSubject",
    "Customer",
    "Member",
    "Organization",
    "PaymentRecoverySession",
    "Platform",
    "Subject",
    "SubjectType",
    "User",
    "is_agent",
    "is_anonymous",
    "is_customer",
    "is_member",
    "is_organization",
    "is_platform",
    "is_single_organization_credential",
    "is_user",
    "is_web_session",
]
