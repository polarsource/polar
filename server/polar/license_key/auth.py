from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

LicenseKeysRead = Annotated[
    AuthSubject[Platform | User | Organization],
    Depends(
        Authenticator(
            required_scopes={
                Scope.license_keys_read,
                Scope.license_keys_write,
            },
            allowed_subjects={Platform, User, Organization},
        )
    ),
]

LicenseKeysWrite = Annotated[
    AuthSubject[Platform | User | Organization],
    Depends(
        Authenticator(
            required_scopes={
                Scope.license_keys_write,
            },
            allowed_subjects={Platform, User, Organization},
        )
    ),
]
