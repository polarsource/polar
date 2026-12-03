import { schemas } from '@polar-sh/client'

export type LLMTokenRow = {
  label: string
  tokens: number
  level: 0 | 1 | 2
}

const breakdownRow = (
  label: string,
  tokens: number | undefined,
  level: 1 | 2,
): LLMTokenRow[] => (tokens ? [{ label, tokens, level }] : [])

const inputBreakdownRows = (llm: schemas['LLMMetadata']): LLMTokenRow[] => {
  const hasBreakdown =
    llm.uncached_input_tokens !== undefined ||
    llm.cache_read_input_tokens !== undefined ||
    llm.cache_write_input_tokens !== undefined

  if (!hasBreakdown) {
    return breakdownRow('Cached', llm.cached_input_tokens, 1)
  }

  const cacheWriteRows = breakdownRow(
    'Cache write',
    llm.cache_write_input_tokens,
    1,
  )

  return [
    ...breakdownRow('Uncached', llm.uncached_input_tokens, 1),
    ...breakdownRow('Cache read', llm.cache_read_input_tokens, 1),
    ...cacheWriteRows,
    ...(cacheWriteRows.length
      ? breakdownRow('1 hour', llm.cache_write_1h_input_tokens, 2)
      : []),
  ]
}

export const llmTokenRows = (llm: schemas['LLMMetadata']): LLMTokenRow[] => [
  { label: 'Input', tokens: llm.input_tokens, level: 0 },
  ...inputBreakdownRows(llm),
  { label: 'Output', tokens: llm.output_tokens, level: 0 },
  ...breakdownRow('Reasoning', llm.reasoning_output_tokens, 1),
  { label: 'Total', tokens: llm.total_tokens, level: 0 },
]
