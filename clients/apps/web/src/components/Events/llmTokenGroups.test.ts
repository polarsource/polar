import { schemas } from '@polar-sh/client'
import { describe, expect, it } from 'vitest'
import { llmTokenGroups } from './llmTokenGroups'

const base: schemas['LLMMetadata'] = {
  vendor: 'anthropic',
  model: 'claude',
  input_tokens: 1000,
  output_tokens: 300,
  total_tokens: 1300,
}

describe('llmTokenGroups', () => {
  it('breaks input and output down when the provider reports it', () => {
    expect(
      llmTokenGroups({
        ...base,
        uncached_input_tokens: 100,
        cache_read_input_tokens: 600,
        cache_write_input_tokens: 300,
        cache_write_1h_input_tokens: 200,
        cached_input_tokens: 600,
        reasoning_output_tokens: 120,
      }),
    ).toEqual([
      {
        label: 'Input',
        tokens: 1000,
        breakdown: [
          { label: 'Uncached', tokens: 100 },
          { label: 'Cache read', tokens: 600 },
          { label: 'Cache write', tokens: 300 },
          { label: '1h write', tokens: 200 },
        ],
      },
      {
        label: 'Output',
        tokens: 300,
        breakdown: [{ label: 'Reasoning', tokens: 120 }],
      },
      { label: 'Total', tokens: 1300, breakdown: [] },
    ])
  })

  it('skips missing and zero breakdown fields without falling back to Cached', () => {
    const [input, output] = llmTokenGroups({
      ...base,
      uncached_input_tokens: 1000,
      cache_read_input_tokens: 0,
      cache_write_1h_input_tokens: 0,
      cached_input_tokens: 0,
    })
    expect(input.breakdown).toEqual([{ label: 'Uncached', tokens: 1000 }])
    expect(output.breakdown).toEqual([])
  })

  it('shows Cached for events that only have the old fields', () => {
    expect(
      llmTokenGroups({ ...base, cached_input_tokens: 400 })[0].breakdown,
    ).toEqual([{ label: 'Cached', tokens: 400 }])
    expect(
      llmTokenGroups({ ...base, cached_input_tokens: 0 })[0].breakdown,
    ).toEqual([])
  })
})
