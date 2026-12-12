from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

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
