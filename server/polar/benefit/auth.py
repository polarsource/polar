from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import Agent, AuthSubject, Organization, Platform, User
from polar.auth.scope import Scope

_BenefitsRead = Authenticator(
    required_scopes={
        Scope.benefits_read,
        Scope.benefits_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
BenefitsRead = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_BenefitsRead)
]

_BenefitsWrite = Authenticator(
    required_scopes={
        Scope.benefits_write,
    },
    allowed_subjects={Platform, User, Organization, Agent},
)
BenefitsWrite = Annotated[
    AuthSubject[Platform | User | Organization | Agent], Depends(_BenefitsWrite)
]

# Not for unclaimed agents: grants expose the customers they're granted to, and a
# Slack benefit needs a Slack integration, which only a user can install.
_BenefitGrantsRead = Authenticator(
    required_scopes={
        Scope.benefits_read,
        Scope.benefits_write,
    },
    allowed_subjects={Platform, User, Organization},
)
BenefitGrantsRead = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_BenefitGrantsRead)
]

BenefitGrantsWrite = Annotated[
    AuthSubject[Platform | User | Organization],
    Depends(
        Authenticator(
            required_scopes={Scope.benefits_write},
            allowed_subjects={Platform, User, Organization},
        )
    ),
]

_SlackBenefitsWrite = Authenticator(
    required_scopes={
        Scope.benefits_write,
    },
    allowed_subjects={Platform, User, Organization},
)
SlackBenefitsWrite = Annotated[
    AuthSubject[Platform | User | Organization], Depends(_SlackBenefitsWrite)
]
