import { describe, expect, it, vi } from 'vitest'

const { mockCustomerSessionCreate } = vi.hoisted(() => ({
  mockCustomerSessionCreate: vi.fn(),
}))

vi.mock('@polar-sh/sdk/2026-10', () => ({
  createPolarCore: vi.fn(() => ({})),
}))

vi.mock('@polar-sh/sdk/2026-10/services/customer_sessions', () => ({
  createCustomerSessions: () => mockCustomerSessionCreate,
}))

vi.mock('h3', async () => ({
  ...(await vi.importActual<typeof import('h3')>('h3')),
  sendRedirect: vi.fn(),
}))

import { createEvent } from 'h3'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { CustomerPortal } from '../src/runtime/server/customerPortalHandler'

describe('CustomerPortal', () => {
  it.each([
    ['getMemberId', 'member_id'],
    ['getExternalMemberId', 'external_member_id'],
  ] as const)('should name the member from %s', async (option, field) => {
    mockCustomerSessionCreate.mockResolvedValue({
      customer_portal_url: 'https://polar.sh/portal/session_123',
    })

    const portal = CustomerPortal({
      accessToken: 'test-token',
      getCustomerId: vi.fn().mockResolvedValue('cust_123'),
      [option]: vi.fn().mockResolvedValue('member_123'),
    })

    await portal(
      createEvent(
        { method: 'GET', url: '/portal', headers: {} } as IncomingMessage,
        {} as ServerResponse,
      ),
    )

    expect(mockCustomerSessionCreate).toHaveBeenCalledWith({
      customer_id: 'cust_123',
      [field]: 'member_123',
      return_url: undefined,
    })
  })
})
