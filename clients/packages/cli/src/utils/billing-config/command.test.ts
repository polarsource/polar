import { describe, expect, test } from 'vitest'
import { configCommand } from '@/utils/billing-config/command'

describe('configCommand', () => {
  test('leaves plain paths unquoted', () => {
    expect(
      configCommand('draft', { file: 'config/billing.ts', org: 'acme' }),
    ).toBe('polar config draft config/billing.ts --org acme')
  })

  test('quotes paths a shell would split or interpret', () => {
    expect(configCommand('draft', { file: "my team's config.json" })).toBe(
      `polar config draft 'my team'\\''s config.json'`,
    )
  })
})
