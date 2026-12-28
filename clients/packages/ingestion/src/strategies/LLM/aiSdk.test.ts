import {
  generateText,
  type JSONValue,
  type ProviderMetadata,
  streamText,
} from 'ai'
import {
  convertArrayToReadableStream,
  MockLanguageModelV3,
  MockLanguageModelV4,
} from 'ai/test'
import { describe, expect, it, vi } from 'vitest'
import { LLMStrategy, type LLMStrategyAISDK } from '.'

const customerId = 'test-customer-id'
const prompt = 'Hello'
const content = [{ type: 'text' as const, text: 'Hi' }]
const warnings: never[] = []

const numbers = {
  inputTokens: 10,
  outputTokens: 5,
  totalTokens: 15,
  cachedInputTokens: 4,
  reasoningTokens: 3,
}

const breakdown = {
  inputTokens: { total: 10, noCache: 4, cacheRead: 4, cacheWrite: 2 },
  outputTokens: { total: 5, text: 2, reasoning: 3 },
}

const breakdownUsage = {
  uncachedInputTokens: 4,
  cacheReadInputTokens: 4,
  cacheWriteInputTokens: 2,
  reasoningOutputTokens: 3,
}

const stop = { unified: 'stop' as const, raw: undefined }

// AI SDK 7 has no mock for the v2 models of AI SDK 5
const v2 = () => ({
  specificationVersion: 'v2' as const,
  provider: 'mock-provider',
  modelId: 'mock-model-id',
  supportedUrls: {},
  doGenerate: async () => ({
    content,
    warnings,
    finishReason: 'stop' as const,
    usage: numbers,
  }),
  doStream: async () => ({
    stream: convertArrayToReadableStream([
      {
        type: 'finish' as const,
        finishReason: 'stop' as const,
        usage: numbers,
      },
    ]),
  }),
})

const v3 = () =>
  new MockLanguageModelV3({
    doGenerate: { content, warnings, finishReason: stop, usage: breakdown },
    doStream: {
      stream: convertArrayToReadableStream([
        { type: 'finish' as const, finishReason: stop, usage: breakdown },
      ]),
    },
  })

const v4 = () =>
  new MockLanguageModelV4({
    doGenerate: { content, warnings, finishReason: stop, usage: breakdown },
    doStream: {
      stream: convertArrayToReadableStream([
        { type: 'finish' as const, finishReason: stop, usage: breakdown },
      ]),
    },
  })

const track = <TModel extends LLMStrategyAISDK>(model: TModel) => {
  const llm = new LLMStrategy(model)
  const execute = vi.spyOn(llm, 'execute').mockResolvedValue()

  return { model: llm.client({ customer_id: customerId }), execute }
}

describe.each([
  {
    spec: 'v2 (AI SDK 5)',
    create: v2,
    reported: {
      uncachedInputTokens: 6,
      cacheReadInputTokens: 4,
      reasoningOutputTokens: 3,
    },
  },
  { spec: 'v3 (AI SDK 6)', create: v3, reported: breakdownUsage },
  { spec: 'v4 (AI SDK 7)', create: v4, reported: breakdownUsage },
])('LLMStrategy with a $spec model', ({ create, reported }) => {
  const usage = {
    vendor: 'mock-provider',
    model: 'mock-model-id',
    inputTokens: 10,
    outputTokens: 5,
    totalTokens: 15,
  }

  const context = { strategy: 'LLM', _llm: { ...usage, ...reported } }

  it('should ingest the usage of generateText', async () => {
    const { model, execute } = track(create())

    await generateText({ model, prompt })

    expect(execute).toHaveBeenCalledExactlyOnceWith(context, {
      customer_id: customerId,
    })
  })

  it('should ingest the usage of streamText', async () => {
    const { model, execute } = track(create())

    await streamText({ model, prompt }).consumeStream()

    expect(execute).toHaveBeenCalledExactlyOnceWith(context, {
      customer_id: customerId,
    })
  })
})

describe('LLMStrategy with a Vercel AI Gateway model', () => {
  const gateway = (metadata: Record<string, string>) => {
    const providerMetadata = { anthropic: {}, gateway: metadata }

    return new MockLanguageModelV4({
      doGenerate: {
        content,
        warnings,
        finishReason: stop,
        usage: breakdown,
        providerMetadata,
      },
      doStream: {
        stream: convertArrayToReadableStream([
          {
            type: 'finish' as const,
            finishReason: stop,
            usage: breakdown,
            providerMetadata,
          },
        ]),
      },
    })
  }

  const charged = {
    cost: '0.00007',
    marketCost: '0.0051',
    generationId: 'gen_01A2B3C4D5E6F7G8H9J0K1L2M',
  }

  const costs = expect.objectContaining({
    _cost: { amount: 0.007, currency: 'usd' },
  })

  it('should ingest the costs of generateText in cents', async () => {
    const { model, execute } = track(gateway(charged))

    await generateText({ model, prompt })

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs, {
      customer_id: customerId,
    })
  })

  it('should ingest the costs of streamText in cents', async () => {
    const { model, execute } = track(gateway(charged))

    await streamText({ model, prompt }).consumeStream()

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs, {
      customer_id: customerId,
    })
  })

  it.each<Record<string, string>>([
    {},
    { cost: 'unknown' },
    { cost: '0' },
    { cost: 'Infinity' },
    { cost: '1000' },
  ])('should not report a cost for %o', async (metadata) => {
    const { model, execute } = track(gateway(metadata))

    await generateText({ model, prompt })

    const [context] = execute.mock.calls[0] ?? []
    expect(context).not.toHaveProperty('_cost')
  })
})

