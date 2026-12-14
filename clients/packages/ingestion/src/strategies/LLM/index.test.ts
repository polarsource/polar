import { afterEach, describe, expect, it, vi } from 'vitest'
import { LLMStrategy, LLMStrategyContext } from '.'

const mockEventsIngest = vi.fn()

// Mock the module before any imports
vi.mock('@polar-sh/sdk/2027-01', async (importOriginal) => ({
  ...(await importOriginal()),
  createPolar: () => ({ events: { ingest: mockEventsIngest } }),
}))

import { Ingestion } from '../../ingestion'

const mockLLMClient = {
  specificationVersion: 'v2',
  provider: 'test-provider',
  modelId: 'test-model',
  defaultObjectGenerationMode: 'json',
  supportedUrls: {},
  doGenerate: vi.fn().mockResolvedValue({
    usage: {
      inputTokens: 1,
      outputTokens: 1,
      totalTokens: 2,
      model: 'test-model',
      vendor: 'test-provider',
    },
  }),
  doStream: vi.fn(),
} as const

describe('LLMStrategy', () => {
  const customerId = 'test-customer-id'

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('should send a context that LLMStrategyContext accepts', async () => {
    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .ingest('prompt-tokens')
    const execute = vi.spyOn(llm, 'execute')

    await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

    const [context] = execute.mock.calls[0]
    expect(await LLMStrategyContext['~standard'].validate(context)).toEqual({
      value: context,
    })
  })

  it('should call the meter handler with the correct context', async () => {
    const input = { prompt: 'Hello, world!' }

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .ingest('prompt-tokens')

    const spy = vi.spyOn(llm, 'execute')

    await llm
      .client({
        customer_id: customerId,
      })
      .doGenerate({
        prompt: [
          {
            role: 'user',
            content: [{ type: 'text', text: input.prompt }],
          },
        ],
      })

    expect(spy).toHaveBeenCalledWith(
      {
        strategy: 'LLM',
        _llm: {
          vendor: 'test-provider',
          model: 'test-model',
          inputTokens: 1,
          outputTokens: 1,
          totalTokens: 2,
          uncachedInputTokens: 1,
        },
      },
      {
        customer_id: customerId,
      },
    )
  })

  it('should call the cost handler with the correct context', async () => {
    const input = { prompt: 'Hello, world!' }

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .cost((ctx) => ({ amount: ctx._llm.totalTokens * 100, currency: 'USD' }))
      .ingest('prompt-tokens')

    await llm
      .client({
        customer_id: customerId,
      })
      .doGenerate({
        prompt: [
          { role: 'user', content: [{ type: 'text', text: input.prompt }] },
        ],
      })

    expect(mockEventsIngest).toHaveBeenCalledWith({
      events: [
        {
          name: 'prompt-tokens',
          customer_id: customerId,
          metadata: {
            strategy: 'LLM',
            _llm: {
              vendor: 'test-provider',
              model: 'test-model',
              input_tokens: 1,
              output_tokens: 1,
              total_tokens: 2,
              uncached_input_tokens: 1,
            },
            _cost: {
              amount: 200,
              currency: 'usd',
            },
          },
        },
      ],
    })
  })

  describe('with cache and reasoning tokens', () => {
    const cachingClient = (usage: object) => ({
      ...mockLLMClient,
      doGenerate: vi.fn().mockResolvedValue({ usage }),
    })

    const ingest = async (usage: object) => {
      const llm = Ingestion()
        .strategy(new LLMStrategy(cachingClient(usage)))
        .ingest('prompt-tokens')

      await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

      return mockEventsIngest.mock.lastCall?.[0].events[0].metadata
    }

    it('should send the token usage in _llm only', async () => {
      const metadata = await ingest({
        inputTokens: { total: 10, cacheRead: 4, cacheWrite: 2 },
        outputTokens: { total: 5, reasoning: 3 },
      })

      expect(metadata).toEqual({
        strategy: 'LLM',
        _llm: {
          vendor: 'test-provider',
          model: 'test-model',
          input_tokens: 10,
          output_tokens: 5,
          total_tokens: 15,
          uncached_input_tokens: 4,
          cache_read_input_tokens: 4,
          cache_write_input_tokens: 2,
          reasoning_output_tokens: 3,
        },
      })
    })

    it('should send a reported 0 and omit what is not reported', async () => {
      const metadata = await ingest({
        inputTokens: { total: 10, cacheRead: 0 },
        outputTokens: { total: 5 },
      })

      expect(metadata._llm).toEqual({
        vendor: 'test-provider',
        model: 'test-model',
        input_tokens: 10,
        output_tokens: 5,
        total_tokens: 15,
        uncached_input_tokens: 10,
        cache_read_input_tokens: 0,
      })
    })

    it('should not report negative uncached input tokens', async () => {
      const metadata = await ingest({
        inputTokens: 3,
        outputTokens: 5,
        cachedInputTokens: 4,
      })

      expect(metadata._llm).toMatchObject({
        input_tokens: 3,
        cache_read_input_tokens: 4,
        uncached_input_tokens: 0,
      })
    })

    it('should let a cost resolver read the breakdown', async () => {
      const llm = Ingestion()
        .strategy(
          new LLMStrategy(
            cachingClient({
              inputTokens: { total: 10, cacheRead: 4, cacheWrite: 2 },
              outputTokens: { total: 5 },
            }),
          ),
        )
        .cost((ctx) => ({
          amount:
            (ctx._llm.uncachedInputTokens ?? 0) +
            (ctx._llm.cacheReadInputTokens ?? 0) / 10,
          currency: 'usd',
        }))
        .ingest('prompt-tokens')

      await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

      expect(
        mockEventsIngest.mock.lastCall?.[0].events[0].metadata._cost,
      ).toEqual({ amount: 4.4, currency: 'usd' })
    })
  })

  describe('with costs reported by the Vercel AI Gateway', () => {
    const gatewayClient = (gateway: Record<string, string>) => ({
      ...mockLLMClient,
      doGenerate: vi.fn().mockResolvedValue({
        usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
        providerMetadata: { gateway },
      }),
    })

    const ingestedMetadata = () =>
      mockEventsIngest.mock.lastCall?.[0].events[0].metadata

    it('should send a context that LLMStrategyContext accepts', async () => {
      const llm = Ingestion()
        .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
        .ingest('prompt-tokens')

      const execute = vi.spyOn(llm, 'execute')

      await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

      const [context] = execute.mock.calls[0]
      expect(context).toMatchObject({ _cost: { amount: 2, currency: 'usd' } })
      expect(await LLMStrategyContext['~standard'].validate(context)).toEqual({
        value: context,
      })
    })

    it('should keep the cost when the metadata is resolved', async () => {
      const llm = Ingestion()
        .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
        .ingest('prompt-tokens', (ctx) => ({ tokens: ctx._llm.totalTokens }))

      await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

      expect(ingestedMetadata()).toEqual({
        tokens: 2,
        _cost: { amount: 2, currency: 'usd' },
      })
    })

    it('should let the cost handler override the gateway cost', async () => {
      const llm = Ingestion()
        .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
        .cost(() => ({ amount: 3, currency: 'usd' }))
        .ingest('prompt-tokens')

      await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

      expect(ingestedMetadata()._cost).toEqual({ amount: 3, currency: 'usd' })
    })

    it.each([
      ['0.0000000000004', 4e-11],
      ['5.2558895609018', 525.58895609018],
    ])(
      'should keep 12 decimals of cents of a gateway cost of %s',
      async (cost, amount) => {
        const llm = Ingestion()
          .strategy(new LLMStrategy(gatewayClient({ cost })))
          .ingest('prompt-tokens')

        await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

        expect(ingestedMetadata()._cost).toEqual({ amount, currency: 'usd' })
      },
    )

    it.each([
      [{ amount: 9 * 0.0005, currency: 'usd' }, { amount: 0.0045 }],
      [{ amount: 3, currency: 'USD' }, { amount: 3 }],
      [
        { amount: '1.123456789012', currency: 'usd' },
        { amount: '1.123456789012' },
      ],
      [
        { amount: '0.1000000000000000', currency: 'usd' },
        { amount: '0.1000000000000000' },
      ],
    ])(
      'should send the cost handler result %o as Polar accepts it',
      async (cost, accepted) => {
        const llm = Ingestion()
          .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
          .cost(() => cost)
          .ingest('prompt-tokens')

        await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

        expect(ingestedMetadata()._cost).toEqual({
          ...accepted,
          currency: 'usd',
        })
      },
    )

    it.each([
      { amount: 1, currency: 'eur' },
      { amount: 100_000, currency: 'usd' },
      { amount: Number.NaN, currency: 'usd' },
      { amount: 'abc', currency: 'usd' },
    ])(
      'should send the event without a cost Polar rejects, %o',
      async (cost) => {
        const llm = Ingestion()
          .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
          .cost(() => cost)
          .ingest('prompt-tokens')

        await llm.client({ customer_id: customerId }).doGenerate({ prompt: [] })

        expect(ingestedMetadata()).not.toHaveProperty('_cost')
        expect(ingestedMetadata()._llm).toMatchObject({ total_tokens: 2 })
      },
    )
  })

  it('should return the model result and log when ingest fails', async () => {
    mockEventsIngest.mockRejectedValueOnce(new Error('Polar is down'))
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .ingest('prompt-tokens')

    const result = await llm.client({ customer_id: customerId }).doGenerate({
      prompt: [{ role: 'user', content: [{ type: 'text', text: 'Hello' }] }],
    })

    expect(result.usage.totalTokens).toBe(2)
    expect(consoleError).toHaveBeenCalledTimes(1)
  })

  it('should finish the stream and log when ingest fails', async () => {
    mockEventsIngest.mockRejectedValueOnce(new Error('Polar is down'))
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    mockLLMClient.doStream.mockResolvedValueOnce({
      stream: new ReadableStream({
        start(controller) {
          controller.enqueue({
            type: 'finish',
            finishReason: 'stop',
            usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
          })
          controller.close()
        },
      }),
    })

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .ingest('prompt-tokens')

    const { stream } = await llm.client({ customer_id: customerId }).doStream({
      prompt: [{ role: 'user', content: [{ type: 'text', text: 'Hello' }] }],
    })
    const chunks = []
    for await (const chunk of stream) chunks.push(chunk)

    expect(chunks).toHaveLength(1)
    expect(consoleError).toHaveBeenCalledTimes(1)
  })
})
