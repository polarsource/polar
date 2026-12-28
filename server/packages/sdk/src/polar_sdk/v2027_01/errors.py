from __future__ import annotations

from polar_sdk.base import PolarClientError
from polar_sdk.v2027_01.outputs import (
    AlreadyActiveSubscription as AlreadyActiveSubscriptionModel,
)
from polar_sdk.v2027_01.outputs import (
    AlreadyCanceledSubscription as AlreadyCanceledSubscriptionModel,
)
from polar_sdk.v2027_01.outputs import (
    AmbiguousExternalBenefitID as AmbiguousExternalBenefitIDModel,
)
from polar_sdk.v2027_01.outputs import (
    AmbiguousExternalCustomerID as AmbiguousExternalCustomerIDModel,
)
from polar_sdk.v2027_01.outputs import (
    AmbiguousExternalMeterID as AmbiguousExternalMeterIDModel,
)
from polar_sdk.v2027_01.outputs import (
    AmbiguousExternalOrganizationID as AmbiguousExternalOrganizationIDModel,
)
from polar_sdk.v2027_01.outputs import (
    AmbiguousExternalProductID as AmbiguousExternalProductIDModel,
)
from polar_sdk.v2027_01.outputs import (
    BadRequest as BadRequestModel,
)
from polar_sdk.v2027_01.outputs import (
    BenefitGrantAlreadyExists as BenefitGrantAlreadyExistsModel,
)
from polar_sdk.v2027_01.outputs import (
    CannotCreateOrganizationError as CannotCreateOrganizationErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    CheckoutForbiddenError as CheckoutForbiddenErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    CheckoutLocked as CheckoutLockedModel,
)
from polar_sdk.v2027_01.outputs import (
    CheckoutPaymentError as CheckoutPaymentErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    CustomerMeterCreditExternalIDConflict as CustomerMeterCreditExternalIDConflictModel,
)
from polar_sdk.v2027_01.outputs import (
    CustomerMeterCreditNotReversible as CustomerMeterCreditNotReversibleModel,
)
from polar_sdk.v2027_01.outputs import (
    CustomerNotReady as CustomerNotReadyModel,
)
from polar_sdk.v2027_01.outputs import (
    DisputeAutoAcceptNotEnabled as DisputeAutoAcceptNotEnabledModel,
)
from polar_sdk.v2027_01.outputs import (
    DisputeNotOpenError as DisputeNotOpenErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    ExpiredCheckoutError as ExpiredCheckoutErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    HostedPortalUnavailable as HostedPortalUnavailableModel,
)
from polar_sdk.v2027_01.outputs import (
    HTTPValidationError as HTTPValidationErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    InactiveSubscription as InactiveSubscriptionModel,
)
from polar_sdk.v2027_01.outputs import (
    ManualRetryLimitExceeded as ManualRetryLimitExceededModel,
)
from polar_sdk.v2027_01.outputs import (
    MissingInvoiceBillingDetails as MissingInvoiceBillingDetailsModel,
)
from polar_sdk.v2027_01.outputs import (
    NotPermitted as NotPermittedModel,
)
from polar_sdk.v2027_01.outputs import (
    OffSessionChargesNotEnabled as OffSessionChargesNotEnabledModel,
)
from polar_sdk.v2027_01.outputs import (
    OrderNotDraft as OrderNotDraftModel,
)
from polar_sdk.v2027_01.outputs import (
    OrderNotEligibleForInvoice as OrderNotEligibleForInvoiceModel,
)
from polar_sdk.v2027_01.outputs import (
    OrderNotEligibleForRetry as OrderNotEligibleForRetryModel,
)
from polar_sdk.v2027_01.outputs import (
    OrganizationDomainAlreadyExists as OrganizationDomainAlreadyExistsModel,
)
from polar_sdk.v2027_01.outputs import (
    OrganizationDomainRequiredBySSO as OrganizationDomainRequiredBySSOModel,
)
from polar_sdk.v2027_01.outputs import (
    OrganizationDomainVerificationFailed as OrganizationDomainVerificationFailedModel,
)
from polar_sdk.v2027_01.outputs import (
    OrganizationDomainVerifiedElsewhere as OrganizationDomainVerifiedElsewhereModel,
)
from polar_sdk.v2027_01.outputs import (
    OrganizationNotReadyForPayments as OrganizationNotReadyForPaymentsModel,
)
from polar_sdk.v2027_01.outputs import (
    PauseResumeNotAllowed as PauseResumeNotAllowedModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentActionRequired as PaymentActionRequiredModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentAlreadyInProgress as PaymentAlreadyInProgressModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentError as PaymentErrorModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentFailed as PaymentFailedModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentMethodInUseByActiveSubscription as PaymentMethodInUseByActiveSubscriptionModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentMethodRequired as PaymentMethodRequiredModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentMethodSetupFailed as PaymentMethodSetupFailedModel,
)
from polar_sdk.v2027_01.outputs import (
    PaymentNotReady as PaymentNotReadyModel,
)
from polar_sdk.v2027_01.outputs import (
    ProductNotDeletable as ProductNotDeletableModel,
)
from polar_sdk.v2027_01.outputs import (
    RefundedAlready as RefundedAlreadyModel,
)
from polar_sdk.v2027_01.outputs import (
    RefundPaymentAlreadyRefundedByStripe as RefundPaymentAlreadyRefundedByStripeModel,
)
from polar_sdk.v2027_01.outputs import (
    ResourceNotFound as ResourceNotFoundModel,
)
from polar_sdk.v2027_01.outputs import (
    RotateNotPermitted as RotateNotPermittedModel,
)
from polar_sdk.v2027_01.outputs import (
    SSOEnforcementRequiresConnection as SSOEnforcementRequiresConnectionModel,
)
from polar_sdk.v2027_01.outputs import (
    SSORequiresVerifiedDomain as SSORequiresVerifiedDomainModel,
)
from polar_sdk.v2027_01.outputs import (
    SubscriptionLocked as SubscriptionLockedModel,
)
from polar_sdk.v2027_01.outputs import (
    SubscriptionNotScheduledToCancel as SubscriptionNotScheduledToCancelModel,
)
from polar_sdk.v2027_01.outputs import (
    TrialAlreadyRedeemed as TrialAlreadyRedeemedModel,
)
from polar_sdk.v2027_01.outputs import (
    Unauthorized as UnauthorizedModel,
)
from polar_sdk.v2027_01.outputs import (
    UpdateSubscriptionPlanNotAllowed as UpdateSubscriptionPlanNotAllowedModel,
)
from polar_sdk.v2027_01.outputs import (
    UpdateSubscriptionSeatsNotAllowed as UpdateSubscriptionSeatsNotAllowedModel,
)
from polar_sdk.v2027_01.outputs import (
    UpdateSubscriptionUnitsNotAllowed as UpdateSubscriptionUnitsNotAllowedModel,
)


