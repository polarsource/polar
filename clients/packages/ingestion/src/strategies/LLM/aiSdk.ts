// oxlint-disable effecttsgo/schema-number -- these check SDK objects in memory, not parsed JSON, and Schema.Finite would change which usage they accept
import * as Option from 'effect/Option'
import * as Schema from 'effect/Schema'
import { cents, reportedCost } from './cost'
import type { Ingest, Usage } from './usage'

const TokenBreakdown = Schema.Struct({
  total: Schema.optional(Schema.Number),
  cacheRead: Schema.optional(Schema.Number),
  cacheWrite: Schema.optional(Schema.Number),
  reasoning: Schema.optional(Schema.Number),
})

// AI SDK 5 reports plain numbers, 6 and later a breakdown per direction
type TokenCount = number | typeof TokenBreakdown.Type | undefined

type AISDKUsage = {
  inputTokens: TokenCount
  outputTokens: TokenCount
  totalTokens?: number | undefined
  cachedInputTokens?: number | undefined
  reasoningTokens?: number | undefined
  // AI SDK 6 and later, the usage object as the provider sent it
  raw?: unknown
}

const ProviderMetadata = Schema.Struct({
  // Vercel AI Gateway reports the cost of a call in USD, as a decimal string
  gateway: Schema.optional(
    Schema.Struct({
      cost: Schema.optional(Schema.Union([Schema.Finite, Schema.String])),
    }),
  ),
  // Present for @openrouter/ai-sdk-provider models
  openrouter: Schema.optional(Schema.Unknown),
})

type ProviderMetadata = typeof ProviderMetadata.Type

// The part of an AI SDK language model the strategy reads, in any spec version
export type LLMStrategyAISDK = {
  readonly provider: string
  readonly modelId: string
  doGenerate(
    options: never,
  ): PromiseLike<{ usage: AISDKUsage; providerMetadata?: unknown }>
  doStream(options: never): PromiseLike<{
    stream: ReadableStream<{
      type: string
      usage?: AISDKUsage
      providerMetadata?: unknown
    }>
  }>
}

const isBreakdown = Schema.is(TokenBreakdown)

const total = (tokens: TokenCount) =>
  (isBreakdown(tokens) ? tokens.total : tokens) ?? 0

const breakdown = (tokens: TokenCount) =>
  isBreakdown(tokens) ? tokens : undefined

const decodeMetadata = Schema.decodeUnknownOption(ProviderMetadata)

const decodeProviderMetadata = (metadata: unknown) =>
  Option.getOrUndefined(decodeMetadata(metadata))

// OpenRouter's own usage object, as usage.raw, says whether a call used the
// user's provider key. AI SDK 5 has no usage.raw, and a BYOK cost without it
// would be only OpenRouter's fee, so AI SDK 5 reports no OpenRouter cost.
// An @ai-sdk/openai Responses model pointed at a host like Router reports
// usage.cost there too. OpenAI itself doesn't send one.
const rawCost = (
  provider: string,
  usage: AISDKUsage,
  metadata: ProviderMetadata | undefined,
) =>
  usage.raw != null &&
  (metadata?.openrouter != null || provider.endsWith('.responses'))
    ? reportedCost(usage.raw)
    : undefined

const cost = (
  provider: string,
  usage: AISDKUsage,
  metadata: ProviderMetadata | undefined,
) => cents(metadata?.gateway?.cost) ?? rawCost(provider, usage, metadata)

const aiSdkUsage = (
  provider: string,
  usage: AISDKUsage | undefined,
  metadata: ProviderMetadata | undefined,
): Usage | undefined =>
  usage && {
    inputTokens: total(usage.inputTokens),
    outputTokens: total(usage.outputTokens),
    totalTokens: usage.totalTokens,
    cacheReadInputTokens:
      usage.cachedInputTokens ?? breakdown(usage.inputTokens)?.cacheRead,
    cacheWriteInputTokens: breakdown(usage.inputTokens)?.cacheWrite,
    reasoningOutputTokens:
      usage.reasoningTokens ?? breakdown(usage.outputTokens)?.reasoning,
    cost: cost(provider, usage, metadata),
  }

export const aiSdkMethods = (model: LLMStrategyAISDK, ingest: Ingest) => {
  const identity = { vendor: model.provider, model: model.modelId }

  return {
    doGenerate: async (options: never) => {
      const result = await model.doGenerate(options)

      await ingest(
        identity,
        aiSdkUsage(
          model.provider,
          result.usage,
          decodeProviderMetadata(result.providerMetadata),
        ),
      )

      return result
    },
    doStream: async (options: never) => {
      const { stream, ...rest } = await model.doStream(options)

      return {
        ...rest,
        stream: stream.pipeThrough(
          new TransformStream({
            transform: async (chunk, controller) => {
              if (chunk.type === 'finish') {
                await ingest(
                  identity,
                  aiSdkUsage(
                    model.provider,
                    chunk.usage,
                    decodeProviderMetadata(chunk.providerMetadata),
                  ),
                )
              }

              controller.enqueue(chunk)
            },
          }),
        ),
      }
    },
  }
}
