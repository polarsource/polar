import { describe, expect, test } from 'vitest'
import type { ConfigIssue, LoadedConfig } from '@/schemas/BillingConfig'
import { formatProblems } from '@/utils/billing-config/problems'
import { stripAnsi } from '@/utils/test-utils/cli'

const generated: LoadedConfig = {
  file: 'polar.config.ts',
  source: '{\n  "meters": []\n}',
  input: { meters: [] },
  generated: true,
}

const warning: ConfigIssue = {
  severity: 'warning',
  code: 'unknown_event',
  path: 'meters.tool_calls.filter.clauses.0.value',
  message: 'No events with this name have been received yet.',
  got: '"tool_call"',
}

const locked: ConfigIssue = {
  severity: 'error',
  code: 'meter_locked',
  path: 'meters.tool_calls.filter',
  message: 'Locked',
}

const invalid: ConfigIssue = {
  severity: 'error',
  code: 'string_type',
  path: 'meters.tool_calls.name',
  message: 'Input should be a valid string',
  got: '1',
}

describe('formatProblems for a generated config', () => {
  test('names the file and the keyed path instead of framing generated JSON', () => {
    const output = stripAnsi(formatProblems(generated, [warning, locked]))
    expect(output).toBe(
      [
        '  Warning: No events named "tool_call" have been received yet',
        '    at polar.config.ts › meters.tool_calls.filter.clauses.0.value',
        '  help: The meter counts events with this name, so it stays at zero until your app sends one. Fine for a new event; if the name looks wrong, compare it with polar events list_names.',
        '',
        '  Error: Cannot change "filter" of meters.tool_calls',
        '    at polar.config.ts › meters.tool_calls.filter',
      ].join('\n'),
    )
  })

  test('asks whether a close name was meant', () => {
    const output = stripAnsi(
      formatProblems(generated, [
        { ...warning, got: '"tool_cal"', suggestion: 'tool_call' },
        {
          severity: 'error',
          code: 'unknown_reference',
          path: 'benefits.included.meter_id',
          message: 'No meter in this config has this external_id.',
          got: '"tool-call"',
          suggestion: 'tool-calls',
        },
      ]),
    )

    expect(output).toContain(
      'help: Did you mean "tool_call"? The meter stays at zero until your app sends an event with this exact name.',
    )
    expect(output).toContain('Error: Unknown meter "tool-call"')
    expect(output).toContain('help: Did you mean "tool-calls"?')
  })

  test('shows the offending value when there is no frame to point at', () => {
    const output = stripAnsi(formatProblems(generated, [invalid]))
    expect(output).toContain(
      'Invalid value for "name" at meters.tool_calls.name',
    )
    expect(output).toContain('at polar.config.ts › meters.tool_calls.name')
    expect(output).toContain('help: Got 1.')
  })

  test('treats a code named like a built-in object property as unknown', () => {
    const output = stripAnsi(
      formatProblems(generated, [{ ...invalid, code: 'constructor' }]),
    )
    expect(output).toContain(
      'Invalid value for "name" at meters.tool_calls.name',
    )
  })

  test('shows the missing currency message', () => {
    const missing: ConfigIssue = {
      severity: 'error',
      code: 'missing_currency',
      path: 'products.pack.prices',
      message:
        "The product must have a price in the organization's default currency, EUR.",
    }
    const output = stripAnsi(formatProblems(generated, [missing]))
    expect(output).toContain(
      "Error: The product must have a price in the organization's default currency, EUR.",
    )
  })
})

describe('formatProblems for a new version ID', () => {
  const issue: ConfigIssue = {
    severity: 'warning',
    code: 'new_version_id',
    path: 'products.pro',
    message:
      'Publishing gives products.pro a new ID. Code that stores its current ID stops working: a checkout with it fails with "Product is no longer sold". With API version 2027-01, use the external ID "pro" instead of p-1.',
    cause: 'price changed',
  }

  test('heads with the entry and explains the consequence as help', () => {
    expect(stripAnsi(formatProblems(generated, [issue]))).toBe(
      [
        '  Warning: products.pro gets a new ID when published',
        '    at polar.config.ts › products.pro',
        '  help: Code that stores its current ID stops working: a checkout with it fails with "Product is no longer sold". With API version 2027-01, use the external ID "pro" instead of p-1.',
      ].join('\n'),
    )
  })

  test('labels the change that causes it', () => {
    const config: LoadedConfig = {
      file: 'polar.json',
      source: '{\n  "price_amount": 2500\n}',
      input: {},
      generated: false,
    }
    const output = stripAnsi(
      formatProblems(config, [
        { ...issue, location: { line: 2, column: 19, length: 4 } },
      ]),
    )
    expect(output).toContain('"price_amount": 2500')
    expect(output).toContain('price changed')
  })
})
