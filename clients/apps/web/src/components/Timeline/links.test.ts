import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { resolveTimelineEventHref } from './links'

const event = {
  id: 'event',
  source: 'system',
  name: 'balance.dispute',
  metadata: { dispute_id: 'dispute', order_id: 'order' },
} as unknown as schemas['Event']

describe('resolveTimelineEventHref', () => {
  it('links a dispute event to the dispute for members who can view it', () => {
    expect(resolveTimelineEventHref(event, 'acme', true)).toBe(
      '/dashboard/acme/sales/disputes/dispute',
    )
  })

  it('links a dispute event to its order for other members', () => {
    expect(resolveTimelineEventHref(event, 'acme', false)).toBe(
      '/dashboard/acme/sales/order',
    )
  })
})
