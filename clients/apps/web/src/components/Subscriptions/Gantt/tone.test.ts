import { describe, expect, it } from 'vitest'
import { getGanttTone } from './tone'

const subscription = (
  overrides: Partial<Parameters<typeof getGanttTone>[0]> = {},
): Parameters<typeof getGanttTone>[0] => ({
  status: 'active',
  ended_at: null,
  ends_at: null,
  pause_at_period_end: false,
  ...overrides,
})

describe('getGanttTone', () => {
  it('keeps a renewing subscription neutral', () => {
    expect(getGanttTone(subscription())).toBe('neutral')
  })

  it('flags a past due subscription as danger', () => {
    expect(getGanttTone(subscription({ status: 'past_due' }))).toBe('danger')
  })

  it('flags a subscription that is winding down as warning', () => {
    expect(
      getGanttTone(subscription({ ends_at: '2026-07-10T00:00:00Z' })),
    ).toBe('warning')
  })

  it('flags a trial that ran out unpaid as warning', () => {
    expect(
      getGanttTone(
        subscription({
          status: 'trial_ended',
          ends_at: '2026-07-10T00:00:00Z',
        }),
      ),
    ).toBe('warning')
  })

  it('keeps an ended subscription neutral', () => {
    expect(
      getGanttTone(
        subscription({ status: 'canceled', ended_at: '2026-07-10T00:00:00Z' }),
      ),
    ).toBe('neutral')
  })
})
