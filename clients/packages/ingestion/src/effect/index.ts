import * as Context from 'effect/Context'
import * as Effect from 'effect/Effect'
import * as Fiber from 'effect/Fiber'
import * as Layer from 'effect/Layer'
import * as Option from 'effect/Option'
import * as Stream from 'effect/Stream'
import * as Model from 'effect/ai/Model'
import type * as Response from 'effect/ai/Response'
import * as Telemetry from 'effect/ai/Telemetry'
import { Ingestion } from '../ingestion'
import { type IngestionCustomer, IngestionStrategy } from '../strategy'
import type { CostResolver, LLMStrategyContext } from '../strategies/LLM'
import { context } from '../strategies/LLM/context'
import { reportedCost } from '../strategies/LLM/cost'
import type { Identity, Usage } from '../strategies/LLM/usage'
import type { EventInput } from '@polar-sh/sdk/metering'

export type PolarMeteringConfig = {
  // A client with track(), such as createPolar() from @polar-sh/sdk
  polar: { track(event: EventInput): Promise<void>; flush?(): Promise<void> }
  eventName: string
  cost?: CostResolver
  metadata?: (
    ctx: LLMStrategyContext,
  ) => Record<string, string | number | boolean>
  // Overrides the provider Effect AI reports, e.g. for an OpenAI-compatible host
  vendor?: string
}

export const Customer = Context.Reference<IngestionCustomer | undefined>(
  '@polar-sh/ingestion/effect/Customer',
  { defaultValue: () => undefined },
)

export const withCustomer =
  (customer: IngestionCustomer) =>
  <
    Self extends
      | Effect.Effect<unknown, unknown, unknown>
      | Stream.Stream<unknown, unknown, unknown>,
  >(
    self: Self,
  ): Self =>
    (Stream.isStream(self)
      ? Stream.provideService(self, Customer, customer)
      : Effect.provideService(self, Customer, customer)) as Self

type Meter = (identity: Identity, usage: Usage) => Promise<void>

class EffectAIStrategy extends IngestionStrategy<LLMStrategyContext, Meter> {
  override client(customer: IngestionCustomer): Meter {
    const execute = this.createExecutionHandler()

    return (identity, usage) => execute(context(identity, usage), customer)
  }
}

type Parts = Parameters<Telemetry.SpanTransformer>[0]['response']

type RawAnthropicUsage = {
  cache_creation?: { ephemeral_1h_input_tokens?: number | null } | null
  output_tokens_details?: { thinking_tokens?: number | null } | null
}

const usageOf = (finish: Response.FinishPart): Usage | undefined => {
  const { inputTokens, outputTokens } = finish.usage

  // OpenRouter reports zeros when the response has no usage
  if (!inputTokens.total && !outputTokens.total) {
    return undefined
  }

  // Provider usage Effect AI doesn't normalize: Anthropic's cache TTLs and
  // thinking tokens, and the cost OpenRouter reports
  const metadata = finish.metadata as Record<string, { usage?: unknown }>
  const anthropic = metadata.anthropic?.usage as RawAnthropicUsage | undefined

  return {
    inputTokens: inputTokens.total,
    outputTokens: outputTokens.total,
    cacheReadInputTokens: inputTokens.cacheRead,
    cacheWriteInputTokens: inputTokens.cacheWrite,
    cacheWrite1hInputTokens:
      anthropic?.cache_creation?.ephemeral_1h_input_tokens ?? undefined,
    reasoningOutputTokens:
      outputTokens.reasoning ??
      anthropic?.output_tokens_details?.thinking_tokens ??
      undefined,
    cost: reportedCost(metadata.openrouter?.usage),
  }
}

const spanAttribute = (
  options: Parameters<Telemetry.SpanTransformer>[0],
  key: string,
) => {
  const value = options.span.attributes.get(key)

  return typeof value === 'string' ? value : undefined
}

const fiberService = <I>(service: Context.Key<I, string>) => {
  const fiber = Fiber.getCurrent()

  return fiber
    ? Option.getOrUndefined(Context.getOption(fiber.context, service))
    : undefined
}

export const layer = (
  config: PolarMeteringConfig,
): Layer.Layer<Telemetry.CurrentSpanTransformer> =>
  Layer.effect(
    Telemetry.CurrentSpanTransformer,
    Effect.gen(function* () {
      const existing = yield* Effect.serviceOption(
        Telemetry.CurrentSpanTransformer,
      )

      const strategy = Ingestion(config.polar).strategy(new EffectAIStrategy())
      if (config.cost) {
        strategy.cost(config.cost)
      }
      strategy.ingest(config.eventName, config.metadata)

      if (config.polar.flush) {
        const flush = config.polar.flush.bind(config.polar)
        yield* Effect.addFinalizer(() =>
          Effect.promise(() => flush().catch(() => undefined)),
        )
      }

      let warned = false

      const meter: Telemetry.SpanTransformer = (options) => {
        const parts: Parts = options.response
        const finish = parts.findLast(
          (part): part is Response.FinishPart => part.type === 'finish',
        )
        // An interrupted stream never gets its finish part
        const usage = finish && usageOf(finish)
        if (!usage) {
          return
        }

        const customer = Fiber.getCurrent()?.getRef(Customer)
        if (!customer) {
          if (!warned) {
            warned = true
            console.warn(
              '[@polar-sh/ingestion] Skipped metering a LanguageModel call without a customer. Wrap it in PolarMetering.withCustomer().',
            )
          }
          return
        }

        // Anthropic adds a second response-metadata part when it falls back to another model
        const served = parts.findLast(
          (part): part is Response.ResponseMetadataPart =>
            part.type === 'response-metadata' && part.modelId !== undefined,
        )

        const identity: Identity = {
          vendor:
            config.vendor ??
            fiberService(Model.ProviderName) ??
            spanAttribute(options, 'gen_ai.provider.name') ??
            'unknown',
          model:
            served?.modelId ??
            fiberService(Model.ModelName) ??
            spanAttribute(options, 'gen_ai.request.model') ??
            'unknown',
        }

        void strategy.client(customer)(identity, usage)
      }

      return Option.match(existing, {
        onNone: () => meter,
        onSome: (transformer) => (options) => {
          transformer(options)
          meter(options)
        },
      })
    }),
  )

export const PolarMetering = { layer, withCustomer, Customer }
