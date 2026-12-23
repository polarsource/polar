import { schemas } from '@polar-sh/client'
import type { AlertVariant, StatusColor } from '@polar-sh/orbit'
import { differenceInCalendarDays, min } from 'date-fns'

export const DisputeStatusDisplayTitle: Record<
  schemas['DisputeStatus'],
  string
> = {
  prevented: 'Prevented',
  early_warning: 'Early Warning',
  needs_response: 'Needs Response',
  under_review: 'Under Review',
  won: 'Won',
  lost: 'Lost',
}

export const DisputeStatusDisplayColor: Record<
  schemas['DisputeStatus'],
  StatusColor
> = {
  prevented: 'green',
  early_warning: 'yellow',
  needs_response: 'yellow',
  under_review: 'yellow',
  won: 'green',
  lost: 'red',
}

export type DisputeStatusFilter = schemas['DisputeStatus'] | 'any'

export const disputeStatusValues = Object.keys(
  DisputeStatusDisplayTitle,
) as schemas['DisputeStatus'][]

// A dispute stays `needs_response` until Polar submits to the bank, so once the
// merchant has responded it is shown and filtered as under review.
export const getDisputeStatusParams = (status: DisputeStatusFilter) => {
  switch (status) {
    case 'any':
      return {}
    case 'needs_response':
      return { dispute_status: status, merchant_responded: false }
    case 'under_review':
      return {
        dispute_status: ['needs_response' as const, status],
        merchant_responded: true,
      }
    default:
      return { dispute_status: status }
  }
}

export const getDisputeDisplayStatus = (
  dispute: schemas['Dispute'],
  merchantResponded: boolean,
): { title: string; color: StatusColor } => {
  const status =
    dispute.status === 'needs_response' && merchantResponded
      ? 'under_review'
      : dispute.status
  return {
    title: DisputeStatusDisplayTitle[status],
    color: DisputeStatusDisplayColor[status],
  }
}

export const DisputeReasonDisplay: Record<string, string> = {
  bank_cannot_process: 'Bank cannot process',
  check_returned: 'Check returned',
  credit_not_processed: 'Credit not processed',
  customer_initiated: 'Customer initiated',
  debit_not_authorized: 'Debit not authorized',
  duplicate: 'Duplicate',
  fraudulent: 'Fraudulent',
  general: 'General',
  incorrect_account_details: 'Incorrect account details',
  insufficient_funds: 'Insufficient funds',
  product_not_received: 'Product not received',
  product_unacceptable: 'Product unacceptable',
  subscription_canceled: 'Subscription canceled',
  unrecognized: 'Unrecognized',
}

export const getDisputeReasonDisplay = (reason: string | null): string =>
  reason ? (DisputeReasonDisplay[reason] ?? reason.replace(/_/g, ' ')) : '—'

export const DisputeReasonExplanation: Record<string, string> = {
  fraudulent:
    "The cardholder told their bank they didn't authorize this payment.",
  unrecognized:
    "The account owner doesn't recognize the payment appearing on their account statement.",
  duplicate:
    'The customer says they were charged more than once for the same purchase.',
  product_not_received:
    'The customer says they never received the product or service.',
  product_unacceptable:
    "The customer says the product or service wasn't as described or was defective.",
  subscription_canceled:
    'The customer says they were charged after canceling their subscription.',
  credit_not_processed:
    'The customer says a refund they were owed was never processed.',
}

export const getDisputeReasonExplanation = (reason: string | null): string =>
  (reason ? DisputeReasonExplanation[reason] : undefined) ??
  'The customer disputed this payment with their bank.'

type DisputeEvidenceField = schemas['DisputeEvidenceField']

export type DisputeEvidenceSection =
  | 'messages'
  | 'usage'
  | 'refund'
  | 'cancellation'
  | 'duplicate'

export const DisputeEvidenceSectionTitle: Record<
  DisputeEvidenceSection,
  string
> = {
  messages: 'Messages with the customer',
  usage: 'Product usage',
  refund: 'Refund policy',
  cancellation: 'Cancellation policy',
  duplicate: 'The other payment',
}

// Reasons where Stripe marks customer communication as high impact.
export const HIGH_IMPACT_MESSAGES_REASONS: (string | null)[] = [
  'credit_not_processed',
  'fraudulent',
  'product_unacceptable',
  'subscription_canceled',
]

type DisputeEvidenceCopyByField = Partial<
  Record<DisputeEvidenceField, { title: string; description: string }>
>

