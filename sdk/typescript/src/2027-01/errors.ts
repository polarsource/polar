import type {
  AlreadyActiveSubscription as AlreadyActiveSubscriptionModel,
  AlreadyCanceledSubscription as AlreadyCanceledSubscriptionModel,
  AmbiguousExternalBenefitID as AmbiguousExternalBenefitIDModel,
  AmbiguousExternalCustomerID as AmbiguousExternalCustomerIDModel,
  AmbiguousExternalMeterID as AmbiguousExternalMeterIDModel,
  AmbiguousExternalOrganizationID as AmbiguousExternalOrganizationIDModel,
  AmbiguousExternalProductID as AmbiguousExternalProductIDModel,
  BadRequest as BadRequestModel,
  BenefitGrantAlreadyExists as BenefitGrantAlreadyExistsModel,
  CannotCreateOrganizationError as CannotCreateOrganizationErrorModel,
  CheckoutForbiddenError as CheckoutForbiddenErrorModel,
  CheckoutLocked as CheckoutLockedModel,
  CheckoutPaymentError as CheckoutPaymentErrorModel,
  CustomerMeterCreditExternalIDConflict as CustomerMeterCreditExternalIDConflictModel,
  CustomerMeterCreditNotReversible as CustomerMeterCreditNotReversibleModel,
  CustomerNotReady as CustomerNotReadyModel,
  DisputeAutoAcceptNotEnabled as DisputeAutoAcceptNotEnabledModel,
  DisputeNotOpenError as DisputeNotOpenErrorModel,
  ExpiredCheckoutError as ExpiredCheckoutErrorModel,
  HTTPValidationError as HTTPValidationErrorModel,
  HostedPortalUnavailable as HostedPortalUnavailableModel,
  InactiveSubscription as InactiveSubscriptionModel,
  ManualRetryLimitExceeded as ManualRetryLimitExceededModel,
  MissingInvoiceBillingDetails as MissingInvoiceBillingDetailsModel,
  NotPermitted as NotPermittedModel,
  OffSessionChargesNotEnabled as OffSessionChargesNotEnabledModel,
  OrderNotDraft as OrderNotDraftModel,
  OrderNotEligibleForInvoice as OrderNotEligibleForInvoiceModel,
  OrderNotEligibleForRetry as OrderNotEligibleForRetryModel,
  OrganizationDomainAlreadyExists as OrganizationDomainAlreadyExistsModel,
  OrganizationDomainRequiredBySSO as OrganizationDomainRequiredBySSOModel,
  OrganizationDomainVerificationFailed as OrganizationDomainVerificationFailedModel,
  OrganizationDomainVerifiedElsewhere as OrganizationDomainVerifiedElsewhereModel,
  OrganizationNotReadyForPayments as OrganizationNotReadyForPaymentsModel,
  PauseResumeNotAllowed as PauseResumeNotAllowedModel,
  PaymentActionRequired as PaymentActionRequiredModel,
  PaymentAlreadyInProgress as PaymentAlreadyInProgressModel,
  PaymentError as PaymentErrorModel,
  PaymentFailed as PaymentFailedModel,
  PaymentMethodInUseByActiveSubscription as PaymentMethodInUseByActiveSubscriptionModel,
  PaymentMethodRequired as PaymentMethodRequiredModel,
  PaymentMethodSetupFailed as PaymentMethodSetupFailedModel,
  PaymentNotReady as PaymentNotReadyModel,
  ProductNotDeletable as ProductNotDeletableModel,
  RefundPaymentAlreadyRefundedByStripe as RefundPaymentAlreadyRefundedByStripeModel,
  RefundedAlready as RefundedAlreadyModel,
  ResourceNotFound as ResourceNotFoundModel,
  RotateNotPermitted as RotateNotPermittedModel,
  SSOEnforcementRequiresConnection as SSOEnforcementRequiresConnectionModel,
  SSORequiresVerifiedDomain as SSORequiresVerifiedDomainModel,
  SubscriptionLocked as SubscriptionLockedModel,
  SubscriptionNotScheduledToCancel as SubscriptionNotScheduledToCancelModel,
  TrialAlreadyRedeemed as TrialAlreadyRedeemedModel,
  Unauthorized as UnauthorizedModel,
  UpdateSubscriptionPlanNotAllowed as UpdateSubscriptionPlanNotAllowedModel,
  UpdateSubscriptionSeatsNotAllowed as UpdateSubscriptionSeatsNotAllowedModel,
  UpdateSubscriptionUnitsNotAllowed as UpdateSubscriptionUnitsNotAllowedModel,
} from "./models";

