from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, Anonymous, AuthSubject, User
from polar.auth.scope import Scope
from polar.models import Platform
from polar.models.organization import Organization

_CheckoutRead = Authenticator(
    required_scopes={
        Scope.checkouts_read,
        Scope.checkouts_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
CheckoutRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CheckoutRead)
]

_CheckoutWrite = Authenticator(
    required_scopes={Scope.checkouts_write},
    allowed_subjects={Platform, User, Organization, Agent},
)
CheckoutWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_CheckoutWrite)
]

_CheckoutWeb = Authenticator(
    required_scopes=set(),
    allowed_subjects={User, Anonymous},
)
CheckoutWeb = Annotated[AuthSubject[User | Anonymous], Depends(_CheckoutWeb)]
