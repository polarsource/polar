import { schemas } from '@polar-sh/client'

type Scope = schemas['MerchantMigrationImportScope']
type Source = schemas['MerchantMigrationSourcePlatform']
type ScopeEntity = schemas['MerchantMigrationImportScopeCount']['entity']

export interface ScopeOption {
  value: Scope
  title: string
  description: string
}

export const scopeOptions = (source: Source): ScopeOption[] => [
  {
    value: 'subscriptions',
    title: 'Subscriptions only',
    description:
      'The products and customers your active subscriptions use, and discounts for subscription products.',
  },
  {
    value: 'everything',
    title: 'Everything',
    description:
      source === 'lemon_squeezy'
        ? 'Also one-time and lifetime products, customers who never subscribed, and discounts for one-time products.'
        : 'Also one-time products, customers who never subscribed, and discounts for one-time products.',
  },
]

export const SCOPE_ENTITY_LABELS: Record<ScopeEntity, string> = {
  products: 'Products',
  customers: 'Customers',
  discounts: 'Discounts',
}

export const extraLabel = (entity: ScopeEntity, source: Source): string => {
  switch (entity) {
    case 'products':
      return source === 'lemon_squeezy' ? 'one-time & lifetime' : 'one-time'
    case 'customers':
      return 'without a subscription'
    case 'discounts':
      return 'for one-time products'
  }
}

type ScopeNoteIcon = 'info' | 'merge' | 'buyers'

export interface ScopeNote {
  icon: ScopeNoteIcon
  title: string
  body: string
}

export const SCOPE_NOTES: Partial<Record<Source, ScopeNote[]>> = {
  stripe: [
    {
      icon: 'info',
      title: 'Only catalog prices count',
      body: 'A one-time price comes over when it and its product are active. Prices made on the fly by Checkout Sessions or invoices stay in Stripe.',
    },
    {
      icon: 'merge',
      title: 'Identical prices are merged',
      body: 'Prices with the same amount in one currency become one Polar price. A product sold both as a subscription and one-time becomes two Polar products.',
    },
  ],
  lemon_squeezy: [
    {
      icon: 'merge',
      title: 'Identical benefits are merged',
      body: 'Variants with the same files, links or license key settings share one benefit on Polar.',
    },
    {
      icon: 'buyers',
      title: 'Past buyers keep what they bought',
      body: 'Customers of one-time products get their license keys and files on Polar, with the same keys.',
    },
  ],
}

export const itemCount = (count: number): string =>
  `${new Intl.NumberFormat('en-US').format(count)} ${count === 1 ? 'item' : 'items'}`
