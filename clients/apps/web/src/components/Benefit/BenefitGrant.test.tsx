import { renderWithProviders } from '@/test-utils/render'
import { API_URL, server } from '@/test-utils/server'
import { createClient, type schemas } from '@polar-sh/client'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { BenefitGrant } from './BenefitGrant'

const sessionURL = `${API_URL}/v1/customer-portal/customer-session/user`
const viewer = {
  customer_id: 'customer',
  member_id: 'member',
  email: 'member@example.com',
  oauth_accounts: {},
}

function renderGrant(
  type: 'github_repository' | 'discord' | 'slack_shared_channel',
  memberId: string | null = null,
  accounts?: schemas['CustomerBenefitGrantMember']['oauth_accounts'],
) {
  const grant = {
    id: 'grant',
    customer_id: 'customer',
    customer: {
      id: 'customer',
      type: memberId ? 'team' : 'individual',
      locale: null,
    },
    member_id: memberId,
    member: accounts ? { id: memberId, oauth_accounts: accounts } : null,
    benefit: { type, description: 'Benefit', properties: {} },
    properties: {},
  } as schemas['CustomerBenefitGrant']

  return renderWithProviders(
    <BenefitGrant
      api={createClient(API_URL, 'session')}
      benefitGrant={grant}
    />,
  )
}

describe('Benefit grants with a customer summary', () => {
  it.each([
    ['github_repository', 'github'],
    ['discord', 'discord'],
  ] as const)(
    'offers the signed-in customer’s %s account',
    async (type, platform) => {
      server.use(
        http.get(sessionURL, () =>
          HttpResponse.json({
            ...viewer,
            member_id: null,
            oauth_accounts: {
              [`${platform}:123`]: {
                account_id: '123',
                account_username: 'viewer',
              },
            },
          }),
        ),
      )

      renderGrant(type)

      expect(await screen.findByRole('combobox')).toBeInTheDocument()
    },
  )

  it('uses the member’s linked account when the grant is assigned to a member', async () => {
    server.use(http.get(sessionURL, () => HttpResponse.json(viewer)))

    renderGrant('discord', 'member', {
      'discord:456': { account_id: '456', account_username: 'assigned' },
    })

    expect(await screen.findByRole('combobox')).toBeInTheDocument()
  })

  it('prefills a Slack invitation with the signed-in member’s email', async () => {
    server.use(http.get(sessionURL, () => HttpResponse.json(viewer)))

    renderGrant('slack_shared_channel', 'member')

    expect(await screen.findByDisplayValue(viewer.email)).toBeInTheDocument()
  })

  it('preserves a manually entered email while the session loads', async () => {
    let resolve!: () => void
    const promise = new Promise<void>((done) => {
      resolve = done
    })
    server.use(
      http.get(sessionURL, async () => {
        await promise
        return HttpResponse.json(viewer)
      }),
    )

    const { queryClient } = renderGrant('slack_shared_channel', 'member')
    const email = screen.getByRole('textbox')
    fireEvent.change(email, { target: { value: 'manual@example.com' } })
    resolve()
    await waitFor(() => expect(queryClient.isFetching()).toBe(0))

    expect(email).toHaveValue('manual@example.com')
  })
})
