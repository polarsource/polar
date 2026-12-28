import { AuthContext } from '@/providers/auth'
import { renderWithProviders } from '@/test-utils/render'
import { schemas } from '@polar-sh/client'
import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useGeneralRoutes } from './navigation'

vi.mock('next/navigation', async (importOriginal) => ({
  ...(await importOriginal<typeof import('next/navigation')>()),
  usePathname: () => '/dashboard/acme',
}))

const organization = { id: 'org', slug: 'acme' } as schemas['Organization']

const SalesRoutes = () => {
  const sales = useGeneralRoutes(organization).find(
    ({ id }) => id === 'org-sales',
  )
  return <p>{sales?.subs?.map(({ title }) => title).join(', ')}</p>
}

const renderSalesRoutes = (permissions: schemas['OrganizationPermission'][]) =>
  renderWithProviders(
    <AuthContext
      value={
        {
          id: 'user',
          organizations: [{ ...organization, permissions }],
        } as unknown as schemas['UserRead']
      }
    >
      <SalesRoutes />
    </AuthContext>,
  )

describe('useGeneralRoutes', () => {
  it('shows Disputes to members who can manage the organization', () => {
    renderSalesRoutes(['sales:read', 'sales:manage', 'organization:manage'])

    expect(
      screen.getByText('Orders, Subscriptions, Checkouts, Disputes'),
    ).toBeInTheDocument()
  })

  it('hides Disputes from other members', () => {
    renderSalesRoutes(['sales:read', 'sales:manage'])

    expect(
      screen.getByText('Orders, Subscriptions, Checkouts'),
    ).toBeInTheDocument()
  })
})
