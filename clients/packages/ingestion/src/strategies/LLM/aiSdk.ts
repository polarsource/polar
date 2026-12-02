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
  // @openrouter/ai-sdk-provider, which from AI SDK 6 also passes OpenRouter's
  // own usage object on as usage.raw
  openrouter: Schema.optional(
    Schema.Struct({
      usage: Schema.optional(
        Schema.NullOr(
          Schema.Struct({
            cost: Schema.optional(Schema.Unknown),
            isByok: Schema.optional(Schema.Unknown),
            costDetails: Schema.optional(
              Schema.NullOr(
                Schema.Struct({
                  upstreamInferenceCost: Schema.optional(Schema.Unknown),
                }),
              ),
            ),
          }),
        ),
      ),
    }),
  ),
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

const openRouterCost = (
  raw: unknown,
  { usage }: NonNullable<ProviderMetadata['openrouter']>,
) =>
  reportedCost(
    raw ?? {
      cost: usage?.cost,
      is_byok: usage?.isByok,
      cost_details: {
        upstream_inference_cost: usage?.costDetails?.upstreamInferenceCost,
      },
    },
  )

const cost = (usage: AISDKUsage, metadata: ProviderMetadata | undefined) =>
  cents(metadata?.gateway?.cost) ??
  (metadata?.openrouter && openRouterCost(usage.raw, metadata.openrouter))

const aiSdkUsage = (
  usage: AISDKUsage | undefined,
  metadata: ProviderMetadata | undefined,
): Usage | undefined =>
  usage && {
    inputTokens: total(usage.inputTokens),
    outputTokens: total(usage.outputTokens),
    totalTokens: usage.totalTokens,
    cachedInputTokens:
      usage.cachedInputTokens ?? breakdown(usage.inputTokens)?.cacheRead,
    cacheWriteInputTokens: breakdown(usage.inputTokens)?.cacheWrite,
    reasoningOutputTokens:
      usage.reasoningTokens ?? breakdown(usage.outputTokens)?.reasoning,
    cost: cost(usage, metadata),
  }

export const aiSdkMethods = (model: LLMStrategyAISDK, ingest: Ingest) => {
  const identity = { vendor: model.provider, model: model.modelId }

  return {
    doGenerate: async (options: never) => {
      const result = await model.doGenerate(options)

      await ingest(
        identity,
        aiSdkUsage(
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
