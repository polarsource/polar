/**
 * This oracle owns the `_cost` that every event `LLMStrategy` sends carries,
 * checked on the event the tracker receives. It owns `cost.ts` (`cents`,
 * `reportedCost`), the AI SDK's choice of reported cost, and the cost branch
 * of `PolarIngestion.schedule`.
 *
 * ```ts
 * gateway model, providerMetadata.gateway.cost '0.00007'   // → _cost { amount: 0.007, currency: 'usd' }
 * OpenRouter BYOK { cost: 0.0001, upstream_inference_cost: 0.002 }
 *                                                          // → _cost { amount: 0.21, currency: 'usd' }
 * reported '0' | 'Infinity' | ≥ $1000 | BYOK without upstream
 *                                                          // → the event, with its _llm, and no _cost
 * .cost(() => ({ amount: 3, currency: 'USD' }))            // → _cost { amount: 3, currency: 'usd' }, whatever was reported
 * .cost(ctx => ({ amount: ctx._llm.totalTokens * 0.0005, currency: 'usd' }))
 *                                                          // → 9 tokens: _cost { amount: 0.0045, currency: 'usd' }
 * ```
 *
 * The README's own `cost()` example multiplies a token count by `0.0005`. For
 * 9 tokens that is `0.0045000000000000005` in a double, 19 decimals, and the
 * API's cost metadata takes at most 12: the server rejects the whole event,
 * token usage included, and the ingestion queue drops it as a permanent
 * error. The same limit applies to a cost a provider reports.
 *
 * Two parts decide every `_cost`. The conversion turns a USD amount into
 * cents the API accepts: at most 12 decimals, under 100,000 cents, currency
 * `usd`, or no `_cost` at all, never a rejected event. The precedence makes a
 * `cost()` resolver's object win over whatever the provider reported.
 *
 * The laws:
 *
 * - reported cost becomes cents: for every cost a provider reports (the
 *   Vercel AI Gateway's `providerMetadata.gateway.cost`, OpenRouter's
 *   `usage.cost`) worth between 0 and 100,000 cents, `_cost` is that USD
 *   amount times 100 in `usd`, exactly when it has at most 12 decimals of
 *   cents, else rounded to 12 ("The amount is in cents", README; Decision by
 *   Abris Simon (GitHub simonxabris), 2026-12-08: keep every decimal the API
 *   accepts).
 * - an out-of-range cost is left off, not the event: for every reported cost
 *   that is zero or less, not a finite number, or 100,000 cents or more, the
 *   event is still sent with its `_llm`, without `_cost` (commit fc0bf00ded:
 *   "Send the event without a cost instead").
 * - BYOK cost includes the provider: for every OpenRouter call with
 *   `is_byok: true`, the cost is OpenRouter's fee plus the upstream cost,
 *   `upstream_inference_cost` or else the prompt and completion (or input and
 *   output) parts, and no cost when the upstream is incomplete (CHANGELOG
 *   1.0: "the cost includes the provider's charge as well as OpenRouter's
 *   fee"; Decision by Abris Simon (GitHub simonxabris), 2026-12-08: no fee
 *   alone).
 * - the API accepts every cost the SDK sends: for every event, a `_cost`
 *   has at most 12 decimals, at most 17 digits, and currency `usd`
 *   (`server/polar/event/schemas.py` `CostMetadata`).
 * - cost() wins: for every `cost()` that returns a cost object, `_cost` is
 *   that object, with the currency lowercased and the amount rounded to 12
 *   decimals when it has more, whatever the provider reported, and no
 *   `_cost` when the API would still reject it (README: "`cost()` still takes
 *   precedence if you set it"; Decision by Abris Simon (GitHub simonxabris),
 *   2026-12-08: the SDK cleans up `cost()` output like reported costs).
 * - every path agrees: for every OpenRouter usage, AI SDK `doGenerate` and
 *   `doStream` and the OpenAI client's JSON and streamed responses send the
 *   same `_cost`.
 * - no throw on valid input: for every provider response, a cost field in an
 *   unexpected shape never makes the call throw, log a failure, or lose the
 *   event's token counts (`openai.ts`: "a cost in an unexpected shape keeps
 *   the token counts").
 *
 * The model reads the decimal a value means: a decimal string as written, a
 * number by its shortest form, the one JSON carries. It computes in exact
 * decimals over BigInt, never in doubles, so it shares no rounding with the
 * code. When more than 12 decimals need rounding, either neighbour on the
 * 12-decimal grid is allowed: the rounding mode is not part of the contract.
 * The driver runs the real `LLMStrategy` client against fake providers and
 * records the events the tracker gets, each `console.error` (the strategy
 * logs and swallows a failed ingestion), and whether the call threw.
 *
 * Limits: a `cost()` that returns nothing is not checked, nor a string
 * amount with more than 12 decimals. Gateway strings are generated as
 * decimals: other strings that `Number()` reads, such as `0x10`, are not.
 * The Anthropic and TanStack AI paths are not driven here.
 */
import OpenAI from 'openai'
import fc from 'fast-check'
import {
  differs,
  oracleProperty,
  pass,
  violation,
  type Observation,
  type Verdict,
} from '@tanstack/oracles'
import type { models } from '@polar-sh/sdk/2027-01'
import type { EventInput } from '@polar-sh/sdk/metering'
import type { LLMStrategy, LLMStrategyAISDK } from '.'

// ── Histories ───────────────────────────────────────────────────────────────

type Num =
  | {
      kind: 'dec'
      neg: boolean
      whole: number
      frac: string
      form: 'number' | 'string'
    }
  | { kind: 'product'; tokens: number; rate: number }
  | {
      kind: 'special'
      value: 'NaN' | 'Infinity' | '-Infinity' | 'str:NaN' | 'str:abc' | 'str:'
    }

