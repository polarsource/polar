import type { LLMStrategyContext } from './index'
import type { Identity, Usage } from './usage'

export const context = (
  identity: Identity,
  usage: Usage,
): LLMStrategyContext => {
  const inputTokens = usage.inputTokens ?? 0
  const outputTokens = usage.outputTokens ?? 0

  return {
    strategy: 'LLM',
    _llm: {
      ...identity,
      inputTokens,
      outputTokens,
      totalTokens: usage.totalTokens ?? inputTokens + outputTokens,
      ...tokenBreakdown(inputTokens, usage),
    },
    ...(usage.cost !== undefined && {
      _cost: { amount: usage.cost, currency: 'usd' },
    }),
  }
}

// A count the provider doesn't report is left out rather than sent as 0
const tokenBreakdown = (
  inputTokens: number,
  {
    cacheReadInputTokens,
    cacheWriteInputTokens,
    cacheWrite1hInputTokens,
    reasoningOutputTokens,
  }: Usage,
) => ({
  uncachedInputTokens: Math.max(
    0,
    inputTokens - (cacheReadInputTokens ?? 0) - (cacheWriteInputTokens ?? 0),
  ),
  ...(cacheReadInputTokens !== undefined && { cacheReadInputTokens }),
  ...(cacheWriteInputTokens !== undefined && { cacheWriteInputTokens }),
  ...(cacheWrite1hInputTokens !== undefined && { cacheWrite1hInputTokens }),
  ...(reasoningOutputTokens !== undefined && { reasoningOutputTokens }),
})
