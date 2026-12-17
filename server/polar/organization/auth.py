from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope
from polar.authz.dependencies import AuthzContext, OrgPolicyGuard
from polar.authz.policies import organization as org_policy

OrganizationsRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent],
    Depends(
        Authenticator(
            required_scopes={
                Scope.organizations_read,
                Scope.organizations_write,
            },
            allowed_subjects={Platform, User, Organization, Agent},
        )
    ),
]

OrganizationsCreate = Annotated[
    AuthSubject[User | Agent],
    Depends(
        Authenticator(
            required_scopes={
                Scope.organizations_write,
            },
            allowed_subjects={User, Agent},
        )
    ),
]

PlatformOrganizationsCreate = Annotated[
    AuthSubject[Platform | User | Agent],
    Depends(
        Authenticator(
            required_scopes={
                Scope.organizations_write,
            },
            allowed_subjects={Platform, User, Agent},
        )
    ),
]

OrganizationsAccess = Annotated[
    AuthzContext[Platform | User | Organization | Agent],
    Depends(OrgPolicyGuard(allowed_subjects={Platform, User, Organization, Agent})),
]

OrganizationsManage = Annotated[
    AuthzContext[Platform | User | Organization | Agent],
    Depends(
        OrgPolicyGuard(
            org_policy.can_manage,
            allowed_subjects={Platform, User, Organization, Agent},
            required_scopes={Scope.organizations_write},
        )
    ),
]

OrganizationsAccessExternal = Annotated[
    AuthzContext[Platform], Depends(OrgPolicyGuard(by_external_id=True))
]

OrganizationsManageExternal = Annotated[
    AuthzContext[Platform],
    Depends(
        OrgPolicyGuard(
            org_policy.can_manage,
            required_scopes={Scope.organizations_write},
            by_external_id=True,
        )
    ),
]