type Field =
  | { kind: 'absent' }
  | { kind: 'null' }
  | { kind: 'odd'; value: 'string' | 'object' | 'array' | 'bool' }
  | Num

type Details =
  | { kind: 'absent' }
  | { kind: 'null' }
  | {
      kind: 'parts'
      total: Field
      prompt: Field
      completions: Field
      input: Field
      output: Field
    }

type Report =
  | { kind: 'none' }
  | { kind: 'gateway'; cost: Num }
  | {
      kind: 'openrouter'
      cost: Field
      byok: 'true' | 'false' | 'null' | 'absent'
      details: Details
    }

type Path = 'generate' | 'stream' | 'openai-json' | 'openai-sse'

type Resolver = {
  amount: Num
  currency: 'usd' | 'USD' | 'Usd' | 'eur' | ''
} | null

type History = {
  paths: ReadonlyArray<Path>
  report: Report
  resolver: Resolver
  meta: boolean
  input: number
  output: number
}

const digit = fc.constantFrom('0', '1', '2', '3', '4', '5', '6', '7', '8', '9')
const frac = fc.string({ unit: digit, maxLength: 16 })
const form = fc.constantFrom('number' as const, 'string' as const)

const dec = (whole: fc.Arbitrary<number>, neg: fc.Arbitrary<boolean>) =>
  fc.record({ kind: fc.constant('dec' as const), neg, whole, frac, form })

const product = fc.record({
  kind: fc.constant('product' as const),
  tokens: fc.integer({ min: 1, max: 200_000 }),
  rate: fc.constantFrom(0.0005, 0.000003, 0.07, 0.1, 0.3, 1.1),
})

const special = fc.record({
  kind: fc.constant('special' as const),
  value: fc.constantFrom(
    'NaN' as const,
    'Infinity' as const,
    '-Infinity' as const,
    'str:NaN' as const,
    'str:abc' as const,
    'str:' as const,
  ),
})

// USD amounts under $1000, so most fall inside the 100,000-cent range
const smallUsd = dec(fc.integer({ min: 0, max: 999 }), fc.constant(false))
const anyUsd = fc.oneof(
  { arbitrary: smallUsd, weight: 3 },
  { arbitrary: dec(fc.integer({ min: 0, max: 1e9 }), fc.boolean()), weight: 2 },
  { arbitrary: product, weight: 2 },
  { arbitrary: special, weight: 1 },
)

// OpenRouter's usage fields are JSON numbers; a string or object is an odd shape
const numberUsd = dec(fc.integer({ min: 0, max: 999 }), fc.boolean()).map(
  (n) => ({ ...n, form: 'number' as const }),
  (value) => {
    const n = value as Num
    if (n.kind !== 'dec' || n.form !== 'number') throw new Error('not a number')
    return n
  },
)
const odd = fc.record({
  kind: fc.constant('odd' as const),
  value: fc.constantFrom(
    'string' as const,
    'object' as const,
    'array' as const,
    'bool' as const,
  ),
})
// Records, not constants, so a hand-built history can be taken back
const missing = fc.record({
  kind: fc.constantFrom('absent' as const, 'null' as const),
})
const noReport = fc.record({ kind: fc.constant('none' as const) })
const field = (oddWeight: number) =>
  fc.oneof(
    { arbitrary: numberUsd, weight: 6 },
    { arbitrary: missing, weight: 2 },
    { arbitrary: odd, weight: oddWeight },
  )
const details = (oddWeight: number) =>
  fc.oneof(
    { arbitrary: missing, weight: 1 },
    {
      arbitrary: fc.record({
        kind: fc.constant('parts' as const),
        total: field(oddWeight),
        prompt: field(oddWeight),
        completions: field(oddWeight),
        input: field(oddWeight),
        output: field(oddWeight),
      }),
      weight: 4,
    },
  )

const openRouter = (
  byok: fc.Arbitrary<'true' | 'false' | 'null' | 'absent'>,
  oddWeight: number,
) =>
  fc.record({
    kind: fc.constant('openrouter' as const),
    cost: field(oddWeight),
    byok,
    details: details(oddWeight),
  })

const anyByok = fc.constantFrom(
  'true' as const,
  'false' as const,
  'null' as const,
  'absent' as const,
)
const notByok = fc.constantFrom(
  'false' as const,
  'null' as const,
  'absent' as const,
)
const gateway = (cost: fc.Arbitrary<Num>) =>
  fc.record({ kind: fc.constant('gateway' as const), cost })

const aiSdkPath = fc.constantFrom('generate' as const, 'stream' as const)
const anyPath = fc.constantFrom(
  'generate' as const,
  'stream' as const,
  'openai-json' as const,
  'openai-sse' as const,
)

const resolver = fc.record({
  amount: anyUsd,
  currency: fc.constantFrom(
    'usd' as const,
    'USD' as const,
    'Usd' as const,
    'eur' as const,
    '' as const,
  ),
})

const call = (
  path: fc.Arbitrary<Path>,
  report: fc.Arbitrary<Report>,
  cost: fc.Arbitrary<Resolver>,
) =>
  fc.record({
    paths: fc.tuple(path),
    report,
    resolver: cost,
    meta: fc.boolean(),
    input: fc.integer({ min: 0, max: 200_000 }),
    output: fc.integer({ min: 0, max: 10_000 }),
  })

