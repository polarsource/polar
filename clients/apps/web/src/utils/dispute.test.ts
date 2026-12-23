import { describe, expect, it } from 'vitest'
import { getDisputeResponseDeadline, getDisputeResponseIds } from './dispute'

const now = new Date('2026-12-21T12:00:00Z')

const dueIn = (days: number, past_due = false) => ({
  evidence_due_by: new Date(now.getTime() + days * 86_400_000).toISOString(),
  past_due,
})

describe('getDisputeResponseDeadline', () => {
  it.each([
    [9, 'info'],
    [7, 'warning'],
    [4, 'warning'],
    [3, 'danger'],
    [0.1, 'danger'],
  ])('is %s days out: %s', (days, urgency) => {
    const deadline = getDisputeResponseDeadline([dueIn(days)], now)

    expect(deadline.urgency).toBe(urgency)
    expect(deadline.overdue).toBe(false)
  })

  it('uses the earliest deadline of several disputes', () => {
    const deadline = getDisputeResponseDeadline([dueIn(12), dueIn(1)], now)

    expect(deadline.urgency).toBe('danger')
    expect(deadline.daysLeft).toBe(1)
  })

  it.each([[[dueIn(5, true)]], [[dueIn(-1)]]])(
    'is overdue once a deadline has passed',
    (disputes) => {
      const deadline = getDisputeResponseDeadline(disputes, now)

      expect(deadline.urgency).toBe('danger')
      expect(deadline.overdue).toBe(true)
    },
  )

  it('stays calm without a known deadline', () => {
    const deadline = getDisputeResponseDeadline(
      [{ evidence_due_by: null, past_due: false }],
      now,
    )

    expect(deadline).toEqual({
      urgency: 'info',
      dueBy: null,
      daysLeft: null,
      overdue: false,
    })
  })
})

describe('getDisputeResponseIds', () => {
  it('finds one response for each time the case was opened', () => {
    const message = (
      id: string,
      author_kind: 'merchant' | 'platform' | 'system',
      type: 'chat' | 'opened' | 'closed' = 'chat',
    ) => ({
      id,
      type,
      author_kind,
      body: null,
      created_at: '2026-12-21T12:00:00Z',
      modified_at: null,
    })

    expect(
      getDisputeResponseIds({
        messages: [
          message('opened', 'system', 'opened'),
          message('response', 'merchant'),
          message('question', 'platform'),
          message('answer', 'merchant'),
          message('closed', 'system', 'closed'),
          message('reopened', 'system', 'opened'),
          message('second-response', 'merchant'),
        ],
      }),
    ).toEqual(['response', 'second-response'])
  })
})