import { PolarClientError } from "../base";
/**
 * Validation Error
 */
export class HTTPValidationError extends PolarClientError<HTTPValidationErrorModel> {
  constructor(
    public readonly statusCode: 422,
    public readonly error: HTTPValidationErrorModel,
  ) {
    super(statusCode, error);
    this.name = "HTTPValidationError";
  }
}
/**
 * Event not found.
 */
export class ResourceNotFound extends PolarClientError<ResourceNotFoundModel> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: ResourceNotFoundModel,
  ) {
    super(statusCode, error);
    this.name = "ResourceNotFound";
  }
}
/**
 * Forbidden
 */
export class NotPermitted extends PolarClientError<NotPermittedModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: NotPermittedModel,
  ) {
    super(statusCode, error);
    this.name = "NotPermitted";
  }
}
/**
 * The card was declined while setting up the payment method.
 */
export class PaymentMethodSetupFailed extends PolarClientError<PaymentMethodSetupFailedModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: PaymentMethodSetupFailedModel,
  ) {
    super(statusCode, error);
    this.name = "PaymentMethodSetupFailed";
  }
}
/**
 * Customer is not ready to confirm a payment method.
 */
export class CustomerNotReady extends PolarClientError<CustomerNotReadyModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: CustomerNotReadyModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerNotReady";
  }
}
/**
 * Payment method is still needed to bill a subscription.
 */
export class PaymentMethodInUseByActiveSubscription extends PolarClientError<PaymentMethodInUseByActiveSubscriptionModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: PaymentMethodInUseByActiveSubscriptionModel,
  ) {
    super(statusCode, error);
    this.name = "PaymentMethodInUseByActiveSubscription";
  }
}
/**
 * Invalid or expired verification token.
 */
export class CustomerPortalCustomersCheckEmailUpdate401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalCustomersCheckEmailUpdate401Error";
  }
}
/**
 * Invalid or expired verification token.
 */
export class CustomerPortalCustomersVerifyEmailUpdate401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalCustomersVerifyEmailUpdate401Error";
  }
}
/**
 * Email address is already in use.
 */
export class CustomerPortalCustomersVerifyEmailUpdate422Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 422,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalCustomersVerifyEmailUpdate422Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalSeatsListSeats401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsListSeats401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerPortalSeatsListSeats403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsListSeats403Error";
  }
}
/**
 * Subscription or order not found
 */
export class CustomerPortalSeatsListSeats404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsListSeats404Error";
  }
}
/**
 * No available seats or customer already has a seat
 */
export class CustomerPortalSeatsAssignSeat400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsAssignSeat400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalSeatsAssignSeat401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsAssignSeat401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerPortalSeatsAssignSeat403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsAssignSeat403Error";
  }
}
/**
 * Subscription, order, or customer not found
 */
export class CustomerPortalSeatsAssignSeat404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsAssignSeat404Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalSeatsRevokeSeat401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsRevokeSeat401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerPortalSeatsRevokeSeat403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsRevokeSeat403Error";
  }
}
/**
 * Seat not found
 */
export class CustomerPortalSeatsRevokeSeat404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsRevokeSeat404Error";
  }
}
/**
 * Seat is not pending or already claimed
 */
export class CustomerPortalSeatsResendInvitation400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsResendInvitation400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalSeatsResendInvitation401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsResendInvitation401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerPortalSeatsResendInvitation403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsResendInvitation403Error";
  }
}
/**
 * Seat not found
 */
export class CustomerPortalSeatsResendInvitation404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsResendInvitation404Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalSeatsListClaimedSubscriptions401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSeatsListClaimedSubscriptions401Error";
  }
}
/**
 * Not authorized to manage license key.
 */
export class Unauthorized extends PolarClientError<UnauthorizedModel> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: UnauthorizedModel,
  ) {
    super(statusCode, error);
    this.name = "Unauthorized";
  }
}
/**
 * License key cannot be rotated in its current status. Allowed statuses: disabled, granted.
 */