// A gateway cost only exists on AI SDK models
const anyCall = (
  cost: fc.Arbitrary<Resolver>,
  oddWeight: number,
): fc.Arbitrary<History> =>
  fc.oneof(
    call(
      aiSdkPath,
      fc.oneof(gateway(anyUsd), openRouter(anyByok, oddWeight), noReport),
      cost,
    ),
    call(
      fc.constantFrom('openai-json' as const, 'openai-sse' as const),
      fc.oneof(openRouter(anyByok, oddWeight), noReport),
      cost,
    ),
  )

const noResolver = fc.constant(null)

// ── Exact decimals ──────────────────────────────────────────────────────────

/** `n × 10^-s`, with no trailing zero in `n` while `s > 0`. */
type Dec = { n: bigint; s: number }

const normal = ({ n, s }: Dec): Dec => {
  while (s > 0 && n % 10n === 0n) {
    n /= 10n
    s -= 1
  }
  return { n, s }
}

const parseDec = (text: string): Dec | undefined => {
  const match = /^(-?)(\d+)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(text)
  if (!match) return undefined
  const [, sign, whole, fraction = '', exponent = '0'] = match
  let n = BigInt(whole + fraction) * (sign === '-' ? -1n : 1n)
  let s = fraction.length - Number(exponent)
  if (s < 0) {
    n *= 10n ** BigInt(-s)
    s = 0
  }
  return normal({ n, s })
}

const align = (a: Dec, b: Dec): [bigint, bigint, number] => {
  const s = Math.max(a.s, b.s)
  return [a.n * 10n ** BigInt(s - a.s), b.n * 10n ** BigInt(s - b.s), s]
}

const add = (a: Dec, b: Dec): Dec => {
  const [x, y, s] = align(a, b)
  return normal({ n: x + y, s })
}

const timesHundred = (d: Dec): Dec =>
  d.s >= 2
    ? normal({ n: d.n, s: d.s - 2 })
    : { n: d.n * 10n ** BigInt(2 - d.s), s: 0 }

const show = ({ n, s }: Dec): string => {
  const digits = (n < 0n ? -n : n).toString().padStart(s + 1, '0')
  const sign = n < 0n ? '-' : ''
  return s === 0
    ? sign + digits
    : `${sign}${digits.slice(0, -s)}.${digits.slice(-s)}`
}

const floorDiv = (a: bigint, b: bigint) => {
  const q = a / b
  return a % b !== 0n && a < 0n ? q - 1n : q
}

/** The value itself when it has at most 12 decimals, else both grid neighbours. */
const onGrid = (d: Dec): ReadonlyArray<Dec> => {
  if (d.s <= 12) return [d]
  const q = 10n ** BigInt(d.s - 12)
  const down = floorDiv(d.n, q)
  return [normal({ n: down, s: 12 }), normal({ n: down + 1n, s: 12 })]
}

const LIMIT: Dec = { n: 100_000n, s: 0 }
const sign = (d: Dec) => (d.n > 0n ? 1 : d.n < 0n ? -1 : 0)
const lessThanLimit = (d: Dec) => {
  const [x, y] = align({ n: d.n < 0n ? -d.n : d.n, s: d.s }, LIMIT)
  return x < y
}

// ── The plan: the concrete values each history sends ────────────────────────

const valueOf = (num: Num): number | string => {
  switch (num.kind) {
    case 'dec': {
      const text = `${num.neg ? '-' : ''}${num.whole}${num.frac ? `.${num.frac}` : ''}`
      return num.form === 'number' ? Number(text) : text
    }
    case 'product':
      return num.tokens * num.rate
    case 'special':
      return num.value.startsWith('str:')
        ? num.value.slice(4)
        : Number(num.value)
  }
}

const oddValue = { string: '0.5', object: {}, array: [], bool: true }

const fieldValue = (f: Field): unknown =>
  f.kind === 'absent' || f.kind === 'null'
    ? null
    : f.kind === 'odd'
      ? oddValue[f.value]
      : valueOf(f)

const openRouterUsage = (report: Report & { kind: 'openrouter' }) => {
  const usage: Record<string, unknown> = {}
  const put = (target: Record<string, unknown>, key: string, f: Field) => {
    if (f.kind !== 'absent') target[key] = fieldValue(f)
  }
  put(usage, 'cost', report.cost)
  if (report.byok !== 'absent')
    usage.is_byok = report.byok === 'null' ? null : report.byok === 'true'
  if (report.details.kind === 'null') usage.cost_details = null
  if (report.details.kind === 'parts') {
    const parts: Record<string, unknown> = {}
    put(parts, 'upstream_inference_cost', report.details.total)
    put(parts, 'upstream_inference_prompt_cost', report.details.prompt)
    put(
      parts,
      'upstream_inference_completions_cost',
      report.details.completions,
    )
    put(parts, 'upstream_inference_input_cost', report.details.input)
    put(parts, 'upstream_inference_output_cost', report.details.output)
    usage.cost_details = parts
  }
  return usage
}

type Plan = History & {
  gatewayCost?: number | string
  openRouterUsage?: Record<string, unknown>
  resolved?: { amount: number | string; currency: string }
}

const resolve = (history: History): Plan => ({
  ...history,
  ...(history.report.kind === 'gateway'
    ? { gatewayCost: valueOf(history.report.cost) }
    : {}),
  ...(history.report.kind === 'openrouter'
    ? { openRouterUsage: openRouterUsage(history.report) }
    : {}),
  ...(history.resolver
    ? {
        resolved: {
          amount: valueOf(history.resolver.amount),
          currency: history.resolver.currency,
        },
      }
    : {}),
})

// ── The model ───────────────────────────────────────────────────────────────

type Cost = { amount: number | string; currency: string }

