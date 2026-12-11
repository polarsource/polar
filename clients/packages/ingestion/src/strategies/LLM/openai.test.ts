import OpenAI from 'openai'
import { describe, expect, it, vi } from 'vitest'
import { LLMStrategy } from '.'

const customerId = 'test-customer-id'
const model = 'gpt-test'
const messages = [{ role: 'user' as const, content: 'Hello' }]

const chatUsage = {
  prompt_tokens: 10,
  completion_tokens: 5,
  total_tokens: 15,
  prompt_tokens_details: { cached_tokens: 4, cache_write_tokens: 2 },
  completion_tokens_details: { reasoning_tokens: 3 },
}

const responsesUsage = {
  input_tokens: 10,
  output_tokens: 5,
  total_tokens: 15,
  input_tokens_details: { cached_tokens: 4, cache_write_tokens: 2 },
  output_tokens_details: { reasoning_tokens: 3 },
}

const completion = {
  id: 'chatcmpl-1',
  object: 'chat.completion',
  created: 0,
  model,
  choices: [
    {
      index: 0,
      message: { role: 'assistant', content: '{"answer":"Hi"}' },
      finish_reason: 'stop',
    },
  ],
  usage: chatUsage,
}

const chunk = (delta: object, usage: object | null = null) => ({
  id: 'chatcmpl-1',
  object: 'chat.completion.chunk',
  created: 0,
  model,
  choices: usage ? [] : [{ index: 0, delta, finish_reason: null }],
  usage,
})

const response = (usage: object | null) => ({
  id: 'resp-1',
  object: 'response',
  created_at: 0,
  model,
  status: usage ? 'completed' : 'in_progress',
  output: [],
  usage,
})

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })

const events = (payloads: unknown[]) => {
  const text = payloads
    .map((payload) => `data: ${JSON.stringify(payload)}\n\n`)
    .concat('data: [DONE]\n\n')
    .join('')
  const bytes = new TextEncoder().encode(text)
  const middle = Math.floor(bytes.length / 2)

  return new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(bytes.slice(0, middle))
        controller.enqueue(bytes.slice(middle))
        controller.close()
      },
    }),
    { headers: { 'content-type': 'text/event-stream' } },
  )
}

const track = (reply: () => Response) => {
  const fetch = vi.fn(async (_input: unknown, _init?: RequestInit) => reply())
  const llm = new LLMStrategy(
    new OpenAI({ apiKey: 'test', fetch, maxRetries: 0 }),
  )
  const execute = vi.spyOn(llm, 'execute').mockResolvedValue()

  return { client: llm.client({ customer_id: customerId }), execute, fetch }
}

const sent = (fetch: ReturnType<typeof track>['fetch']) =>
  JSON.parse(String(fetch.mock.calls[0]?.[1]?.body))

const llm = {
  vendor: 'openai',
  model,
  inputTokens: 10,
  outputTokens: 5,
  totalTokens: 15,
}

const tenTokens = [
  {
    strategy: 'LLM',
    _llm: {
      ...llm,
      uncachedInputTokens: 4,
      cacheReadInputTokens: 4,
      cacheWriteInputTokens: 2,
      reasoningOutputTokens: 3,
    },
  },
  { customer_id: customerId },
]