export class RotateNotPermitted extends PolarClientError<RotateNotPermittedModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: RotateNotPermittedModel,
  ) {
    super(statusCode, error);
    this.name = "RotateNotPermitted";
  }
}
/**
 * The requested usage increment exceeds the license key's remaining usage allowance.
 */
export class BadRequest extends PolarClientError<BadRequestModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: BadRequestModel,
  ) {
    super(statusCode, error);
    this.name = "BadRequest";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalMembersListMembers401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersListMembers401Error";
  }
}
/**
 * Not permitted - requires owner or billing manager role
 */
export class CustomerPortalMembersListMembers403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersListMembers403Error";
  }
}
/**
 * Invalid request or member already exists.
 */
export class CustomerPortalMembersAddMember400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersAddMember400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalMembersAddMember401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersAddMember401Error";
  }
}
/**
 * Not permitted - requires owner or billing manager role
 */
export class CustomerPortalMembersAddMember403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersAddMember403Error";
  }
}
/**
 * Cannot remove the only owner.
 */
export class CustomerPortalMembersRemoveMember400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersRemoveMember400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalMembersRemoveMember401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersRemoveMember401Error";
  }
}
/**
 * Not permitted - requires owner or billing manager role
 */
export class CustomerPortalMembersRemoveMember403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersRemoveMember403Error";
  }
}
/**
 * Member not found.
 */
export class CustomerPortalMembersRemoveMember404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersRemoveMember404Error";
  }
}
/**
 * Invalid role change.
 */
export class CustomerPortalMembersUpdateMember400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersUpdateMember400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerPortalMembersUpdateMember401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersUpdateMember401Error";
  }
}
/**
 * Not permitted - requires owner or billing manager role
 */
export class CustomerPortalMembersUpdateMember403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersUpdateMember403Error";
  }
}
/**
 * Member not found.
 */
export class CustomerPortalMembersUpdateMember404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalMembersUpdateMember404Error";
  }
}
/**
 * The organization can't renew subscriptions.
 */
export class PaymentNotReady extends PolarClientError<PaymentNotReadyModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: PaymentNotReadyModel,
  ) {
    super(statusCode, error);
    this.name = "PaymentNotReady";
  }
}
/**
 * Payment failed.
 */
export class PaymentError extends PolarClientError<PaymentErrorModel> {
  constructor(
    public readonly statusCode: 402,
    public readonly error: PaymentErrorModel,
  ) {
    super(statusCode, error);
    this.name = "PaymentError";
  }
}
/**
 * Order is not eligible for retry or payment is already in progress.
 */
export class CustomerPortalOrdersPay409Error extends PolarClientError<
  OrderNotEligibleForRetryModel | PaymentAlreadyInProgressModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: OrderNotEligibleForRetryModel | PaymentAlreadyInProgressModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalOrdersPay409Error";
  }
}
/**
 * Manual retry limit exceeded.
 */
export class ManualRetryLimitExceeded extends PolarClientError<ManualRetryLimitExceededModel> {
  constructor(
    public readonly statusCode: 429,
    public readonly error: ManualRetryLimitExceededModel,
  ) {
    super(statusCode, error);
    this.name = "ManualRetryLimitExceeded";
  }
}
/**
 * Order is not eligible for invoice generation (invalid status).
 */
export class OrderNotEligibleForInvoice extends PolarClientError<OrderNotEligibleForInvoiceModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: OrderNotEligibleForInvoiceModel,
  ) {
    super(statusCode, error);
    this.name = "OrderNotEligibleForInvoice";
  }
}
/**
 * Order is missing billing name or address.
 */
export class MissingInvoiceBillingDetails extends PolarClientError<MissingInvoiceBillingDetailsModel> {
  constructor(
    public readonly statusCode: 422,
    public readonly error: MissingInvoiceBillingDetailsModel,
  ) {
    super(statusCode, error);
    this.name = "MissingInvoiceBillingDetails";
  }
}
/**
 * Customer subscription is already canceled or will be at the end of the period, or the user lacks billing permissions.
 */
export class AlreadyCanceledSubscription extends PolarClientError<AlreadyCanceledSubscriptionModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: AlreadyCanceledSubscriptionModel,
  ) {
    super(statusCode, error);
    this.name = "AlreadyCanceledSubscription";
  }
}
/**
 * Payment required to apply the subscription update.
 */
