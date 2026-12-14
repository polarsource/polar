import type { EventInput } from '@polar-sh/sdk/metering'
import * as Effect from 'effect/Effect'
import * as Layer from 'effect/Layer'
import * as Schema from 'effect/Schema'
import * as Stream from 'effect/Stream'
import * as LanguageModel from 'effect/ai/LanguageModel'
import * as Model from 'effect/ai/Model'
import type * as Response from 'effect/ai/Response'
import * as Telemetry from 'effect/ai/Telemetry'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { type PolarMeteringConfig, PolarMetering } from '.'

const customer = { external_customer_id: 'customer-1' }
const eventName = 'llm-usage'
const prompt = 'Hello'

type FinishMetadata = Response.FinishPartEncoded['metadata']

const finish = (metadata?: FinishMetadata): Response.FinishPartEncoded => ({
  type: 'finish',
  reason: 'stop',
  usage: {
    inputTokens: { uncached: 6, total: 12, cacheRead: 4, cacheWrite: 2 },
    outputTokens: { total: 5, text: 2, reasoning: 3 },
  },
  ...(metadata && { metadata }),
})

const served: Response.ResponseMetadataPartEncoded = {
  type: 'response-metadata',
  id: 'response-1',
  modelId: 'served-model',
}

const generated = (
  metadata?: FinishMetadata,
  text = 'Hi',
): Response.PartEncoded[] => [served, { type: 'text', text }, finish(metadata)]

const streamed = (metadata?: FinishMetadata): Response.StreamPartEncoded[] => [
  served,
  { type: 'text-start', id: 'text-1' },
  { type: 'text-delta', id: 'text-1', delta: 'Hi' },
  { type: 'text-end', id: 'text-1' },
  finish(metadata),
]

const FakeModel = (
  parts: Response.PartEncoded[] = generated(),
  streamParts: Response.StreamPartEncoded[] = streamed(),
) =>
  Model.make(
    'fake',
    'fake-model',
    Layer.effect(
      LanguageModel.LanguageModel,
      LanguageModel.make({
        generateText: () => Effect.succeed(parts),
        streamText: () =>
          Stream.fromIterable(streamParts).pipe(Stream.rechunk(1)),
      }),
    ),
  )

const llm = {
  vendor: 'fake',
  model: 'served-model',
  input_tokens: 12,
  output_tokens: 5,
  total_tokens: 17,
  uncached_input_tokens: 6,
  cache_read_input_tokens: 4,
  cache_write_input_tokens: 2,
  reasoning_output_tokens: 3,
}

const event = (
  overrides: Record<string, string | number> = {},
): EventInput => ({
  ...customer,
  name: eventName,
  metadata: { strategy: 'LLM', _llm: { ...llm, ...overrides } },
})

const tracker = () => ({
  track: vi.fn<(event: EventInput) => Promise<void>>(async () => {}),
  flush: vi.fn<() => Promise<void>>(async () => {}),
})

const run = <A, E>(
  program: Effect.Effect<A, E, LanguageModel.LanguageModel>,
  config: Partial<PolarMeteringConfig> = {},
  model = FakeModel(),
) => {
  const polar = config.polar ?? tracker()
  const metering = PolarMetering.layer({ eventName, ...config, polar })

  return Effect.runPromise(
    program.pipe(Effect.provide(Layer.merge(model, metering))),
  )
}

const generateText = LanguageModel.generateText({ prompt })

afterEach(() => {
  vi.restoreAllMocks()
})