describe('LLMStrategy with an OpenAI client', () => {
  it('should ingest the usage of a chat completion', async () => {
    const { client, execute, fetch } = track(() => json(completion))

    const result = await client.chat.completions.create({ model, messages })

    expect(result.choices[0]?.message.content).toBe('{"answer":"Hi"}')
    expect(fetch).toHaveBeenCalledOnce()
    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ingest the usage of a streamed chat completion', async () => {
    const { client, execute } = track(() =>
      events([
        chunk({ role: 'assistant', content: 'H' }),
        chunk({ content: 'i' }),
        chunk({}, chatUsage),
      ]),
    )

    const stream = await client.chat.completions.create({
      model,
      messages,
      stream: true,
      stream_options: { include_usage: true },
    })

    let text = ''
    for await (const part of stream) {
      text += part.choices[0]?.delta.content ?? ''
    }

    expect(text).toBe('Hi')
    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ask for the usage of a streamed chat completion', async () => {
    const stop = [{ index: 0, delta: {}, finish_reason: 'stop' }]
    const { client, execute, fetch } = track(() =>
      events([
        chunk({ role: 'assistant', content: 'Hi' }),
        { ...chunk({}), choices: stop },
        chunk({}, chatUsage),
      ]),
    )

    await client.chat.completions
      .stream({
        model,
        messages,
        stream_options: { include_obfuscation: false },
      })
      .finalChatCompletion()

    expect(sent(fetch).stream_options).toEqual({
      include_usage: true,
      include_obfuscation: false,
    })
    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should not ask for usage the request turned off', async () => {
    const { client, execute, fetch } = track(() =>
      events([chunk({ role: 'assistant', content: 'Hi' })]),
    )

    const stream = await client.chat.completions.create({
      model,
      messages,
      stream: true,
      stream_options: { include_usage: false },
    })
    const types: string[] = []
    for await (const part of stream) {
      types.push(part.object)
    }

    expect(types).toEqual(['chat.completion.chunk'])
    expect(sent(fetch).stream_options).toEqual({ include_usage: false })
    expect(execute).not.toHaveBeenCalled()
  })

  it('should ingest the usage of the SDK helpers', async () => {
    const { client, execute } = track(() => json(completion))

    const result = await client.chat.completions.parse({
      model,
      messages,
      response_format: {
        type: 'json_schema',
        json_schema: { name: 'answer', strict: true, schema: {} },
      },
    })

    expect(result.choices[0]?.message.parsed).toEqual({ answer: 'Hi' })
    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ingest the usage of a response', async () => {
    const { client, execute } = track(() => json(response(responsesUsage)))

    await client.responses.create({ model, input: 'Hello' })

    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ingest a compaction under the model of the request', async () => {
    const { client, execute } = track(() =>
      json({
        id: 'cmp-1',
        object: 'response.compaction',
        created_at: 0,
        output: [],
        usage: responsesUsage,
      }),
    )

    await client.responses.compact({ model, input: 'Hello' })

    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ingest usage whose token details are null', async () => {
    const { client, execute } = track(() =>
      json({
        ...completion,
        usage: {
          ...chatUsage,
          prompt_tokens_details: { cached_tokens: null },
          completion_tokens_details: null,
        },
      }),
    )

    await client.chat.completions.create({ model, messages })

    expect(execute).toHaveBeenCalledExactlyOnceWith(
      {
        strategy: 'LLM',
        _llm: { ...llm, uncachedInputTokens: 10 },
      },
      { customer_id: customerId },
    )
  })

  it('should ingest the usage of a streamed response once', async () => {
    const { client, execute, fetch } = track(() =>
      events([
        { type: 'response.created', response: response(null) },
        { type: 'response.output_text.delta', delta: 'Hi' },
        { type: 'response.completed', response: response(responsesUsage) },
      ]),
    )

    const stream = await client.responses.create({
      model,
      input: 'Hello',
      stream: true,
    })
    const types: string[] = []
    for await (const part of stream) {
      types.push(part.type)
    }

    expect(types).toEqual([
      'response.created',
      'response.output_text.delta',
      'response.completed',
    ])
    expect(sent(fetch)).toEqual({ model, input: 'Hello', stream: true })
    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should not ingest a retrieved response, completion or batch', async () => {
    const { client, execute } = track(() =>
      json({ ...response(responsesUsage), ...completion }),
    )

    await client.responses.retrieve('resp-1')
    await client.chat.completions.retrieve('chatcmpl-1')
    await client.batches.retrieve('batch-1')

    expect(execute).not.toHaveBeenCalled()
  })

  it('should not ingest a failed request', async () => {
    const { client, execute } = track(() =>
      json({ error: { message: 'Bad request' } }, 400),
    )

    await expect(
      client.chat.completions.create({ model, messages }),
    ).rejects.toThrow('Bad request')

    expect(execute).not.toHaveBeenCalled()
  })
})

