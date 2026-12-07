import { schemas } from '@polar-sh/client'

export type LLMTokenRow = {
  label: string
  tokens: number
}

export type LLMTokenGroup = LLMTokenRow & {
  breakdown: LLMTokenRow[]
}

const breakdownRow = (
  label: string,
  tokens: number | undefined,
): LLMTokenRow[] => (tokens ? [{ label, tokens }] : [])

const inputBreakdown = (llm: schemas['LLMMetadata']): LLMTokenRow[] => {
  const hasBreakdown =
    llm.uncached_input_tokens !== undefined ||
    llm.cache_read_input_tokens !== undefined ||
    llm.cache_write_input_tokens !== undefined

  if (!hasBreakdown) {
    return breakdownRow('Cached', llm.cached_input_tokens)
  }

  const cacheWriteRows = breakdownRow(
    'Cache write',
    llm.cache_write_input_tokens,
  )

  return [
    ...breakdownRow('Uncached', llm.uncached_input_tokens),
    ...breakdownRow('Cache read', llm.cache_read_input_tokens),
    ...cacheWriteRows,
    ...(cacheWriteRows.length
      ? breakdownRow('1h write', llm.cache_write_1h_input_tokens)
      : []),
  ]
}

export const llmTokenGroups = (
  llm: schemas['LLMMetadata'],
): LLMTokenGroup[] => [
  { label: 'Input', tokens: llm.input_tokens, breakdown: inputBreakdown(llm) },
  {
    label: 'Output',
    tokens: llm.output_tokens,
    breakdown: breakdownRow('Reasoning', llm.reasoning_output_tokens),
  },
  { label: 'Total', tokens: llm.total_tokens, breakdown: [] },
]