export class PaymentFailed extends PolarClientError<PaymentFailedModel> {
  constructor(
    public readonly statusCode: 402,
    public readonly error: PaymentFailedModel,
  ) {
    super(statusCode, error);
    this.name = "PaymentFailed";
  }
}
/**
 * Customer subscription is already canceled or will be at the end of the period, the user lacks billing permissions, or pausing/resuming is not enabled for the organization.
 */
export class CustomerPortalSubscriptionsUpdate403Error extends PolarClientError<
  | AlreadyCanceledSubscriptionModel
  | PauseResumeNotAllowedModel
  | UpdateSubscriptionPlanNotAllowedModel
  | UpdateSubscriptionSeatsNotAllowedModel
  | UpdateSubscriptionUnitsNotAllowedModel
> {
  constructor(
    public readonly statusCode: 403,
    public readonly error:
      | AlreadyCanceledSubscriptionModel
      | PauseResumeNotAllowedModel
      | UpdateSubscriptionPlanNotAllowedModel
      | UpdateSubscriptionSeatsNotAllowedModel
      | UpdateSubscriptionUnitsNotAllowedModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSubscriptionsUpdate403Error";
  }
}
/**
 * The subscription has no payment method to charge, or is not scheduled to be canceled.
 */
export class CustomerPortalSubscriptionsUpdate409Error extends PolarClientError<
  PaymentMethodRequiredModel | SubscriptionNotScheduledToCancelModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: PaymentMethodRequiredModel | SubscriptionNotScheduledToCancelModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerPortalSubscriptionsUpdate409Error";
  }
}
/**
 * The external customer ID matches customers in several accessible organizations.
 */
export class AmbiguousExternalCustomerID extends PolarClientError<AmbiguousExternalCustomerIDModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AmbiguousExternalCustomerIDModel,
  ) {
    super(statusCode, error);
    this.name = "AmbiguousExternalCustomerID";
  }
}
/**
 * The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
 */
export class CheckoutsUpdate403Error extends PolarClientError<CheckoutForbiddenErrorModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: CheckoutForbiddenErrorModel,
  ) {
    super(statusCode, error);
    this.name = "CheckoutsUpdate403Error";
  }
}
/**
 * The checkout session is expired.
 */
export class ExpiredCheckoutError extends PolarClientError<ExpiredCheckoutErrorModel> {
  constructor(
    public readonly statusCode: 410,
    public readonly error: ExpiredCheckoutErrorModel,
  ) {
    super(statusCode, error);
    this.name = "ExpiredCheckoutError";
  }
}
/**
 * The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
 */
export class CheckoutsClientUpdate403Error extends PolarClientError<CheckoutForbiddenErrorModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: CheckoutForbiddenErrorModel,
  ) {
    super(statusCode, error);
    this.name = "CheckoutsClientUpdate403Error";
  }
}
/**
 * The checkout session is being processed.
 */
export class CheckoutLocked extends PolarClientError<CheckoutLockedModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: CheckoutLockedModel,
  ) {
    super(statusCode, error);
    this.name = "CheckoutLocked";
  }
}
/**
 * The payment failed or the shared payment token was rejected.
 */
export class CheckoutsClientConfirm400Error extends PolarClientError<CheckoutPaymentErrorModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: CheckoutPaymentErrorModel,
  ) {
    super(statusCode, error);
    this.name = "CheckoutsClientConfirm400Error";
  }
}
/**
 * The checkout is expired, the customer already has an active subscription, or the organization is not ready to accept payments.
 */
export class CheckoutsClientConfirm403Error extends PolarClientError<CheckoutForbiddenErrorModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: CheckoutForbiddenErrorModel,
  ) {
    super(statusCode, error);
    this.name = "CheckoutsClientConfirm403Error";
  }
}
/**
 * Conflict
 */
export class SubscriptionsCreate409Error extends PolarClientError<
  AlreadyActiveSubscriptionModel | TrialAlreadyRedeemedModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AlreadyActiveSubscriptionModel | TrialAlreadyRedeemedModel,
  ) {
    super(statusCode, error);
    this.name = "SubscriptionsCreate409Error";
  }
}
/**
 * Subscription is pending an update.
 */
