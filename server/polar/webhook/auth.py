from typing import Annotated

from fastapi import Depends, params

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope
from polar.exceptions import NotPermitted

_WebhooksRead = Authenticator(
    required_scopes={
        Scope.webhooks_read,
        Scope.webhooks_write,
    },
    allowed_subjects={Platform, User, Organization},
)
WebhooksRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_WebhooksRead)
]

_WebhooksWrite = Authenticator(
    required_scopes={
        Scope.webhooks_write,
    },
    allowed_subjects={Platform, User, Organization},
)
WebhooksWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_WebhooksWrite)
]


def _platform_auth(*scopes: Scope) -> params.Depends:
    authenticator = Authenticator(
        allowed_subjects={Platform}, required_scopes=set(scopes)
    )

    async def dependency(
        auth_subject: Annotated[AuthSubject[Platform], Depends(authenticator)],
    ) -> AuthSubject[Platform]:
        if auth_subject.organization_ids is not None:
            raise NotPermitted(
                "Platform webhooks require an unrestricted platform token."
            )
        return auth_subject

    return Depends(dependency)


PlatformWebhooksRead = Annotated[
    AuthSubject[Platform],
    _platform_auth(Scope.platform_webhooks_read, Scope.platform_webhooks_write),
]
PlatformWebhooksWrite = Annotated[
    AuthSubject[Platform], _platform_auth(Scope.platform_webhooks_write)
]
