import { enums, schemas } from '@polar-sh/client'

export type Scope = schemas['FederationPolicyScope']

export interface ScopeResource {
  key: string
  label: string
  read?: Scope
  write?: Scope
}

const humanize = (key: string) =>
  key
    .split('_')
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(' ')

const RESOURCES: ScopeResource[] = Object.values(
  enums.federationPolicyScopeValues.reduce<Record<string, ScopeResource>>(
    (byKey, scope) => {
      const [key, access] = scope.split(':')
      byKey[key] ??= { key, label: humanize(key) }
      if (access === 'read') byKey[key].read = scope
      if (access === 'write') byKey[key].write = scope
      return byKey
    },
    {},
  ),
).sort((a, b) => a.label.localeCompare(b.label))

const AREAS = [
  { label: 'Usage', keys: ['events', 'meters', 'customer_meters', 'metrics'] },
  {
    label: 'Catalog',
    keys: [
      'products',
      'benefits',
      'catalogs',
      'discounts',
      'custom_fields',
      'checkout_links',
      'license_keys',
      'files',
    ],
  },
  {
    label: 'Customers',
    keys: [
      'customers',
      'members',
      'customer_seats',
      'customer_sessions',
      'member_sessions',
      'customer_portal',
      'wallets',
    ],
  },
  {
    label: 'Sales',
    keys: [
      'checkouts',
      'orders',
      'subscriptions',
      'refunds',
      'payments',
      'disputes',
      'transactions',
      'payouts',
    ],
  },
]

const grouped = new Set(AREAS.flatMap((area) => area.keys))

export const SCOPE_AREAS: { label: string; resources: ScopeResource[] }[] = [
  ...AREAS.map((area) => ({
    label: area.label,
    resources: area.keys.flatMap(
      (key) => RESOURCES.find((resource) => resource.key === key) ?? [],
    ),
  })),
  {
    label: 'Organization',
    resources: RESOURCES.filter((resource) => !grouped.has(resource.key)),
  },
]

export const ALL_SCOPES = RESOURCES.flatMap((resource) =>
  [resource.read, resource.write].filter((scope): scope is Scope => !!scope),
)

const isRead = (scope: string) => scope.endsWith(':read')

export const formatScopes = (scopes: string[]) => {
  if (ALL_SCOPES.every((scope) => scopes.includes(scope))) return 'All scopes'
  const readOnly = scopes.every(isRead)
  if (
    readOnly &&
    ALL_SCOPES.filter(isRead).every((scope) => scopes.includes(scope))
  ) {
    return 'All read scopes'
  }
  return `${scopes.length} ${readOnly ? 'read ' : ''}${scopes.length === 1 ? 'scope' : 'scopes'}`
}

const scopesOf = (resources: ScopeResource[], access: 'read' | 'write') =>
  resources.flatMap((resource) => resource[access] ?? [])

export const hasAccess = (resource: ScopeResource, value: Scope[]) =>
  [resource.read, resource.write].some(
    (scope) => scope && value.includes(scope),
  )

export const isAreaOn = (
  resources: ScopeResource[],
  access: 'read' | 'write',
  value: Scope[],
) => scopesOf(resources, access).every((scope) => value.includes(scope))

// Write implies read: turning write on adds read, turning read off drops write.
export const toggleAccess = (
  value: Scope[],
  resources: ScopeResource[],
  access: 'read' | 'write',
): Scope[] => {
  const reads = scopesOf(resources, 'read')
  const writes = scopesOf(resources, 'write')
  if (isAreaOn(resources, access, value)) {
    const drop = access === 'read' ? [...reads, ...writes] : writes
    return value.filter((scope) => !drop.includes(scope))
  }
  const add = access === 'write' ? [...reads, ...writes] : reads
  return [...new Set([...value, ...add])]
}