export class SubscriptionLocked extends PolarClientError<SubscriptionLockedModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: SubscriptionLockedModel,
  ) {
    super(statusCode, error);
    this.name = "SubscriptionLocked";
  }
}
/**
 * The charge failed, or requires customer authentication that can't be completed off-session.
 */
export class SubscriptionsUpdate402Error extends PolarClientError<
  PaymentFailedModel | PaymentActionRequiredModel
> {
  constructor(
    public readonly statusCode: 402,
    public readonly error: PaymentFailedModel | PaymentActionRequiredModel,
  ) {
    super(statusCode, error);
    this.name = "SubscriptionsUpdate402Error";
  }
}
/**
 * Subscription is already canceled or will be at the end of the period, is not active, or the organization is not ready to renew subscriptions.
 */
export class SubscriptionsUpdate403Error extends PolarClientError<
  AlreadyCanceledSubscriptionModel | InactiveSubscriptionModel | PaymentNotReadyModel
> {
  constructor(
    public readonly statusCode: 403,
    public readonly error:
      | AlreadyCanceledSubscriptionModel
      | InactiveSubscriptionModel
      | PaymentNotReadyModel,
  ) {
    super(statusCode, error);
    this.name = "SubscriptionsUpdate403Error";
  }
}
/**
 * Subscription is pending an update, or is not scheduled to be canceled.
 */
export class SubscriptionsUpdate409Error extends PolarClientError<
  SubscriptionLockedModel | SubscriptionNotScheduledToCancelModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: SubscriptionLockedModel | SubscriptionNotScheduledToCancelModel,
  ) {
    super(statusCode, error);
    this.name = "SubscriptionsUpdate409Error";
  }
}
/**
 * The external ID matches products in several accessible organizations.
 */
export class AmbiguousExternalProductID extends PolarClientError<AmbiguousExternalProductIDModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AmbiguousExternalProductIDModel,
  ) {
    super(statusCode, error);
    this.name = "AmbiguousExternalProductID";
  }
}
/**
 * Product is in use and cannot be deleted.
 */
export class ProductNotDeletable extends PolarClientError<ProductNotDeletableModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: ProductNotDeletableModel,
  ) {
    super(statusCode, error);
    this.name = "ProductNotDeletable";
  }
}
/**
 * Off-session charges are not enabled for this organization.
 */
export class OffSessionChargesNotEnabled extends PolarClientError<OffSessionChargesNotEnabledModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: OffSessionChargesNotEnabledModel,
  ) {
    super(statusCode, error);
    this.name = "OffSessionChargesNotEnabled";
  }
}
/**
 * The charge failed, or requires customer authentication (e.g. a 3DS challenge) that can't be completed off-session.
 */
export class OrdersFinalize402Error extends PolarClientError<
  PaymentFailedModel | PaymentActionRequiredModel
> {
  constructor(
    public readonly statusCode: 402,
    public readonly error: PaymentFailedModel | PaymentActionRequiredModel,
  ) {
    super(statusCode, error);
    this.name = "OrdersFinalize402Error";
  }
}
/**
 * Off-session charges are not enabled for this organization, or its account can't currently accept payments.
 */
export class OrdersFinalize403Error extends PolarClientError<
  OffSessionChargesNotEnabledModel | OrganizationNotReadyForPaymentsModel
> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: OffSessionChargesNotEnabledModel | OrganizationNotReadyForPaymentsModel,
  ) {
    super(statusCode, error);
    this.name = "OrdersFinalize403Error";
  }
}
/**
 * The order is not in `draft` status.
 */
export class OrderNotDraft extends PolarClientError<OrderNotDraftModel> {
  constructor(
    public readonly statusCode: 412,
    public readonly error: OrderNotDraftModel,
  ) {
    super(statusCode, error);
    this.name = "OrderNotDraft";
  }
}
/**
 * Forbidden
 */
export class CannotCreateOrganizationError extends PolarClientError<CannotCreateOrganizationErrorModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: CannotCreateOrganizationErrorModel,
  ) {
    super(statusCode, error);
    this.name = "CannotCreateOrganizationError";
  }
}
/**
 * You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
 */
export class OrganizationsUpdate403Error extends PolarClientError<
  NotPermittedModel | DisputeAutoAcceptNotEnabledModel
> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationsUpdate403Error";
  }
}
/**
 * Cannot enforce SSO without an enabled connection and a verified domain.
 */
export class OrganizationsUpdate409Error extends PolarClientError<
  SSOEnforcementRequiresConnectionModel | SSORequiresVerifiedDomainModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: SSOEnforcementRequiresConnectionModel | SSORequiresVerifiedDomainModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationsUpdate409Error";
  }
}
/**
 * Several accessible organizations share this external ID.
 */
export class AmbiguousExternalOrganizationID extends PolarClientError<AmbiguousExternalOrganizationIDModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AmbiguousExternalOrganizationIDModel,
  ) {
    super(statusCode, error);
    this.name = "AmbiguousExternalOrganizationID";
  }
}
/**
 * You don't have the permission to update this organization, or dispute auto-accept isn't enabled for it.
 */
export class OrganizationsUpdateExternal403Error extends PolarClientError<
  NotPermittedModel | DisputeAutoAcceptNotEnabledModel
> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: NotPermittedModel | DisputeAutoAcceptNotEnabledModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationsUpdateExternal403Error";
  }
}
/**
 * Several accessible organizations share this external ID, or SSO cannot be enforced without an enabled connection and a verified domain.
 */
export class OrganizationsUpdateExternal409Error extends PolarClientError<
  | SSOEnforcementRequiresConnectionModel
  | SSORequiresVerifiedDomainModel
  | AmbiguousExternalOrganizationIDModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error:
      | SSOEnforcementRequiresConnectionModel
      | SSORequiresVerifiedDomainModel
      | AmbiguousExternalOrganizationIDModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationsUpdateExternal409Error";
  }
}
/**
 * The external_id is already used by a different event, or the external customer ID matches customers in several accessible organizations.
 */
export class CustomerMetersCredits409Error extends PolarClientError<
  CustomerMeterCreditExternalIDConflictModel | AmbiguousExternalCustomerIDModel
> {
  constructor(
    public readonly statusCode: 409,
    public readonly error:
      | CustomerMeterCreditExternalIDConflictModel
      | AmbiguousExternalCustomerIDModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerMetersCredits409Error";
  }
}
/**
 * The credit can't be reversed, or the customer meter is being updated: retry shortly.
 */
export class CustomerMeterCreditNotReversible extends PolarClientError<CustomerMeterCreditNotReversibleModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: CustomerMeterCreditNotReversibleModel,
  ) {
    super(statusCode, error);
    this.name = "CustomerMeterCreditNotReversible";
  }
}
/**
 * The external ID matches meters in several accessible organizations.
 */
export class AmbiguousExternalMeterID extends PolarClientError<AmbiguousExternalMeterIDModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AmbiguousExternalMeterIDModel,
  ) {
    super(statusCode, error);
    this.name = "AmbiguousExternalMeterID";
  }
}
/**
 * The external ID matches benefits in several accessible organizations.
 */
export class AmbiguousExternalBenefitID extends PolarClientError<AmbiguousExternalBenefitIDModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: AmbiguousExternalBenefitIDModel,
  ) {
    super(statusCode, error);
    this.name = "AmbiguousExternalBenefitID";
  }
}
/**
 * Conflict
 */
export class DisputeNotOpenError extends PolarClientError<DisputeNotOpenErrorModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: DisputeNotOpenErrorModel,
  ) {
    super(statusCode, error);
    this.name = "DisputeNotOpenError";
  }
}
/**
 * Order is already fully refunded.
 */
export class RefundedAlready extends PolarClientError<RefundedAlreadyModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: RefundedAlreadyModel,
  ) {
    super(statusCode, error);
    this.name = "RefundedAlready";
  }
}
/**
 * Stripe already refunded the payment at its own expense.
 */
export class RefundPaymentAlreadyRefundedByStripe extends PolarClientError<RefundPaymentAlreadyRefundedByStripeModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: RefundPaymentAlreadyRefundedByStripeModel,
  ) {
    super(statusCode, error);
    this.name = "RefundPaymentAlreadyRefundedByStripe";
  }
}
/**
 * Conflict
 */
