export type Audience = 'buyer' | 'prospect' | 'merchant'

export interface AudienceOption {
  value: Audience
  title: string
  description: string
}

export const AUDIENCES: AudienceOption[] = [
  {
    value: 'buyer',
    title: 'I bought something',
    description:
      'Help with a purchase, a subscription or a charge from a store that sells with Polar.',
  },
  {
    value: 'prospect',
    title: 'I want to sell on Polar',
    description:
      'Check whether your product is a fit, or talk to sales about larger volumes.',
  },
  {
    value: 'merchant',
    title: 'I already sell on Polar',
    description:
      'Support for your Polar account: payouts, payments, integration and account reviews.',
  },
]

export const parseAudience = (
  value: string | null,
): { audience: Audience | null; showSalesForm: boolean } => {
  if (value === 'sales') {
    return { audience: 'prospect', showSalesForm: true }
  }
  const match = AUDIENCES.find((option) => option.value === value)
  return { audience: match?.value ?? null, showSalesForm: false }
}