export const DisputeEvidenceCopyBySection: Record<
  DisputeEvidenceSection,
  DisputeEvidenceCopyByField
> = {
  messages: {
    customer_communication: {
      title: 'Emails or chats with the customer',
      description:
        'Show what the customer told you about this purchase. Combine several screenshots into one PDF.',
    },
  },
  usage: {
    access_activity_log: {
      title: 'Access and usage logs',
      description:
        'Logs showing the customer signed in to, downloaded or used the product after paying. Include dates, times and IP addresses if you have them.',
    },
  },
  refund: {
    refund_policy: {
      title: 'Refund policy',
      description:
        'Your refund policy as the customer saw it, as a PDF or screenshot.',
    },
    refund_policy_disclosure: {
      title: 'How the customer saw the refund policy',
      description: 'Where and when the policy was shown before the purchase.',
    },
    refund_refusal_explanation: {
      title: "Why the customer isn't owed a refund",
      description:
        'Tell us if the purchase was non-refundable, the refund window had passed, or you already refunded it.',
    },
  },
  cancellation: {
    cancellation_policy: {
      title: 'Cancellation policy',
      description:
        'Your cancellation policy as the customer saw it, as a PDF or screenshot.',
    },
    cancellation_policy_disclosure: {
      title: 'How the customer saw the cancellation policy',
      description: 'Where and when the policy was shown before the purchase.',
    },
    cancellation_rebuttal: {
      title: 'Why the subscription was still active',
      description:
        'Tell us if the customer never canceled, canceled too late, or kept using the product after canceling.',
    },
  },
  duplicate: {
    duplicate_charge_explanation: {
      title: 'How the two payments differ',
      description:
        'Explain what each payment was for, and include the ID of the other order.',
    },
    duplicate_charge_documentation: {
      title: 'Proof of the other payment',
      description:
        'A receipt or invoice for the other payment, showing it was a separate purchase.',
    },
  },
}

export const DisputeEvidenceCopy: DisputeEvidenceCopyByField = Object.assign(
  {},
  ...Object.values(DisputeEvidenceCopyBySection),
)

export const DisputePolarEvidenceLabel: Partial<
  Record<DisputeEvidenceField, string>
> = {
  customer_name: 'customer name',
  customer_email_address: 'customer email',
  customer_purchase_ip: 'IP address at purchase',
  product_description: 'product description',
}

// The merchant responds once each time the case is opened.
export const getDisputeResponseIds = (
  thread: Pick<schemas['SupportCaseThread'], 'messages'> | undefined,
): string[] => {
  const ids: string[] = []
  let responded = false
  for (const { id, type, author_kind } of thread?.messages ?? []) {
    if (type === 'opened') {
      responded = false
    } else if (author_kind === 'merchant' && !responded) {
      responded = true
      ids.push(id)
    }
  }
  return ids
}

// What was said after the merchant's response, which has its own place.
export const getDisputeChatMessages = (
  thread: schemas['SupportCaseThread'] | undefined,
) => {
  const responseIds = getDisputeResponseIds(thread)
  return (thread?.messages ?? []).filter(
    ({ id, type, author_kind }) =>
      type === 'chat' && author_kind !== 'system' && !responseIds.includes(id),
  )
}

const RESPONSE_WARNING_DAYS = 7
const RESPONSE_DANGER_DAYS = 3

export interface DisputeResponseDeadline {
  urgency: AlertVariant
  dueBy: Date | null
  daysLeft: number | null
  overdue: boolean
}

export const getDisputeResponseDeadline = (
  disputes: Pick<schemas['Dispute'], 'evidence_due_by' | 'past_due'>[],
  now: Date,
): DisputeResponseDeadline => {
  const dueDates = disputes.flatMap(({ evidence_due_by }) =>
    evidence_due_by ? [new Date(evidence_due_by)] : [],
  )
  const dueBy = dueDates.length > 0 ? min(dueDates) : null
  const daysLeft = dueBy ? differenceInCalendarDays(dueBy, now) : null
  const overdue =
    disputes.some(({ past_due }) => past_due) || (dueBy !== null && dueBy < now)

  if (overdue || (daysLeft !== null && daysLeft <= RESPONSE_DANGER_DAYS)) {
    return { urgency: 'danger', dueBy, daysLeft, overdue }
  }
  if (daysLeft !== null && daysLeft <= RESPONSE_WARNING_DAYS) {
    return { urgency: 'warning', dueBy, daysLeft, overdue }
  }
  return { urgency: 'info', dueBy, daysLeft, overdue }
}