class HTTPValidationError(PolarClientError):
    error_type = HTTPValidationErrorModel
    error: HTTPValidationErrorModel

    def __init__(self, status_code: int, error: HTTPValidationErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class ResourceNotFound(PolarClientError):
    error_type = ResourceNotFoundModel
    error: ResourceNotFoundModel

    def __init__(self, status_code: int, error: ResourceNotFoundModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class NotPermitted(PolarClientError):
    error_type = NotPermittedModel
    error: NotPermittedModel

    def __init__(self, status_code: int, error: NotPermittedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class PaymentMethodSetupFailed(PolarClientError):
    error_type = PaymentMethodSetupFailedModel
    error: PaymentMethodSetupFailedModel

    def __init__(self, status_code: int, error: PaymentMethodSetupFailedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerNotReady(PolarClientError):
    error_type = CustomerNotReadyModel
    error: CustomerNotReadyModel

    def __init__(self, status_code: int, error: CustomerNotReadyModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class PaymentMethodInUseByActiveSubscription(PolarClientError):
    error_type = PaymentMethodInUseByActiveSubscriptionModel
    error: PaymentMethodInUseByActiveSubscriptionModel

    def __init__(
        self, status_code: int, error: PaymentMethodInUseByActiveSubscriptionModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalCustomersCheckEmailUpdate401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalCustomersVerifyEmailUpdate401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalCustomersVerifyEmailUpdate422Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsListSeats401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsListSeats403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsListSeats404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsAssignSeat400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsAssignSeat401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsAssignSeat403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsAssignSeat404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsRevokeSeat401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsRevokeSeat403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsRevokeSeat404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsResendInvitation400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsResendInvitation401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsResendInvitation403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsResendInvitation404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSeatsListClaimedSubscriptions401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class Unauthorized(PolarClientError):
    error_type = UnauthorizedModel
    error: UnauthorizedModel

    def __init__(self, status_code: int, error: UnauthorizedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class RotateNotPermitted(PolarClientError):
    error_type = RotateNotPermittedModel
    error: RotateNotPermittedModel

    def __init__(self, status_code: int, error: RotateNotPermittedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class BadRequest(PolarClientError):
    error_type = BadRequestModel
    error: BadRequestModel

    def __init__(self, status_code: int, error: BadRequestModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersListMembers401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersListMembers403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersAddMember400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersAddMember401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersAddMember403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersRemoveMember400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersRemoveMember401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersRemoveMember403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersRemoveMember404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersUpdateMember400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersUpdateMember401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersUpdateMember403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalMembersUpdateMember404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class PaymentNotReady(PolarClientError):
    error_type = PaymentNotReadyModel
    error: PaymentNotReadyModel

    def __init__(self, status_code: int, error: PaymentNotReadyModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class PaymentError(PolarClientError):
    error_type = PaymentErrorModel
    error: PaymentErrorModel

    def __init__(self, status_code: int, error: PaymentErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalOrdersPay409Error(PolarClientError):
    error_type = OrderNotEligibleForRetryModel | PaymentAlreadyInProgressModel
    error: OrderNotEligibleForRetryModel | PaymentAlreadyInProgressModel

    def __init__(
        self,
        status_code: int,
        error: OrderNotEligibleForRetryModel | PaymentAlreadyInProgressModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class ManualRetryLimitExceeded(PolarClientError):
    error_type = ManualRetryLimitExceededModel
    error: ManualRetryLimitExceededModel

    def __init__(self, status_code: int, error: ManualRetryLimitExceededModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrderNotEligibleForInvoice(PolarClientError):
    error_type = OrderNotEligibleForInvoiceModel
    error: OrderNotEligibleForInvoiceModel

    def __init__(
        self, status_code: int, error: OrderNotEligibleForInvoiceModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class MissingInvoiceBillingDetails(PolarClientError):
    error_type = MissingInvoiceBillingDetailsModel
    error: MissingInvoiceBillingDetailsModel

    def __init__(
        self, status_code: int, error: MissingInvoiceBillingDetailsModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class AlreadyCanceledSubscription(PolarClientError):
    error_type = AlreadyCanceledSubscriptionModel
    error: AlreadyCanceledSubscriptionModel

    def __init__(
        self, status_code: int, error: AlreadyCanceledSubscriptionModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class PaymentFailed(PolarClientError):
    error_type = PaymentFailedModel
    error: PaymentFailedModel

    def __init__(self, status_code: int, error: PaymentFailedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSubscriptionsUpdate403Error(PolarClientError):
    error_type = (
        AlreadyCanceledSubscriptionModel
        | PauseResumeNotAllowedModel
        | UpdateSubscriptionPlanNotAllowedModel
        | UpdateSubscriptionSeatsNotAllowedModel
        | UpdateSubscriptionUnitsNotAllowedModel
    )
    error: (
        AlreadyCanceledSubscriptionModel
        | PauseResumeNotAllowedModel
        | UpdateSubscriptionPlanNotAllowedModel
        | UpdateSubscriptionSeatsNotAllowedModel
        | UpdateSubscriptionUnitsNotAllowedModel
    )

    def __init__(
        self,
        status_code: int,
        error: AlreadyCanceledSubscriptionModel
        | PauseResumeNotAllowedModel
        | UpdateSubscriptionPlanNotAllowedModel
        | UpdateSubscriptionSeatsNotAllowedModel
        | UpdateSubscriptionUnitsNotAllowedModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerPortalSubscriptionsUpdate409Error(PolarClientError):
    error_type = PaymentMethodRequiredModel | SubscriptionNotScheduledToCancelModel
    error: PaymentMethodRequiredModel | SubscriptionNotScheduledToCancelModel

    def __init__(
        self,
        status_code: int,
        error: PaymentMethodRequiredModel | SubscriptionNotScheduledToCancelModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class AmbiguousExternalCustomerID(PolarClientError):
    error_type = AmbiguousExternalCustomerIDModel
    error: AmbiguousExternalCustomerIDModel

    def __init__(
        self, status_code: int, error: AmbiguousExternalCustomerIDModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class CheckoutsUpdate403Error(PolarClientError):
    error_type = CheckoutForbiddenErrorModel
    error: CheckoutForbiddenErrorModel

    def __init__(self, status_code: int, error: CheckoutForbiddenErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class ExpiredCheckoutError(PolarClientError):
    error_type = ExpiredCheckoutErrorModel
    error: ExpiredCheckoutErrorModel

    def __init__(self, status_code: int, error: ExpiredCheckoutErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CheckoutsClientUpdate403Error(PolarClientError):
    error_type = CheckoutForbiddenErrorModel
    error: CheckoutForbiddenErrorModel

    def __init__(self, status_code: int, error: CheckoutForbiddenErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CheckoutLocked(PolarClientError):
    error_type = CheckoutLockedModel
    error: CheckoutLockedModel

    def __init__(self, status_code: int, error: CheckoutLockedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CheckoutsClientConfirm400Error(PolarClientError):
    error_type = CheckoutPaymentErrorModel
    error: CheckoutPaymentErrorModel

    def __init__(self, status_code: int, error: CheckoutPaymentErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CheckoutsClientConfirm403Error(PolarClientError):
    error_type = CheckoutForbiddenErrorModel
    error: CheckoutForbiddenErrorModel

    def __init__(self, status_code: int, error: CheckoutForbiddenErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class SubscriptionsCreate409Error(PolarClientError):
    error_type = AlreadyActiveSubscriptionModel | TrialAlreadyRedeemedModel
    error: AlreadyActiveSubscriptionModel | TrialAlreadyRedeemedModel

    def __init__(
        self,
        status_code: int,
        error: AlreadyActiveSubscriptionModel | TrialAlreadyRedeemedModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class SubscriptionLocked(PolarClientError):
    error_type = SubscriptionLockedModel
    error: SubscriptionLockedModel

    def __init__(self, status_code: int, error: SubscriptionLockedModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class SubscriptionsUpdate402Error(PolarClientError):
    error_type = PaymentFailedModel | PaymentActionRequiredModel
    error: PaymentFailedModel | PaymentActionRequiredModel

    def __init__(
        self, status_code: int, error: PaymentFailedModel | PaymentActionRequiredModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class SubscriptionsUpdate403Error(PolarClientError):
    error_type = (
        AlreadyCanceledSubscriptionModel
        | InactiveSubscriptionModel
        | PaymentNotReadyModel
    )
    error: (
        AlreadyCanceledSubscriptionModel
        | InactiveSubscriptionModel
        | PaymentNotReadyModel
    )

    def __init__(
        self,
        status_code: int,
        error: AlreadyCanceledSubscriptionModel
        | InactiveSubscriptionModel
        | PaymentNotReadyModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class SubscriptionsUpdate409Error(PolarClientError):
    error_type = SubscriptionLockedModel | SubscriptionNotScheduledToCancelModel
    error: SubscriptionLockedModel | SubscriptionNotScheduledToCancelModel

    def __init__(
        self,
        status_code: int,
        error: SubscriptionLockedModel | SubscriptionNotScheduledToCancelModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class AmbiguousExternalProductID(PolarClientError):
    error_type = AmbiguousExternalProductIDModel
    error: AmbiguousExternalProductIDModel

    def __init__(
        self, status_code: int, error: AmbiguousExternalProductIDModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class ProductNotDeletable(PolarClientError):
    error_type = ProductNotDeletableModel
    error: ProductNotDeletableModel

    def __init__(self, status_code: int, error: ProductNotDeletableModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class OffSessionChargesNotEnabled(PolarClientError):
    error_type = OffSessionChargesNotEnabledModel
    error: OffSessionChargesNotEnabledModel

    def __init__(
        self, status_code: int, error: OffSessionChargesNotEnabledModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrdersFinalize402Error(PolarClientError):
    error_type = PaymentFailedModel | PaymentActionRequiredModel
    error: PaymentFailedModel | PaymentActionRequiredModel

    def __init__(
        self, status_code: int, error: PaymentFailedModel | PaymentActionRequiredModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrdersFinalize403Error(PolarClientError):
    error_type = OffSessionChargesNotEnabledModel | OrganizationNotReadyForPaymentsModel
    error: OffSessionChargesNotEnabledModel | OrganizationNotReadyForPaymentsModel

    def __init__(
        self,
        status_code: int,
        error: OffSessionChargesNotEnabledModel | OrganizationNotReadyForPaymentsModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrderNotDraft(PolarClientError):
    error_type = OrderNotDraftModel
    error: OrderNotDraftModel

    def __init__(self, status_code: int, error: OrderNotDraftModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CannotCreateOrganizationError(PolarClientError):
    error_type = CannotCreateOrganizationErrorModel
    error: CannotCreateOrganizationErrorModel

    def __init__(
        self, status_code: int, error: CannotCreateOrganizationErrorModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationsUpdate403Error(PolarClientError):
    error_type = NotPermittedModel | DisputeAutoAcceptNotEnabledModel
    error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel

    def __init__(
        self,
        status_code: int,
        error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationsUpdate409Error(PolarClientError):
    error_type = SSOEnforcementRequiresConnectionModel | SSORequiresVerifiedDomainModel
    error: SSOEnforcementRequiresConnectionModel | SSORequiresVerifiedDomainModel

    def __init__(
        self,
        status_code: int,
        error: SSOEnforcementRequiresConnectionModel | SSORequiresVerifiedDomainModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class AmbiguousExternalOrganizationID(PolarClientError):
    error_type = AmbiguousExternalOrganizationIDModel
    error: AmbiguousExternalOrganizationIDModel

    def __init__(
        self, status_code: int, error: AmbiguousExternalOrganizationIDModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationsUpdateExternal403Error(PolarClientError):
    error_type = NotPermittedModel | DisputeAutoAcceptNotEnabledModel
    error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel

    def __init__(
        self,
        status_code: int,
        error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationsUpdateExternal409Error(PolarClientError):
    error_type = (
        SSOEnforcementRequiresConnectionModel
        | SSORequiresVerifiedDomainModel
        | AmbiguousExternalOrganizationIDModel
    )
    error: (
        SSOEnforcementRequiresConnectionModel
        | SSORequiresVerifiedDomainModel
        | AmbiguousExternalOrganizationIDModel
    )

    def __init__(
        self,
        status_code: int,
        error: SSOEnforcementRequiresConnectionModel
        | SSORequiresVerifiedDomainModel
        | AmbiguousExternalOrganizationIDModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerMetersCredits409Error(PolarClientError):
    error_type = (
        CustomerMeterCreditExternalIDConflictModel | AmbiguousExternalCustomerIDModel
    )
    error: CustomerMeterCreditExternalIDConflictModel | AmbiguousExternalCustomerIDModel

    def __init__(
        self,
        status_code: int,
        error: CustomerMeterCreditExternalIDConflictModel
        | AmbiguousExternalCustomerIDModel,
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerMeterCreditNotReversible(PolarClientError):
    error_type = CustomerMeterCreditNotReversibleModel
    error: CustomerMeterCreditNotReversibleModel

    def __init__(
        self, status_code: int, error: CustomerMeterCreditNotReversibleModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class AmbiguousExternalMeterID(PolarClientError):
    error_type = AmbiguousExternalMeterIDModel
    error: AmbiguousExternalMeterIDModel

    def __init__(self, status_code: int, error: AmbiguousExternalMeterIDModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class AmbiguousExternalBenefitID(PolarClientError):
    error_type = AmbiguousExternalBenefitIDModel
    error: AmbiguousExternalBenefitIDModel

    def __init__(
        self, status_code: int, error: AmbiguousExternalBenefitIDModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class DisputeNotOpenError(PolarClientError):
    error_type = DisputeNotOpenErrorModel
    error: DisputeNotOpenErrorModel

    def __init__(self, status_code: int, error: DisputeNotOpenErrorModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class RefundedAlready(PolarClientError):
    error_type = RefundedAlreadyModel
    error: RefundedAlreadyModel

    def __init__(self, status_code: int, error: RefundedAlreadyModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class RefundPaymentAlreadyRefundedByStripe(PolarClientError):
    error_type = RefundPaymentAlreadyRefundedByStripeModel
    error: RefundPaymentAlreadyRefundedByStripeModel

    def __init__(
        self, status_code: int, error: RefundPaymentAlreadyRefundedByStripeModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class BenefitGrantAlreadyExists(PolarClientError):
    error_type = BenefitGrantAlreadyExistsModel
    error: BenefitGrantAlreadyExistsModel

    def __init__(self, status_code: int, error: BenefitGrantAlreadyExistsModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class HostedPortalUnavailable(PolarClientError):
    error_type = HostedPortalUnavailableModel
    error: HostedPortalUnavailableModel

    def __init__(self, status_code: int, error: HostedPortalUnavailableModel) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsListSeats401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsListSeats403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsListSeats404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsAssignSeat400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsAssignSeat401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsAssignSeat403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsAssignSeat404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsRevokeSeat401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsRevokeSeat403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsRevokeSeat404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsResendInvitation400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsResendInvitation401Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsResendInvitation403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsResendInvitation404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsGetClaimInfo400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsGetClaimInfo403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsGetClaimInfo404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsClaimSeat400Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class CustomerSeatsClaimSeat403Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationDomainAlreadyExists(PolarClientError):
    error_type = OrganizationDomainAlreadyExistsModel
    error: OrganizationDomainAlreadyExistsModel

    def __init__(
        self, status_code: int, error: OrganizationDomainAlreadyExistsModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationDomainRequiredBySSO(PolarClientError):
    error_type = OrganizationDomainRequiredBySSOModel
    error: OrganizationDomainRequiredBySSOModel

    def __init__(
        self, status_code: int, error: OrganizationDomainRequiredBySSOModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationDomainVerificationFailed(PolarClientError):
    error_type = OrganizationDomainVerificationFailedModel
    error: OrganizationDomainVerificationFailedModel

    def __init__(
        self, status_code: int, error: OrganizationDomainVerificationFailedModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class OrganizationDomainVerifiedElsewhere(PolarClientError):
    error_type = OrganizationDomainVerifiedElsewhereModel
    error: OrganizationDomainVerifiedElsewhereModel

    def __init__(
        self, status_code: int, error: OrganizationDomainVerifiedElsewhereModel
    ) -> None:
        self.error = error
        super().__init__(status_code, error)


class EventTypesUpdate404Error(PolarClientError):
    error_type = None
    error: None

    def __init__(self, status_code: int, error: None) -> None:
        self.error = error
        super().__init__(status_code, error)
