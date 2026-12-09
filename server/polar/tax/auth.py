from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_TaxRead = Authenticator(
    required_scopes={Scope.transactions_read},
    allowed_subjects={Platform, User, Organization},
)
TaxRead = Annotated[AuthSubject[Platform | User | Organization], Depends(_TaxRead)]