describe('PolarMetering', () => {
  it('should meter generateText for the customer', async () => {
    const polar = tracker()

    const response = await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      { polar },
    )

    expect(response.text).toBe('Hi')
    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(event())
  })

  it('should meter streamText once the stream completes', async () => {
    const polar = tracker()

    await run(
      LanguageModel.streamText({ prompt }).pipe(
        PolarMetering.withCustomer(customer),
        Stream.runDrain,
      ),
      { polar },
    )

    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(event())
  })

  it('should meter generateObject', async () => {
    const polar = tracker()

    const response = await run(
      LanguageModel.generateObject({
        prompt,
        schema: Schema.Struct({ name: Schema.String }),
      }).pipe(PolarMetering.withCustomer(customer)),
      { polar },
      FakeModel(generated(undefined, '{"name":"Polar"}')),
    )

    expect(response.value).toEqual({ name: 'Polar' })
    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(event())
  })

  it('should warn once and not meter a call without a customer', async () => {
    const polar = tracker()
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})

    await run(Effect.andThen(generateText, generateText), { polar })
    await Promise.resolve()

    expect(polar.track).not.toHaveBeenCalled()
    expect(warn).toHaveBeenCalledOnce()
  })

  it('should not meter a stream interrupted before its finish part', async () => {
    const polar = tracker()

    const parts = await run(
      LanguageModel.streamText({ prompt }).pipe(
        Stream.take(1),
        PolarMetering.withCustomer(customer),
        Stream.runCollect,
      ),
      { polar },
    )
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(parts).toHaveLength(1)
    expect(polar.track).not.toHaveBeenCalled()
  })

  it('should not meter a response that reports no tokens', async () => {
    const polar = tracker()
    const parts: Response.PartEncoded[] = [
      served,
      { type: 'text', text: 'Hi' },
      {
        type: 'finish',
        reason: 'stop',
        usage: {
          inputTokens: { uncached: 0, total: 0 },
          outputTokens: { total: 0 },
        },
      },
    ]

    await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      {
        polar,
      },
      FakeModel(parts),
    )
    await new Promise((resolve) => setTimeout(resolve, 0))

    expect(polar.track).not.toHaveBeenCalled()
  })

  it('should meter the cache TTL and thinking tokens Anthropic reports', async () => {
    const polar = tracker()
    const metadata = {
      anthropic: {
        usage: {
          cache_creation: { ephemeral_1h_input_tokens: 1 },
          output_tokens_details: { thinking_tokens: 3 },
        },
      },
    }
    const usage = {
      inputTokens: { total: 12, cacheRead: 4, cacheWrite: 2 },
      outputTokens: { total: 5 },
    }
    const parts: Response.PartEncoded[] = [
      served,
      { type: 'finish', reason: 'stop', usage, metadata },
    ]

    await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      {
        polar,
      },
      FakeModel(parts),
    )

    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(
      event({ cache_write_1h_input_tokens: 1 }),
    )
  })

  it('should meter the cost OpenRouter reports in cents', async () => {
    const polar = tracker()

    await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      { polar },
      FakeModel(generated({ openrouter: { usage: { cost: 0.0123 } } })),
    )

    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith({
      ...event(),
      metadata: {
        strategy: 'LLM',
        _llm: llm,
        _cost: { amount: 1.23, currency: 'usd' },
      },
    })
  })

  it('should use the configured cost, metadata and vendor', async () => {
    const polar = tracker()

    await run(generateText.pipe(PolarMetering.withCustomer(customer)), {
      polar,
      vendor: 'openrouter',
      cost: (ctx) => ({ amount: ctx._llm.totalTokens, currency: 'usd' }),
      metadata: (ctx) => ({
        vendor: ctx._llm.vendor,
        model: ctx._llm.model,
        tokens: ctx._llm.totalTokens,
      }),
    })

    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith({
      ...customer,
      name: eventName,
      metadata: {
        vendor: 'openrouter',
        model: 'served-model',
        tokens: 17,
        _cost: { amount: 17, currency: 'usd' },
      },
    })
  })

  it('should keep calling an existing span transformer', async () => {
    const polar = tracker()
    const existing = vi.fn<Telemetry.SpanTransformer>()
    const metering = PolarMetering.layer({ polar, eventName }).pipe(
      Layer.provide(Layer.succeed(Telemetry.CurrentSpanTransformer, existing)),
    )

    await Effect.runPromise(
      generateText.pipe(
        PolarMetering.withCustomer(customer),
        Effect.provide(Layer.merge(FakeModel(), metering)),
      ),
    )

    expect(existing).toHaveBeenCalledOnce()
    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(event())
  })

  it('should send the event to a customer actor', async () => {
    const polar = tracker()
    const actor = tracker()

    await run(generateText.pipe(PolarMetering.withCustomer(actor)), { polar })

    await vi.waitFor(() => expect(actor.track).toHaveBeenCalled())
    const { name, metadata } = event()
    expect(actor.track).toHaveBeenCalledExactlyOnceWith({ name, metadata })
    expect(polar.track).not.toHaveBeenCalled()
  })

  it('should flush the client when the layer is released', async () => {
    const polar = tracker()

    await run(generateText.pipe(PolarMetering.withCustomer(customer)), {
      polar,
    })

    expect(polar.flush).toHaveBeenCalledOnce()
  })

  it('should fall back to the model name without response metadata', async () => {
    const polar = tracker()
    const parts: Response.PartEncoded[] = [
      { type: 'text', text: 'Hi' },
      finish(),
    ]

    await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      { polar },
      FakeModel(parts),
    )

    await vi.waitFor(() => expect(polar.track).toHaveBeenCalled())
    expect(polar.track).toHaveBeenCalledExactlyOnceWith(
      event({ model: 'fake-model' }),
    )
  })

  it('should not fail the program when tracking fails', async () => {
    const error = new Error('Polar is down')
    const polar = tracker()
    polar.track.mockRejectedValue(error)
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})

    const response = await run(
      generateText.pipe(PolarMetering.withCustomer(customer)),
      { polar },
    )

    expect(response.text).toBe('Hi')
    await vi.waitFor(() =>
      expect(consoleError).toHaveBeenCalledWith(
        '[@polar-sh/ingestion] Failed to ingest event',
        error,
      ),
    )
  })
})
