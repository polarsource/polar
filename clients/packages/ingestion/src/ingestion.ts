import {
  createPolar,
  type Environment,
  type models,
  type Polar,
} from '@polar-sh/sdk/2027-01'
import type { EventInput } from '@polar-sh/sdk/metering'
import * as Option from 'effect/Option'
import * as Schema from 'effect/Schema'
import type {
  IngestionCustomer,
  IngestionStrategy,
  IngestionStrategyContext,
} from './strategy'

export type IngestionMetadataValue =
  | string
  | number
  | boolean
  | { [key: string]: string | number | boolean | null | undefined }

export type IngestionContext<
  TContext extends Record<string, IngestionMetadataValue> = Record<
    string,
    IngestionMetadataValue
  >,
> = TContext

type Transformer<TContext extends IngestionContext> = (
  ctx: TContext,
  customer: IngestionCustomer,
) => Promise<void>

export type Span = {
  name: string
  startTime: number
  endTime: number
}

export type IngestionEvent =
  | models.EventCreateCustomer
  | models.EventCreateExternalCustomer

// The options of the old SDK that 0.4 users pass, mapped onto the new one
export type IngestionTokenConfig = {
  accessToken?: string
  server?: Environment
  serverURL?: string
}

export const createTokenClient = (config?: IngestionTokenConfig): Polar =>
  createPolar({
    accessToken: config?.accessToken ?? process.env.POLAR_ACCESS_TOKEN ?? '',
    environment: config?.server,
    baseUrl: config?.serverURL,
  })

// inputTokens = uncached + cache read + cache write
export const LLMUsage = Schema.Struct({
  vendor: Schema.String,
  model: Schema.String,
  inputTokens: Schema.Finite,
  outputTokens: Schema.Finite,
  totalTokens: Schema.Finite,
  uncachedInputTokens: Schema.optionalKey(Schema.Finite),
  cacheReadInputTokens: Schema.optionalKey(Schema.Finite),
  cacheWriteInputTokens: Schema.optionalKey(Schema.Finite),
  cacheWrite1hInputTokens: Schema.optionalKey(Schema.Finite),
  reasoningOutputTokens: Schema.optionalKey(Schema.Finite),
})

// The API reads _llm in snake_case, the LLM strategy builds it in camelCase
const encodeLLMUsage = Schema.encodeUnknownOption(
  LLMUsage.pipe(
    Schema.encodeKeys({
      inputTokens: 'input_tokens',
      outputTokens: 'output_tokens',
      totalTokens: 'total_tokens',
      uncachedInputTokens: 'uncached_input_tokens',
      cacheReadInputTokens: 'cache_read_input_tokens',
      cacheWriteInputTokens: 'cache_write_input_tokens',
      cacheWrite1hInputTokens: 'cache_write_1h_input_tokens',
      reasoningOutputTokens: 'reasoning_output_tokens',
    }),
  ),
)

const optionalString = Schema.optional(Schema.NullOr(Schema.String))

const encodeCustomer = Schema.encodeSync(
  Schema.Union([
    Schema.Struct({ customer_id: Schema.String, member_id: optionalString }),
    Schema.Struct({
      external_customer_id: Schema.String,
      external_member_id: optionalString,
    }),
  ]),
)

const toEventMetadata = (
  metadata: Record<string, IngestionMetadataValue | models.CostMetadataInput>,
): EventInput['metadata'] => {
  const eventMetadata = metadata as EventInput['metadata']
  const _llm = Option.getOrUndefined(encodeLLMUsage(metadata._llm))

  return _llm ? { ...eventMetadata, _llm } : eventMetadata
}

const MAX_COST_CENTS = 100_000

const toCostDecimals = (amount: number) => {
  const rounded = Number(amount.toFixed(12))

  return rounded === amount ? amount : rounded
}

const significantDecimals = (amount: string) =>
  (amount.split('.')[1] ?? '').replace(/0+$/, '').length

