import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { llmTokenRows } from './llmTokenRows'

const base: schemas['LLMMetadata'] = {
  vendor: 'anthropic',
  model: 'claude',
  input_tokens: 1000,
  output_tokens: 300,
  total_tokens: 1300,
}

describe('llmTokenRows', () => {
  it('breaks input and output down when the provider reports it', () => {
    expect(
      llmTokenRows({
        ...base,
        uncached_input_tokens: 100,
        cache_read_input_tokens: 600,
        cache_write_input_tokens: 300,
        cache_write_1h_input_tokens: 200,
        cached_input_tokens: 600,
        reasoning_output_tokens: 120,
      }),
    ).toEqual([
      { label: 'Input', tokens: 1000, level: 0 },
      { label: 'Uncached', tokens: 100, level: 1 },
      { label: 'Cache read', tokens: 600, level: 1 },
      { label: 'Cache write', tokens: 300, level: 1 },
      { label: '1 hour', tokens: 200, level: 2 },
      { label: 'Output', tokens: 300, level: 0 },
      { label: 'Reasoning', tokens: 120, level: 1 },
      { label: 'Total', tokens: 1300, level: 0 },
    ])
  })

  it('skips missing and zero breakdown fields without falling back to Cached', () => {
    expect(
      llmTokenRows({
        ...base,
        uncached_input_tokens: 1000,
        cache_read_input_tokens: 0,
        cache_write_1h_input_tokens: 0,
        cached_input_tokens: 0,
      }).map((row) => row.label),
    ).toEqual(['Input', 'Uncached', 'Output', 'Total'])
  })

  it('shows Cached for events that only have the old fields', () => {
    expect(llmTokenRows({ ...base, cached_input_tokens: 400 })).toEqual([
      { label: 'Input', tokens: 1000, level: 0 },
      { label: 'Cached', tokens: 400, level: 1 },
      { label: 'Output', tokens: 300, level: 0 },
      { label: 'Total', tokens: 1300, level: 0 },
    ])
    expect(
      llmTokenRows({ ...base, cached_input_tokens: 0 }).map((row) => row.label),
    ).toEqual(['Input', 'Output', 'Total'])
  })
})
