import * as Option from 'effect/Option'
import * as Schema from 'effect/Schema'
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
}

// Vercel AI Gateway reports the cost of a call in USD, as a decimal string
const GatewayMetadata = Schema.Struct({
  gateway: Schema.Struct({
    cost: Schema.optional(Schema.Union([Schema.Finite, Schema.String])),
  }),
})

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

const decodeGatewayMetadata = Schema.decodeUnknownOption(GatewayMetadata)

const MAX_COST_CENTS = 100_000

// Polar rejects an event whose cost has more than 12 decimals or is too large
const cents = (usd: number | string | undefined) => {
  const amount = Number((Number(usd) * 100).toFixed(10))

  return amount > 0 && amount < MAX_COST_CENTS ? amount : undefined
}

const aiSdkUsage = (
  usage: AISDKUsage | undefined,
  metadata: typeof GatewayMetadata.Type | undefined,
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
    cost: cents(metadata?.gateway.cost),
  }

export const aiSdkMethods = (model: LLMStrategyAISDK, ingest: Ingest) => {
  const identity = { vendor: model.provider, model: model.modelId }

  return {
    doGenerate: async (options: never) => {
      const result = await model.doGenerate(options)
      const metadata = decodeGatewayMetadata(result.providerMetadata)

      await ingest(
        identity,
        aiSdkUsage(result.usage, Option.getOrUndefined(metadata)),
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
                const metadata = decodeGatewayMetadata(chunk.providerMetadata)

                await ingest(
                  identity,
                  aiSdkUsage(chunk.usage, Option.getOrUndefined(metadata)),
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