type Expected = {
  /** Every `_cost` the laws allow; `null` stands for no `_cost`. */
  costs: ReadonlyArray<Cost | null>
  input: number
  rounded: boolean
}

/** The decimal a value means: a decimal string as written, a number by its shortest form. */
const meaning = (value: unknown): Dec | undefined => {
  if (typeof value === 'number')
    return Number.isFinite(value) ? parseDec(String(value)) : undefined
  if (typeof value === 'string') return parseDec(value)
  return undefined
}

/** A JSON number field of OpenRouter's usage: absent and null are missing. */
type Read =
  | { kind: 'missing' }
  | { kind: 'number'; value: Dec }
  | { kind: 'odd' }
const read = (f: Field): Read => {
  if (f.kind === 'absent' || f.kind === 'null') return { kind: 'missing' }
  if (f.kind === 'odd') return { kind: 'odd' }
  const value = fieldValue(f)
  const d = typeof value === 'number' ? meaning(value) : undefined
  return d ? { kind: 'number', value: d } : { kind: 'odd' }
}

const fieldsOf = (
  report: Report & { kind: 'openrouter' },
): ReadonlyArray<Field> =>
  report.details.kind === 'parts'
    ? [
        report.cost,
        report.details.total,
        report.details.prompt,
        report.details.completions,
        report.details.input,
        report.details.output,
      ]
    : [report.cost]

/** OpenRouter's cost in USD: the fee, plus the upstream cost under BYOK (law: BYOK cost includes the provider). */
const openRouterUsd = (
  report: Report & { kind: 'openrouter' },
): Dec | undefined => {
  // An odd shape anywhere makes the usage unreadable, so no cost
  if (fieldsOf(report).some((f) => read(f).kind === 'odd')) return undefined
  const fee = read(report.cost)
  if (fee.kind !== 'number' || sign(fee.value) < 0) return undefined
  if (report.byok !== 'true') return fee.value
  const d = report.details
  if (d.kind !== 'parts') return undefined
  const amount = (r: Read) =>
    r.kind === 'number' && sign(r.value) >= 0 ? r.value : undefined
  const total = read(d.total)
  if (total.kind !== 'missing') {
    const upstream = amount(total)
    return upstream && add(fee.value, upstream)
  }
  const either = (a: Field, b: Field) => {
    const first = read(a)
    return first.kind === 'missing' ? read(b) : first
  }
  const input = amount(either(d.prompt, d.input))
  const output = amount(either(d.completions, d.output))
  return input && output && add(add(fee.value, input), output)
}

const reportedUsd = (plan: Plan): Dec | undefined => {
  switch (plan.report.kind) {
    case 'none':
      return undefined
    case 'gateway':
      return meaning(plan.gatewayCost)
    case 'openrouter':
      return openRouterUsd(plan.report)
  }
}

/** Law: reported cost becomes cents, and an out-of-range cost is left off. */
const reportedCosts = (usd: Dec | undefined): ReadonlyArray<Cost | null> => {
  if (!usd) return [null]
  return onGrid(timesHundred(usd)).map((cents) =>
    sign(cents) > 0 && lessThanLimit(cents)
      ? { amount: Number(show(cents)), currency: 'usd' }
      : null,
  )
}

/** Law: cost() wins, cleaned up to what the API accepts. */
const resolverCosts = (resolved: Cost): ReadonlyArray<Cost | null> => {
  if (resolved.currency.toLowerCase() !== 'usd') return [null]
  const d = meaning(resolved.amount)
  if (!d) return [null]
  if (d.s <= 12)
    return [
      lessThanLimit(d) ? { amount: resolved.amount, currency: 'usd' } : null,
    ]
  return onGrid(d).flatMap((rounded) =>
    lessThanLimit(rounded)
      ? [
          { amount: Number(show(rounded)), currency: 'usd' },
          ...(typeof resolved.amount === 'string'
            ? [{ amount: show(rounded), currency: 'usd' }]
            : []),
        ]
      : [null],
  )
}

const model = (plan: Plan): Expected => {
  if (plan.resolved) {
    const d = meaning(plan.resolved.amount)
    return {
      costs: resolverCosts(plan.resolved),
      input: plan.input,
      rounded: d !== undefined && d.s > 12,
    }
  }
  const usd = reportedUsd(plan)
  return {
    costs: reportedCosts(usd),
    input: plan.input,
    rounded: usd !== undefined && timesHundred(usd).s > 12,
  }
}

// ── The driver ──────────────────────────────────────────────────────────────

const json = (body: unknown) =>
  new Response(JSON.stringify(body), {
    headers: { 'content-type': 'application/json' },
  })

const sse = (payloads: ReadonlyArray<unknown>) =>
  new Response(
    payloads
      .map((payload) => `data: ${JSON.stringify(payload)}\n\n`)
      .concat('data: [DONE]\n\n')
      .join(''),
    { headers: { 'content-type': 'text/event-stream' } },
  )

const chatUsage = (plan: Plan) => ({
  prompt_tokens: plan.input,
  completion_tokens: plan.output,
  total_tokens: plan.input + plan.output,
  ...plan.openRouterUsage,
})

const completion = (plan: Plan) => ({
  id: 'chatcmpl-1',
  object: 'chat.completion',
  created: 0,
  model: 'gpt-test',
  choices: [
    {
      index: 0,
      message: { role: 'assistant', content: 'Hi' },
      finish_reason: 'stop',
    },
  ],
  usage: chatUsage(plan),
})

const chunk = (plan: Plan, last: boolean) => ({
  id: 'chatcmpl-1',
  object: 'chat.completion.chunk',
  created: 0,
  model: 'gpt-test',
  choices: last
    ? []
    : [{ index: 0, delta: { content: 'Hi' }, finish_reason: null }],
  usage: last ? chatUsage(plan) : null,
})