// Polar rejects an event whose cost has more than 12 decimals, is 100,000
// cents or more, or isn't in usd, so a cost it would reject is left out
const acceptedCost = ({
  amount,
  currency,
}: models.CostMetadataInput): models.CostMetadataInput | undefined => {
  if (currency.toLowerCase() !== 'usd') {
    return undefined
  }

  const decimal =
    typeof amount === 'string' && /^\s*[+-]?(\d+\.?\d*|\.\d+)\s*$/.test(amount)
  const value = typeof amount === 'number' || decimal ? Number(amount) : NaN
  const accepted =
    decimal && significantDecimals(amount.trim()) <= 12
      ? amount
      : toCostDecimals(value)

  return Math.abs(Number(accepted)) < MAX_COST_CENTS
    ? { amount: accepted, currency: 'usd' }
    : undefined
}

const withCost = (
  { _cost: _replaced, ...metadata }: Record<string, IngestionMetadataValue>,
  cost: models.CostMetadataInput,
) => {
  const accepted = acceptedCost(cost)

  return accepted ? { ...metadata, _cost: accepted } : metadata
}

type EventTracker = { track(event: EventInput): Promise<void> }

export class PolarIngestion<TContext extends IngestionContext> {
  public polarClient?: Polar
  public eventTracker?: EventTracker
  private transformers: Transformer<TContext>[] = []
  public costResolver?: (ctx: TContext) => models.CostMetadataInput
  public span?: Span

  private pipe(transformer: Transformer<TContext>) {
    this.transformers.push(transformer)

    return this
  }

  public async execute(ctx: TContext, customer: IngestionCustomer) {
    await Promise.all(
      this.transformers.map((transformer) => transformer(ctx, customer)),
    )
  }

  public schedule(
    meter: string,
    metadataResolver?: (
      ctx: TContext,
    ) => Record<string, IngestionMetadataValue>,
  ) {
    return this.pipe(async (ctx, customer) => {
      // A strategy can report the cost itself, a cost resolver overrides it
      const resolved = this.costResolver?.(ctx)
      const metadata = metadataResolver ? metadataResolver(ctx) : ctx
      const reported = !this.costResolver && ctx._cost

      const tracked = {
        name: meter,
        metadata: toEventMetadata(
          resolved
            ? withCost(metadata, resolved)
            : reported
              ? { ...metadata, _cost: reported }
              : metadata,
        ),
      }

      if ('track' in customer) {
        await customer.track(tracked)

        return
      }

      const event: EventInput = { ...encodeCustomer(customer), ...tracked }

      if (this.eventTracker) {
        await this.eventTracker.track(event)

        return
      }

      if (!this.polarClient) {
        throw new Error('Polar client not initialized')
      }

      await this.polarClient.events.ingest({
        events: [event],
      })
    })
  }
}

type IngestionStrategyAttacher = <
  TContext extends IngestionStrategyContext,
  TStrategyClient,
>(
  strategy: IngestionStrategy<TContext, TStrategyClient>,
) => IngestionStrategy<TContext, TStrategyClient>

export function Ingestion(client: EventTracker): {
  strategy: IngestionStrategyAttacher
  ingest: (events: EventInput[]) => Promise<void>
}
export function Ingestion(config?: IngestionTokenConfig): {
  strategy: IngestionStrategyAttacher
  ingest: (events: IngestionEvent[]) => Promise<models.EventsIngestResponse>
}
export function Ingestion(config?: IngestionTokenConfig | EventTracker) {
  if (config && 'track' in config) {
    return {
      strategy: ((strategy) => {
        strategy.eventTracker = config

        return strategy
      }) satisfies IngestionStrategyAttacher,
      ingest: async (events: EventInput[]) => {
        await Promise.all(events.map((event) => config.track(event)))
      },
    }
  }

  return {
    strategy: ((strategy) => {
      strategy.polarClient = createTokenClient(config)

      return strategy
    }) satisfies IngestionStrategyAttacher,
    ingest: async (events: IngestionEvent[]) =>
      createTokenClient(config).events.ingest({ events }),
  }
}
