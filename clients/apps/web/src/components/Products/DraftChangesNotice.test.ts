import { describe, expect, it } from 'vitest'
import { draftChangesSummary } from './DraftChangesNotice'

const counts = (
  added_count: number,
  changed_count: number,
  removed_count: number,
) => ({ added_count, changed_count, removed_count })

describe('draftChangesSummary', () => {
  it('lists each kind of change', () => {
    expect(draftChangesSummary(counts(1, 2, 3), 'products')).toBe(
      '1 new, 2 changed and 3 removed products',
    )
  })

  it('uses the singular for one', () => {
    expect(draftChangesSummary(counts(0, 1, 0), 'meters')).toBe(
      '1 changed meter',
    )
  })

  it('returns null when nothing changed', () => {
    expect(draftChangesSummary(counts(0, 0, 0), 'benefits')).toBeNull()
  })
})