describe('LLMStrategy with OpenRouter through an OpenAI client', () => {
  const byok = { cost: 0.0001, is_byok: true }

  const costed = (cost: object) =>
    track(() => json({ ...completion, usage: { ...chatUsage, ...cost } }))

  it.each([
    [{ cost: 0.0042, is_byok: false }, 0.42],
    [{ cost: 0.0042 }, 0.42],
    [{ ...byok, cost_details: { upstream_inference_cost: 0.002 } }, 0.21],
    [
      {
        ...byok,
        cost_details: {
          upstream_inference_cost: null,
          upstream_inference_prompt_cost: 0.0015,
          upstream_inference_completions_cost: 0.0005,
        },
      },
      0.21,
    ],
  ])('should ingest the cost of %o in cents', async (cost, amount) => {
    const { client, execute } = costed(cost)

    await client.chat.completions.create({ model, messages })

    expect(execute).toHaveBeenCalledExactlyOnceWith(
      { ...tenTokens[0], _cost: { amount, currency: 'usd' } },
      { customer_id: customerId },
    )
  })

  it.each([
    {},
    byok,
    { ...byok, cost_details: { upstream_inference_cost: null } },
    { cost: -0.0042 },
    { cost: '0.0042' },
  ])('should ingest no cost for %o', async (cost) => {
    const { client, execute } = costed(cost)

    await client.chat.completions.create({ model, messages })

    expect(execute).toHaveBeenCalledExactlyOnceWith(...tenTokens)
  })

  it('should ingest the cost of a streamed chat completion', async () => {
    const { client, execute } = track(() =>
      events([
        chunk({ role: 'assistant', content: 'Hi' }),
        chunk({}, { ...chatUsage, cost: 0.0042, is_byok: false }),
      ]),
    )

    const stream = await client.chat.completions.create({
      model,
      messages,
      stream: true,
    })
    await stream.toReadableStream().pipeTo(new WritableStream())

    expect(execute).toHaveBeenCalledExactlyOnceWith(
      { ...tenTokens[0], _cost: { amount: 0.42, currency: 'usd' } },
      { customer_id: customerId },
    )
  })

  it('should ingest the BYOK cost of a streamed response', async () => {
    const usage = {
      ...responsesUsage,
      ...byok,
      cost_details: {
        upstream_inference_cost: null,
        upstream_inference_input_cost: 0.0015,
        upstream_inference_output_cost: 0.0005,
      },
    }
    const { client, execute } = track(() =>
      events([{ type: 'response.completed', response: response(usage) }]),
    )

    const stream = await client.responses.create({
      model,
      input: 'Hello',
      stream: true,
    })
    await stream.toReadableStream().pipeTo(new WritableStream())

    expect(execute).toHaveBeenCalledExactlyOnceWith(
      { ...tenTokens[0], _cost: { amount: 0.21, currency: 'usd' } },
      { customer_id: customerId },
    )
  })
})

describe('LLMStrategy with Router through an OpenAI client', () => {
  const costs = { ...tenTokens[0], _cost: { amount: 0.42, currency: 'usd' } }

  it('should ingest the cost of a response', async () => {
    const { client, execute } = track(() =>
      json(response({ ...responsesUsage, cost: 0.0042 })),
    )

    await client.responses.create({ model, input: 'Hello' })

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs, {
      customer_id: customerId,
    })
  })

  it('should ingest the cost of a streamed response', async () => {
    const { client, execute } = track(() =>
      events([
        {
          type: 'response.completed',
          response: response({ ...responsesUsage, cost: 0.0042 }),
        },
      ]),
    )

    const stream = await client.responses.create({
      model,
      input: 'Hello',
      stream: true,
    })
    await stream.toReadableStream().pipeTo(new WritableStream())

    expect(execute).toHaveBeenCalledExactlyOnceWith(costs, {
      customer_id: customerId,
    })
  })
})