const aiSdkModel = (plan: Plan): LLMStrategyAISDK => {
  const usage = {
    inputTokens: plan.input,
    outputTokens: plan.output,
    totalTokens: plan.input + plan.output,
    ...(plan.openRouterUsage ? { raw: plan.openRouterUsage } : {}),
  }
  const providerMetadata =
    plan.report.kind === 'gateway'
      ? { gateway: { cost: plan.gatewayCost } }
      : plan.report.kind === 'openrouter'
        ? { openrouter: {} }
        : undefined
  return {
    provider: 'test-provider',
    modelId: 'test-model',
    doGenerate: async () => ({ usage, providerMetadata }),
    doStream: async () => ({
      stream: new ReadableStream({
        start(controller) {
          controller.enqueue({ type: 'text-delta' })
          controller.enqueue({ type: 'finish', usage, providerMetadata })
          controller.close()
        },
      }),
    }),
  }
}

const drain = async (stream: ReadableStream<unknown>) => {
  const reader = stream.getReader()
  while (!(await reader.read()).done) {
    // read to the end, so the finish chunk is metered
  }
}

const runPath = async (
  plan: Plan,
  path: Path,
  track: (event: EventInput) => Promise<void>,
) => {
  // Imported here, so a module that fails to load is a failed call, not a setup error
  const { LLMStrategy } = await import('.')
  const { Ingestion } = await import('../../ingestion')
  const strategy = <T extends LLMStrategy<never>>(llm: T) => {
    const attached = Ingestion({ track }).strategy(llm)
    const resolved = plan.resolved
    if (resolved)
      attached.cost(() => ({ ...resolved }) as models.CostMetadataInput)
    attached.ingest(
      'ai_usage',
      plan.meta ? () => ({ route: '/chat' }) : undefined,
    )
    return attached
  }
  const customer = { customer_id: 'customer' }

  if (path === 'generate' || path === 'stream') {
    const client = strategy(
      new LLMStrategy(aiSdkModel(plan)) as LLMStrategy<never>,
    ).client(customer) as unknown as LLMStrategyAISDK
    if (path === 'generate') await client.doGenerate(undefined as never)
    else await drain((await client.doStream(undefined as never)).stream)
    return
  }

  const reply = () =>
    path === 'openai-json'
      ? json(completion(plan))
      : sse([chunk(plan, false), chunk(plan, true)])
  const openai = new OpenAI({
    apiKey: 'test',
    maxRetries: 0,
    fetch: async () => reply(),
  })
  const client = strategy(
    new LLMStrategy(openai) as unknown as LLMStrategy<never>,
  ).client(customer) as unknown as OpenAI
  const messages = [{ role: 'user' as const, content: 'Hello' }]
  if (path === 'openai-json') {
    await client.chat.completions.create({ model: 'gpt-test', messages })
    return
  }
  const stream = await client.chat.completions.create({
    model: 'gpt-test',
    messages,
    stream: true,
  })
  for await (const _ of stream) {
    // consume every chunk, so the usage chunk is metered
  }
}

type Sent = { cost: Cost | null; tokens: unknown }

const driver = async (
  plan: Plan,
  observe: (checkpoint: string, value: unknown) => void,
) => {
  const original = console.error
  const logged: Array<string> = []
  console.error = (...args: Array<unknown>) => {
    logged.push(args.map(String).join(' '))
  }
  try {
    for (const path of plan.paths) {
      const sent: Array<Sent> = []
      try {
        await runPath(plan, path, async (event) => {
          const metadata = (event.metadata ?? {}) as Record<string, unknown>
          const cost = metadata._cost as Cost | undefined
          const llm = metadata._llm as Record<string, unknown> | undefined
          sent.push({
            cost: cost
              ? { amount: cost.amount, currency: cost.currency }
              : null,
            tokens: llm && {
              input: llm.input_tokens,
              output: llm.output_tokens,
              total: llm.total_tokens,
              uncached: llm.uncached_input_tokens,
            },
          })
        })
        observe('threw', null)
      } catch (error) {
        observe('threw', String(error))
      }
      observe('events', { path, sent })
    }
  } finally {
    console.error = original
  }
  observe('logged', logged)
}

// ── The check ───────────────────────────────────────────────────────────────

const sentOf = (observations: ReadonlyArray<Observation>) =>
  observations
    .filter((o) => o.checkpoint === 'events')
    .map((o) => o.value as { path: Path; sent: ReadonlyArray<Sent> })

const sameCost = (a: Cost | null, b: Cost | null) =>
  a === null || b === null
    ? a === b
    : a.currency === b.currency &&
      typeof a.amount === typeof b.amount &&
      (Object.is(a.amount, b.amount) || a.amount === b.amount)

/**
 * Every call returns, logs nothing, and sends exactly one event with its token
 * counts. A metadata resolver replaces the event's metadata, `_llm` included.
 */
const delivered = (
  law: string,
  plan: Plan,
  observations: ReadonlyArray<Observation>,
): Verdict | undefined => {
  for (const o of observations) {
    if (o.checkpoint === 'threw' && o.value !== null)
      return violation('threw', `the call threw: ${String(o.value)}`, law)
    if (o.checkpoint === 'logged' && (o.value as Array<string>).length > 0)
      return differs(
        'logged',
        law,
        o.value,
        [],
        'the strategy logged a failure',
      )
  }
  for (const { path, sent } of sentOf(observations)) {
    const verdict =
      differs(
        'events',
        law,
        sent.length,
        1,
        `${path} sent ${sent.length} events`,
      ) ??
      differs(
        'events',
        law,
        sent[0]?.tokens,
        plan.meta
          ? undefined
          : {
              input: plan.input,
              output: plan.output,
              total: plan.input + plan.output,
              uncached: plan.input,
            },
        `${path} lost the token counts`,
      )
    if (verdict) return verdict
  }
  return undefined
}

