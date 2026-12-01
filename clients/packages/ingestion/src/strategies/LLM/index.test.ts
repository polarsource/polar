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

    await llm.client({ customerId }).doGenerate({ prompt: [] })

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
        customerId,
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
        inputTokens: 1,
        outputTokens: 1,
        totalTokens: 2,
        cachedInputTokens: 0,
        cacheReadInputTokens: 0,
        cacheWriteInputTokens: 0,
        cacheWrite1hInputTokens: 0,
        uncachedInputTokens: 1,
        reasoningTokens: 0,
        vendor: 'test-provider',
        model: 'test-model',
        strategy: 'LLM',
        _llm: {
          vendor: 'test-provider',
          model: 'test-model',
          inputTokens: 1,
          outputTokens: 1,
          cachedInputTokens: 0,
          totalTokens: 2,
        },
      },
      {
        customerId,
      },
    )
  })

  it('should call the cost handler with the correct context', async () => {
    const input = { prompt: 'Hello, world!' }

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .cost((ctx) => ({ amount: ctx.totalTokens * 100, currency: 'USD' }))
      .ingest('prompt-tokens')

    await llm
      .client({
        customerId,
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
            inputTokens: 1,
            outputTokens: 1,
            cachedInputTokens: 0,
            cacheReadInputTokens: 0,
            cacheWriteInputTokens: 0,
            cacheWrite1hInputTokens: 0,
            uncachedInputTokens: 1,
            reasoningTokens: 0,
            totalTokens: 2,
            model: 'test-model',
            vendor: 'test-provider',
            strategy: 'LLM',
            _llm: {
              vendor: 'test-provider',
              model: 'test-model',
              input_tokens: 1,
              output_tokens: 1,
              cached_input_tokens: 0,
              total_tokens: 2,
            },
            _cost: {
              amount: 200,
              currency: 'USD',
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

    it('should send the token buckets beside an unchanged _llm', async () => {
      const llm = Ingestion()
        .strategy(
          new LLMStrategy(
            cachingClient({
              inputTokens: { total: 10, cacheRead: 4, cacheWrite: 2 },
              outputTokens: { total: 5, reasoning: 3 },
            }),
          ),
        )
        .ingest('prompt-tokens')

      await llm.client({ customerId }).doGenerate({ prompt: [] })

      expect(mockEventsIngest.mock.lastCall?.[0].events[0].metadata).toEqual({
        vendor: 'test-provider',
        model: 'test-model',
        strategy: 'LLM',
        inputTokens: 10,
        cachedInputTokens: 4,
        outputTokens: 5,
        totalTokens: 15,
        cacheReadInputTokens: 4,
        cacheWriteInputTokens: 2,
        cacheWrite1hInputTokens: 0,
        uncachedInputTokens: 4,
        reasoningTokens: 3,
        _llm: {
          vendor: 'test-provider',
          model: 'test-model',
          input_tokens: 10,
          cached_input_tokens: 4,
          output_tokens: 5,
          total_tokens: 15,
        },
      })
    })

    it('should not report negative uncached input tokens', async () => {
      const llm = Ingestion()
        .strategy(
          new LLMStrategy(
            cachingClient({
              inputTokens: 3,
              outputTokens: 5,
              cachedInputTokens: 4,
            }),
          ),
        )
        .ingest('prompt-tokens')
      const execute = vi.spyOn(llm, 'execute')

      await llm.client({ customerId }).doGenerate({ prompt: [] })

      expect(execute.mock.calls[0]?.[0]).toMatchObject({
        inputTokens: 3,
        cachedInputTokens: 4,
        uncachedInputTokens: 0,
      })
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

      await llm.client({ customerId }).doGenerate({ prompt: [] })

      const [context] = execute.mock.calls[0]
      expect(context).toMatchObject({ _cost: { amount: 2, currency: 'usd' } })
      expect(await LLMStrategyContext['~standard'].validate(context)).toEqual({
        value: context,
      })
    })

    it('should keep the cost when the metadata is resolved', async () => {
      const llm = Ingestion()
        .strategy(new LLMStrategy(gatewayClient({ cost: '0.02' })))
        .ingest('prompt-tokens', (ctx) => ({ tokens: ctx.totalTokens }))

      await llm.client({ customerId }).doGenerate({ prompt: [] })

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

      await llm.client({ customerId }).doGenerate({ prompt: [] })

      expect(ingestedMetadata()._cost).toEqual({ amount: 3, currency: 'usd' })
    })
  })

  it('should return the model result and log when ingest fails', async () => {
    mockEventsIngest.mockRejectedValueOnce(new Error('Polar is down'))
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})

    const llm = Ingestion()
      .strategy(new LLMStrategy(mockLLMClient))
      .ingest('prompt-tokens')

    const result = await llm.client({ customerId }).doGenerate({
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

    const { stream } = await llm.client({ customerId }).doStream({
      prompt: [{ role: 'user', content: [{ type: 'text', text: 'Hello' }] }],
    })
    const chunks = []
    for await (const chunk of stream) chunks.push(chunk)

    expect(chunks).toHaveLength(1)
    expect(consoleError).toHaveBeenCalledTimes(1)
  })
})
