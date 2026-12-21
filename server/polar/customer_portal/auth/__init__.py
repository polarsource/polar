from typing import Annotated

from fastapi import Depends

from polar.auth.dependencies import Authenticator
from polar.auth.models import (
    Anonymous,
    AuthSubject,
    Customer,
    Member,
    is_customer,
    is_member,
)
from polar.auth.scope import Scope
from polar.exceptions import NotPermitted, Unauthorized
from polar.models import PaymentRecoverySession
from polar.models.member import MemberRole

_CustomerPortalOAuthAccount = Authenticator(
    required_scopes={Scope.customer_portal_write},
    allowed_subjects={Customer, Member, Anonymous},
)
CustomerPortalOAuthAccount = Annotated[
    AuthSubject[Customer | Member | Anonymous], Depends(_CustomerPortalOAuthAccount)
]


# Member-only write authenticator (used by _RoleCheck for role-based access)
_CustomerPortalMemberWrite = Authenticator(
    required_scopes={Scope.customer_portal_write},
    allowed_subjects={Member},
)


class _RoleCheck:
    """Dependency that checks if a Member has one of the allowed roles."""

    def __init__(self, allowed_roles: set[MemberRole]) -> None:
        self.allowed_roles = allowed_roles

    async def __call__(
        self, auth_subject: AuthSubject[Member] = Depends(_CustomerPortalMemberWrite)
    ) -> AuthSubject[Member]:
        if auth_subject.subject.role not in self.allowed_roles:
            raise NotPermitted("Insufficient role for this operation")
        return auth_subject


# Role-based authenticators (Member-only, with role restrictions)
CustomerPortalBillingManager = Annotated[
    AuthSubject[Member],
    Depends(_RoleCheck(allowed_roles={MemberRole.owner, MemberRole.billing_manager})),
]


# Union authenticators (accept both Customer and Member during migration)
_CustomerPortalUnionRead = Authenticator(
    required_scopes={
        Scope.customer_portal_read,
        Scope.customer_portal_write,
    },
    allowed_subjects={Customer, Member},
)
CustomerPortalUnionRead = Annotated[
    AuthSubject[Customer | Member], Depends(_CustomerPortalUnionRead)
]

_CustomerPortalUnionWrite = Authenticator(
    required_scopes={Scope.customer_portal_write},
    allowed_subjects={Customer, Member},
)
CustomerPortalUnionWrite = Annotated[
    AuthSubject[Customer | Member], Depends(_CustomerPortalUnionWrite)
]


# Union billing authenticators (Customer always allowed, Member needs billing role)
_union_billing_roles = {MemberRole.owner, MemberRole.billing_manager}


def _require_billing_access(
    auth_subject: AuthSubject[Customer | Member],
) -> AuthSubject[Customer | Member]:
    if is_customer(auth_subject) or (
        is_member(auth_subject) and auth_subject.subject.role in _union_billing_roles
    ):
        return auth_subject
    raise NotPermitted("Only owners and billing managers can access billing features.")


async def _billing_read(
    auth_subject: AuthSubject[Customer | Member] = Depends(_CustomerPortalUnionRead),
) -> AuthSubject[Customer | Member]:
    return _require_billing_access(auth_subject)


async def _billing_write(
    auth_subject: AuthSubject[Customer | Member] = Depends(_CustomerPortalUnionWrite),
) -> AuthSubject[Customer | Member]:
    return _require_billing_access(auth_subject)


CustomerPortalUnionBillingRead = Annotated[
    AuthSubject[Customer | Member], Depends(_billing_read)
]
CustomerPortalUnionBillingWrite = Annotated[
    AuthSubject[Customer | Member], Depends(_billing_write)
]


_OrderAccess = AuthSubject[Customer | Member] | PaymentRecoverySession
_PortalViewer = AuthSubject[Customer | Member | Anonymous]

_OrderRead = Authenticator(
    allowed_subjects={Customer, Member, Anonymous},
    required_scopes={Scope.customer_portal_read, Scope.customer_portal_write},
)
_OrderPay = Authenticator(
    allowed_subjects={Customer, Member, Anonymous},
    required_scopes={Scope.customer_portal_write},
)
_Recovery = Authenticator(
    allowed_subjects={PaymentRecoverySession, Anonymous},
    required_scopes={Scope.payment_recovery},
)


def _order_access(
    viewer: _PortalViewer, recovery: AuthSubject[PaymentRecoverySession | Anonymous]
) -> _OrderAccess:
    if is_customer(viewer) or is_member(viewer):
        return _require_billing_access(viewer)
    if isinstance(recovery.subject, PaymentRecoverySession):
        return recovery.subject
    raise Unauthorized()


async def _order_read(
    viewer: _PortalViewer = Depends(_OrderRead),
    recovery: AuthSubject[PaymentRecoverySession | Anonymous] = Depends(_Recovery),
) -> _OrderAccess:
    return _order_access(viewer, recovery)


async def _order_pay(
    viewer: _PortalViewer = Depends(_OrderPay),
    recovery: AuthSubject[PaymentRecoverySession | Anonymous] = Depends(_Recovery),
) -> _OrderAccess:
    return _order_access(viewer, recovery)


CustomerOrderRead = Annotated[_OrderAccess, Depends(_order_read)]
CustomerOrderPay = Annotated[_OrderAccess, Depends(_order_pay)]