const costIsAllowed =
  (law: string) =>
  (
    plan: Plan,
    observations: ReadonlyArray<Observation>,
    expected: Expected,
  ) => {
    const failure = delivered(law, plan, observations)
    if (failure) return failure
    for (const { path, sent } of sentOf(observations)) {
      const cost = sent[0]?.cost ?? null
      if (!expected.costs.some((allowed) => sameCost(allowed, cost)))
        return violation(
          'events',
          `${path} sent a _cost the laws do not allow`,
          law,
          {
            actual: cost,
            expected:
              expected.costs.length === 1 ? expected.costs[0] : expected.costs,
          },
        )
    }
    return pass
  }

/** The API's `CostMetadata`: at most 12 decimals, at most 17 digits, currency `usd`. */
const accepted = (cost: Cost): boolean => {
  const d = meaning(cost.amount)
  if (!d || cost.currency !== 'usd') return false
  const digits = (d.n < 0n ? -d.n : d.n).toString().length
  return d.s <= 12 && Math.max(digits, d.s) <= 17 && lessThanLimit(d)
}

// ── Reach ───────────────────────────────────────────────────────────────────

const reached = (plan: Plan, _trace: unknown, expected: Expected) => {
  const states: Array<string> = []
  if (expected.rounded) states.push('rounded')
  if (expected.costs.every((c) => c === null)) states.push('no cost')
  if (plan.paths.some((p) => p === 'stream' || p === 'openai-sse'))
    states.push('streamed')
  if (plan.report.kind === 'openrouter' && plan.report.byok === 'true')
    states.push('byok')
  return states
}
const STATES = ['rounded', 'no cost', 'streamed', 'byok'] as const
const measuredBut = (...required: ReadonlyArray<string>) =>
  STATES.filter((state) => !required.includes(state))

const SEED = 20261208

const common = {
  resolve,
  model: (plan: Plan) => model(plan),
  reached,
  driver,
} as const

const dec15 = (frac: string, form: 'number' | 'string' = 'string'): Num => ({
  kind: 'dec',
  neg: false,
  whole: 0,
  frac,
  form,
})

const absent: Field = { kind: 'absent' }
const byokUsage = (
  fee: Field,
  parts: Partial<
    Record<'total' | 'prompt' | 'completions' | 'input' | 'output', Field>
  >,
): Report => ({
  kind: 'openrouter',
  cost: fee,
  byok: 'true',
  details: {
    kind: 'parts',
    total: parts.total ?? absent,
    prompt: parts.prompt ?? absent,
    completions: parts.completions ?? absent,
    input: parts.input ?? absent,
    output: parts.output ?? absent,
  },
})
const usdNumber = (frac: string, neg = false): Num => ({
  kind: 'dec',
  neg,
  whole: 0,
  frac,
  form: 'number',
})

/** Replaces the `_cost` of every sent event, keeping its token counts. */
const withCost =
  (cost: Cost | null) =>
  (trace: ReadonlyArray<Observation>): ReadonlyArray<Observation> =>
    trace.map((o) => {
      if (o.checkpoint !== 'events') return o
      const value = o.value as { path: Path; sent: ReadonlyArray<Sent> }
      return {
        ...o,
        value: { ...value, sent: value.sent.map((s) => ({ ...s, cost })) },
      }
    })

// ── Laws ────────────────────────────────────────────────────────────────────

const REPORTED = 'reported cost becomes cents'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/reported-cost-becomes-cents',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      'For every cost a provider reports worth between 0 and 100,000 cents, _cost is the USD amount times 100 in usd, exact when it has at most 12 decimals of cents, else rounded to 12.',
    authority:
      'README "The amount is in cents"; Decision by Abris Simon (GitHub simonxabris), 2026-12-08: keep every decimal the API accepts.',
    limits:
      'Gateway strings are decimals only. The rounding mode beyond 12 decimals is free: either grid neighbour passes.',
  },
  histories: {
    arbitrary: fc.oneof(
      call(
        aiSdkPath,
        fc.oneof(gateway(fc.oneof(smallUsd, product)), openRouter(notByok, 0)),
        noResolver,
      ),
      call(
        fc.constantFrom('openai-json' as const, 'openai-sse' as const),
        openRouter(notByok, 0),
        noResolver,
      ),
    ),
    states: ['rounded'],
    measured: measuredBut('rounded'),
    runs: 100,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: 'a gateway cost with 15 decimals of USD',
        enters: ['rounded'],
        build: (h): History => ({
          ...h,
          paths: ['generate'],
          report: { kind: 'gateway', cost: dec15('000000000012345') },
        }),
      },
    ],
  },
  check: costIsAllowed(REPORTED),
  calibrations: [
    {
      name: 'a cent too much',
      law: REPORTED,
      history: { constructed: 'a gateway cost with 15 decimals of USD' },
      corrupt: withCost({ amount: 1, currency: 'usd' }),
    },
  ],
})

