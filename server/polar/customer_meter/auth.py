from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, User
from polar.auth.scope import Scope
from polar.models import Platform
from polar.models.organization import Organization

_CustomerMeterRead = Authenticator(
    required_scopes={
        Scope.customer_meters_read,
    },
    allowed_subjects={Platform, User, Organization},
)

_CustomerMeterWrite = Authenticator(
    required_scopes={
        Scope.customers_write,
    },
    allowed_subjects={Platform, User, Organization},
)

CustomerMeterRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_CustomerMeterRead)
]

CustomerMeterWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_CustomerMeterWrite)
]