describe('LLMStrategy with an OpenRouter model', () => {
  const openrouter = (
    raw: Record<string, JSONValue> | undefined,
    providerMetadata: ProviderMetadata = {
      openrouter: { provider: 'Anthropic', usage: { cost: 0.0001 } },
    },
  ) => {
    const usage = { ...breakdown, raw }

    return new MockLanguageModelV4({
      doGenerate: {
        content,
        warnings,
        finishReason: stop,
        usage,
        providerMetadata,
      },
      doStream: {
        stream: convertArrayToReadableStream([
          {
            type: 'finish' as const,
            finishReason: stop,
            usage,
            providerMetadata,
          },
        ]),
      },
    })
  }

  const byok = { cost: 0.0001, is_byok: true }

  const costs = (amount: number) =>
    expect.objectContaining({ _cost: { amount, currency: 'usd' } })

  it.each([
    [{ cost: 0.0042, is_byok: false }, 0.42],
    [{ ...byok, cost_details: { upstream_inference_cost: 0.002 } }, 0.21],
  ])('should ingest the cost of %o in cents', async (raw, amount) => {
    const { model, execute } = track(openrouter(raw))

    await streamText({ model, prompt }).consumeStream()

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs(amount), {
      customer_id: customerId,
    })
  })

  it('should not report a cost on AI SDK 5', async () => {
    const providerMetadata = {
      openrouter: {
        usage: { cost: 0.0001, costDetails: { upstreamInferenceCost: 0.002 } },
      },
    }
    const model = {
      ...v2(),
      doGenerate: async () => ({
        ...(await v2().doGenerate()),
        providerMetadata,
      }),
    }
    const { model: client, execute } = track(model)

    await generateText({ model: client, prompt })

    const [context] = execute.mock.calls[0] ?? []
    expect(context).not.toHaveProperty('_cost')
  })

  it('should prefer the cost of the Vercel AI Gateway', async () => {
    const { model, execute } = track(
      openrouter(
        { cost: 0.0042 },
        { gateway: { cost: '0.00007' }, openrouter: {} },
      ),
    )

    await generateText({ model, prompt })

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs(0.007), {
      customer_id: customerId,
    })
  })

  it.each([
    { raw: byok },
    { raw: { ...byok, cost_details: { upstream_inference_cost: null } } },
    { raw: { cost: 0.0042 }, providerMetadata: {} },
  ])('should not report a cost for %o', async ({ raw, providerMetadata }) => {
    const { model, execute } = track(openrouter(raw, providerMetadata))

    await generateText({ model, prompt })

    const [context] = execute.mock.calls[0] ?? []
    expect(context).not.toHaveProperty('_cost')
  })
})

describe('LLMStrategy with an OpenAI Responses model on Router', () => {
  const responses = (provider: string, raw: Record<string, JSONValue>) => {
    const usage = { ...breakdown, raw }

    return new MockLanguageModelV4({
      provider,
      doGenerate: { content, warnings, finishReason: stop, usage },
      doStream: {
        stream: convertArrayToReadableStream([
          { type: 'finish' as const, finishReason: stop, usage },
        ]),
      },
    })
  }

  const routerUsage = { input_tokens: 10, output_tokens: 5, cost: 0.0042 }

  it.each(['openai.responses', 'router.responses'])(
    'should ingest the cost a %s model reports in cents',
    async (provider) => {
      const { model, execute } = track(responses(provider, routerUsage))

      await streamText({ model, prompt }).consumeStream()

      expect(execute).toHaveBeenCalledExactlyOnceWith(
        expect.objectContaining({ _cost: { amount: 0.42, currency: 'usd' } }),
        { customer_id: customerId },
      )
    },
  )

  it.each([
    { provider: 'openai.responses', raw: { input_tokens: 10 } },
    { provider: 'openai.chat', raw: routerUsage },
    { provider: 'mock-provider', raw: routerUsage },
  ])('should not report a cost for %o', async ({ provider, raw }) => {
    const { model, execute } = track(responses(provider, raw))

    await generateText({ model, prompt })

    const [context] = execute.mock.calls[0] ?? []
    expect(context).not.toHaveProperty('_cost')
  })
})