const LEFT_OFF = 'an out-of-range cost is left off, not the event'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/out-of-range-cost-is-left-off',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      'For every reported cost that is zero or less, not a finite number, or 100,000 cents or more, the event is still sent with its _llm, without _cost.',
    authority:
      'Commit fc0bf00ded: "Send the event without a cost instead"; README "those events have no cost unless you set cost()".',
    limits:
      'Strings other than decimals and the special values are not generated.',
  },
  histories: {
    arbitrary: call(
      aiSdkPath,
      gateway(
        fc.oneof(
          dec(fc.integer({ min: 1000, max: 1e9 }), fc.boolean()),
          dec(fc.constant(0), fc.boolean()),
          special,
        ),
      ),
      noResolver,
    ),
    states: ['no cost'],
    measured: measuredBut('no cost'),
    runs: 100,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: 'exactly $1000, the cap',
        enters: ['no cost'],
        build: (h): History => ({
          ...h,
          report: {
            kind: 'gateway',
            cost: {
              kind: 'dec',
              neg: false,
              whole: 1000,
              frac: '',
              form: 'string',
            },
          },
        }),
      },
    ],
  },
  check: costIsAllowed(LEFT_OFF),
  calibrations: [
    {
      name: 'the capped cost sent anyway',
      law: LEFT_OFF,
      history: { constructed: 'exactly $1000, the cap' },
      corrupt: withCost({ amount: 100_000, currency: 'usd' }),
    },
  ],
})

const BYOK = 'BYOK cost includes the provider'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/byok-cost-includes-the-provider',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      'For every OpenRouter call with is_byok true, the cost is the fee plus upstream_inference_cost, or else plus the prompt and completion (or input and output) parts, and no cost when the upstream is incomplete.',
    authority:
      'CHANGELOG: "the cost includes the provider\'s charge as well as OpenRouter\'s fee"; Decision by Abris Simon (GitHub simonxabris), 2026-12-08: no fee alone.',
    limits: 'OpenRouter fields are generated as JSON numbers, null, or absent.',
  },
  histories: {
    arbitrary: call(
      anyPath,
      openRouter(fc.constant('true' as const), 0),
      noResolver,
    ),
    states: ['byok'],
    measured: measuredBut('byok'),
    runs: 100,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: 'a fee and its prompt and completion parts',
        enters: ['byok'],
        build: (h): History => ({
          ...h,
          report: byokUsage(usdNumber('0001'), {
            prompt: usdNumber('002'),
            completions: usdNumber('0005'),
          }),
        }),
      },
      {
        name: 'a fee and its input and output parts',
        enters: ['byok'],
        build: (h): History => ({
          ...h,
          report: byokUsage(usdNumber('0001'), {
            input: usdNumber('002'),
            output: usdNumber('0005'),
          }),
        }),
      },
      {
        name: 'no fee, only the upstream total',
        enters: ['byok'],
        build: (h): History => ({
          ...h,
          report: byokUsage(usdNumber(''), { total: usdNumber('002') }),
        }),
      },
      {
        name: 'a fee and a zero upstream total',
        enters: ['byok'],
        build: (h): History => ({
          ...h,
          report: byokUsage(usdNumber('0001'), { total: usdNumber('') }),
        }),
      },
      {
        name: 'a negative prompt part',
        enters: ['byok'],
        build: (h): History => ({
          ...h,
          report: byokUsage(usdNumber('5'), {
            prompt: usdNumber('1', true),
            completions: usdNumber('3'),
          }),
        }),
      },
    ],
  },
  check: costIsAllowed(BYOK),
  calibrations: [
    {
      name: 'the fee alone',
      law: BYOK,
      history: { constructed: 'a fee and its prompt and completion parts' },
      corrupt: withCost({ amount: 0.01, currency: 'usd' }),
    },
  ],
})

const ACCEPTED = 'the API accepts every cost the SDK sends'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/the-api-accepts-every-cost',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      'For every event, a _cost has at most 12 decimals, at most 17 digits, an amount under 100,000 cents in size, and currency usd.',
    authority:
      'server/polar/event/schemas.py CostMetadata: max_digits=17, decimal_places=12, pattern "usd".',
    limits:
      'The currency is checked as exactly "usd", stricter than the server pattern.',
  },
  histories: {
    arbitrary: anyCall(fc.oneof(noResolver, resolver), 1),
    states: ['rounded'],
    measured: measuredBut('rounded'),
    runs: 150,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: "the README's cost() for 9 tokens",
        enters: ['rounded'],
        build: (h): History => ({
          ...h,
          paths: ['generate'],
          report: { kind: 'none' },
          resolver: {
            amount: { kind: 'product', tokens: 9, rate: 0.0005 },
            currency: 'usd',
          },
        }),
      },
    ],
  },
  check: (plan, observations) => {
    const failure = delivered(ACCEPTED, plan, observations)
    if (failure) return failure
    for (const { path, sent } of sentOf(observations)) {
      const cost = sent[0]?.cost
      if (cost && !accepted(cost))
        return violation(
          'events',
          `${path} sent a _cost the API rejects`,
          ACCEPTED,
          {
            actual: cost,
            expected:
              'at most 12 decimals and 17 digits, under 100,000, currency usd',
          },
        )
    }
    return pass
  },
  calibrations: [
    {
      name: 'float noise sent as is',
      law: ACCEPTED,
      history: { constructed: "the README's cost() for 9 tokens" },
      corrupt: withCost({ amount: 9 * 0.0005, currency: 'usd' }),
    },
  ],
})

