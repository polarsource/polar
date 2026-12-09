from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_MetricsRead = Authenticator(
    required_scopes={Scope.metrics_read},
    allowed_subjects={Platform, User, Organization},
)
MetricsRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_MetricsRead)
]

_MetricsWrite = Authenticator(
    required_scopes={Scope.metrics_write},
    allowed_subjects={Platform, User, Organization},
)
MetricsWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_MetricsWrite)
]