export class BenefitGrantAlreadyExists extends PolarClientError<BenefitGrantAlreadyExistsModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: BenefitGrantAlreadyExistsModel,
  ) {
    super(statusCode, error);
    this.name = "BenefitGrantAlreadyExists";
  }
}
/**
 * Hosted portal unavailable.
 */
export class HostedPortalUnavailable extends PolarClientError<HostedPortalUnavailableModel> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: HostedPortalUnavailableModel,
  ) {
    super(statusCode, error);
    this.name = "HostedPortalUnavailable";
  }
}
/**
 * Authentication required
 */
export class CustomerSeatsListSeats401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsListSeats401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerSeatsListSeats403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsListSeats403Error";
  }
}
/**
 * Subscription or order not found
 */
export class CustomerSeatsListSeats404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsListSeats404Error";
  }
}
/**
 * No available seats or customer already has a seat
 */
export class CustomerSeatsAssignSeat400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsAssignSeat400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerSeatsAssignSeat401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsAssignSeat401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerSeatsAssignSeat403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsAssignSeat403Error";
  }
}
/**
 * Subscription, order, or customer not found
 */
export class CustomerSeatsAssignSeat404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsAssignSeat404Error";
  }
}
/**
 * Authentication required
 */
export class CustomerSeatsRevokeSeat401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsRevokeSeat401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerSeatsRevokeSeat403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsRevokeSeat403Error";
  }
}
/**
 * Seat not found
 */
export class CustomerSeatsRevokeSeat404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsRevokeSeat404Error";
  }
}
/**
 * Seat is not pending or already claimed
 */
export class CustomerSeatsResendInvitation400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsResendInvitation400Error";
  }
}
/**
 * Authentication required
 */
export class CustomerSeatsResendInvitation401Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 401,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsResendInvitation401Error";
  }
}
/**
 * Not permitted
 */
export class CustomerSeatsResendInvitation403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsResendInvitation403Error";
  }
}
/**
 * Seat not found
 */
export class CustomerSeatsResendInvitation404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsResendInvitation404Error";
  }
}
/**
 * Invalid or expired invitation token
 */
export class CustomerSeatsGetClaimInfo400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsGetClaimInfo400Error";
  }
}
/**
 * Seat-based pricing not enabled for organization
 */
export class CustomerSeatsGetClaimInfo403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsGetClaimInfo403Error";
  }
}
/**
 * Seat not found
 */
export class CustomerSeatsGetClaimInfo404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsGetClaimInfo404Error";
  }
}
/**
 * Invalid, expired, or already claimed token
 */
export class CustomerSeatsClaimSeat400Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsClaimSeat400Error";
  }
}
/**
 * Seat-based pricing not enabled for organization
 */
export class CustomerSeatsClaimSeat403Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 403,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "CustomerSeatsClaimSeat403Error";
  }
}
/**
 * The domain is already added to this organization.
 */
export class OrganizationDomainAlreadyExists extends PolarClientError<OrganizationDomainAlreadyExistsModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: OrganizationDomainAlreadyExistsModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationDomainAlreadyExists";
  }
}
/**
 * The organization enforces SSO and this is its last verified domain.
 */
export class OrganizationDomainRequiredBySSO extends PolarClientError<OrganizationDomainRequiredBySSOModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: OrganizationDomainRequiredBySSOModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationDomainRequiredBySSO";
  }
}
/**
 * The DNS TXT record was not found.
 */
export class OrganizationDomainVerificationFailed extends PolarClientError<OrganizationDomainVerificationFailedModel> {
  constructor(
    public readonly statusCode: 400,
    public readonly error: OrganizationDomainVerificationFailedModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationDomainVerificationFailed";
  }
}
/**
 * Another organization already verified the domain.
 */
export class OrganizationDomainVerifiedElsewhere extends PolarClientError<OrganizationDomainVerifiedElsewhereModel> {
  constructor(
    public readonly statusCode: 409,
    public readonly error: OrganizationDomainVerifiedElsewhereModel,
  ) {
    super(statusCode, error);
    this.name = "OrganizationDomainVerifiedElsewhere";
  }
}
/**
 * Not Found
 */
export class EventTypesUpdate404Error extends PolarClientError<null> {
  constructor(
    public readonly statusCode: 404,
    public readonly error: null,
  ) {
    super(statusCode, error);
    this.name = "EventTypesUpdate404Error";
  }
}
