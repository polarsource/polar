from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_SubscriptionsRead = Authenticator(
    required_scopes={
        Scope.subscriptions_read,
        Scope.subscriptions_write,
    },
    allowed_subjects={Platform, User, Organization},
)
SubscriptionsRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_SubscriptionsRead)
]


_SubscriptionsWrite = Authenticator(
    required_scopes={
        Scope.subscriptions_write,
    },
    allowed_subjects={Platform, User, Organization},
)
SubscriptionsWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_SubscriptionsWrite)
]


async def require_subscriptions_write(
    auth_subject: AuthSubject[Platform | User | Organization],
) -> None:
    """Apply `SubscriptionsWrite` to a subject authenticated by `SubscriptionsRead`,
    for an endpoint that only writes depending on its input."""
    await _SubscriptionsWrite(auth_subject)