const WINS = 'cost() wins'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/cost-resolver-wins',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      'For every cost() that returns a cost object, _cost is that object with its currency lowercased and its amount rounded to 12 decimals when it has more, whatever the provider reported, and no _cost when the API would still reject it.',
    authority:
      'README "cost() still takes precedence if you set it"; Decision by Abris Simon (GitHub simonxabris), 2026-12-08: the SDK cleans up cost() output like reported costs.',
    limits:
      'A cost() that returns nothing is not checked. String amounts with more than 12 decimals are rounded either to a number or a string.',
  },
  histories: {
    arbitrary: anyCall(resolver, 0),
    states: ['rounded'],
    measured: measuredBut('rounded'),
    runs: 150,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: "the README's cost() for 9 tokens, over a reported cost",
        enters: ['rounded'],
        build: (h): History => ({
          ...h,
          paths: ['generate'],
          report: { kind: 'gateway', cost: dec15('42', 'string') },
          resolver: {
            amount: { kind: 'product', tokens: 9, rate: 0.0005 },
            currency: 'usd',
          },
        }),
      },
      {
        name: 'a cost() string with 12 decimals',
        enters: [],
        build: (h): History => ({
          ...h,
          resolver: {
            amount: {
              kind: 'dec',
              neg: false,
              whole: 1,
              frac: '123456789012',
              form: 'string',
            },
            currency: 'usd',
          },
        }),
      },
      {
        name: 'a cost() of exactly 100,000 cents',
        enters: [],
        build: (h): History => ({
          ...h,
          resolver: {
            amount: {
              kind: 'dec',
              neg: false,
              whole: 100_000,
              frac: '',
              form: 'number',
            },
            currency: 'usd',
          },
        }),
      },
    ],
  },
  check: costIsAllowed(WINS),
  calibrations: [
    {
      name: 'the reported cost wins',
      law: WINS,
      history: {
        constructed: "the README's cost() for 9 tokens, over a reported cost",
      },
      corrupt: withCost({ amount: 42, currency: 'usd' }),
    },
  ],
})

const AGREE = 'every path agrees'
const ALL_PATHS = ['generate', 'stream', 'openai-json', 'openai-sse'] as const
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/every-path-agrees',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      "For every OpenRouter usage, AI SDK doGenerate and doStream and the OpenAI client's JSON and streamed responses send the same _cost.",
    authority:
      'aiSdk.test.ts uses one expected cost for generateText and streamText; README OpenRouter section.',
    limits: 'Only the OpenAI Chat Completions API is driven, not Responses.',
  },
  histories: {
    arbitrary: fc.record({
      paths: fc.constant(ALL_PATHS),
      report: openRouter(anyByok, 0),
      resolver: noResolver,
      meta: fc.boolean(),
      input: fc.integer({ min: 0, max: 200_000 }),
      output: fc.integer({ min: 0, max: 10_000 }),
    }),
    states: ['streamed'],
    measured: measuredBut('streamed'),
    runs: 50,
    fixedSeeds: [SEED],
    constructed: [
      {
        name: 'a plain OpenRouter fee',
        enters: ['streamed'],
        build: (h): History => ({
          ...h,
          paths: ALL_PATHS,
          report: {
            kind: 'openrouter',
            cost: dec15('0042', 'number'),
            byok: 'false',
            details: { kind: 'absent' },
          },
        }),
      },
    ],
  },
  check: (plan, observations) => {
    const failure = delivered(AGREE, plan, observations)
    if (failure) return failure
    const [first, ...rest] = sentOf(observations)
    for (const other of rest) {
      const a = first?.sent[0]?.cost ?? null
      const b = other.sent[0]?.cost ?? null
      if (!sameCost(a, b))
        return violation(
          'events',
          `${first?.path} and ${other.path} disagree`,
          AGREE,
          {
            actual: b,
            expected: a,
          },
        )
    }
    return pass
  },
  calibrations: [
    {
      name: 'the stream loses the cost',
      law: AGREE,
      history: { constructed: 'a plain OpenRouter fee' },
      corrupt: (trace) =>
        trace.map((o) => {
          const value = o.value as { path: Path; sent: ReadonlyArray<Sent> }
          return o.checkpoint === 'events' && value.path === 'stream'
            ? {
                ...o,
                value: {
                  ...value,
                  sent: value.sent.map((s) => ({ ...s, cost: null })),
                },
              }
            : o
        }),
    },
  ],
})

const NO_THROW = 'no throw on valid input'
oracleProperty<History, Expected, Plan>({
  ...common,
  id: 'llm-cost/no-throw-on-odd-cost',
  owns: [
    'src/strategies/LLM/cost.ts',
    'src/strategies/LLM/aiSdk.ts#cost',
    'src/ingestion.ts#PolarIngestion.schedule',
  ],
  law: {
    statement:
      "For every provider response, a cost field in an unexpected shape never makes the call throw, log a failure, or lose the event's token counts.",
    authority:
      'openai.ts: "Decoded on its own, so a cost in an unexpected shape keeps the token counts".',
    limits: 'Odd shapes are a string, an object, an array, and a boolean.',
  },
  histories: {
    arbitrary: anyCall(noResolver, 3),
    measured: [...STATES],
    runs: 100,
    fixedSeeds: [SEED],
    fixed: [
      {
        name: 'a string fee',
        history: {
          paths: ['openai-json'],
          report: {
            kind: 'openrouter',
            cost: { kind: 'odd', value: 'string' },
            byok: 'absent',
            details: { kind: 'absent' },
          },
          resolver: null,
          meta: false,
          input: 10,
          output: 5,
        },
      },
    ],
  },
  check: (plan, observations) =>
    delivered(NO_THROW, plan, observations) ?? pass,
  calibrations: [
    {
      name: 'the token counts lost',
      law: NO_THROW,
      history: { fixed: 'a string fee' },
      corrupt: (trace) =>
        trace.map((o) => {
          const value = o.value as { path: Path; sent: ReadonlyArray<Sent> }
          return o.checkpoint === 'events'
            ? {
                ...o,
                value: {
                  ...value,
                  sent: value.sent.map((s) => ({ ...s, tokens: undefined })),
                },
              }
            : o
        }),
    },
  ],
})
