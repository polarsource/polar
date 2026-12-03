import { expect, expectTypeOf, test } from 'vitest'
import { z } from 'zod'
import { defineConfig } from './config'
import { eur, perThousand, usd } from './money'
import type {
  BenefitMetadata,
  ConfigResources,
  OpenEventMetadata,
  RuntimeResources,
} from './resources'

// A copy of the shapes in `@polar-sh/sdk/resources`, which this package
// doesn't depend on. A config must satisfy them structurally.
interface SdkEventMetadataInput {
  _cost?: { amount: number | string; currency: string }
  _llm?: {
    vendor: string
    model: string
    prompt?: string | null
    response?: string | null
    input_tokens: number
    cached_input_tokens?: number
    output_tokens: number
    total_tokens: number
  }
  [key: string]:
    | string
    | number
    | boolean
    | NonNullable<SdkEventMetadataInput['_cost']>
    | NonNullable<SdkEventMetadataInput['_llm']>
    | undefined
}

interface SdkResources {
  readonly products: string
  readonly meters: string
  readonly customFields: string
  readonly benefits: {
    readonly [key: string]: Record<string, string | number | boolean>
  }
  readonly events: {
    readonly [name: string]: SdkEventMetadataInput | undefined
  }
}

type SdkStandardSchemaResult =
  | { readonly value: unknown; readonly issues?: undefined }
  | {
      readonly issues: ReadonlyArray<{
        readonly message: string
        readonly path?:
          | ReadonlyArray<PropertyKey | { readonly key: PropertyKey }>
          | undefined
      }>
    }

interface SdkStandardSchemaLike {
  readonly '~standard': {
    readonly validate: (
      value: unknown,
    ) => SdkStandardSchemaResult | Promise<SdkStandardSchemaResult>
  }
}

interface SdkRuntimeResources {
  readonly products: ReadonlyArray<string>
  readonly meters: ReadonlyArray<string>
  readonly benefits: ReadonlyArray<string>
  readonly events?: Readonly<Record<string, SdkStandardSchemaLike | null>>
}

interface SdkConfigLike<R extends SdkResources = SdkResources> {
  readonly '~resources'?: R
  readonly '~runtime': () => SdkRuntimeResources
}

type SdkResourcesOf<C> = C extends {
  readonly '~resources'?: infer R extends SdkResources
}
  ? R
  : never

const demo = (slackIntegrationId: string | undefined) =>
  defineConfig({
    events: ({ event }) => ({
      tool_call: event(
        z.object({
          tool: z.string(),
          server: z.enum(['builtin', 'custom']),
          success: z.boolean(),
          duration_ms: z.int(),
        }),
      ),
      heartbeat: event(),
      completion: event().withTokens(),
    }),
    meters: ({ meter, events }) => ({
      tool_call: meter('Tool calls')
        .on(events.tool_call)
        .unit('custom', 'tool calls')
        .count(),
    }),
    benefits: ({ flag, credits, slackChannel }) => ({
      custom_servers: flag('Custom servers').metadata({
        tag: 'primary',
        rank: 1,
      }),
      tool_calls: credits('Included tool calls').meter('tool_call').units(1200),
      ...(slackIntegrationId && {
        support_channel: slackChannel('Support channel')
          .integration(slackIntegrationId)
          .channel('demo-{customer_name}'),
      }),
    }),
    customFields: ({ text, checkbox }) => ({
      company: text('Company'),
      terms: checkbox('Terms').label('I accept the terms of service'),
    }),
    products: ({ product, fixed, meter }) => ({
      pro: product('Pro')
        .prices(
          fixed().amount(usd(99.99), eur(299.99)),
          meter('tool_call')
            .flat()
            .amount(perThousand(usd(1)), perThousand(eur(0.9))),
        )
        .recurring('monthly')
        .grants([
          'custom_servers',
          'tool_calls',
          ...(slackIntegrationId ? (['support_channel'] as const) : []),
        ])
        .customFields((optional) => ['terms', optional('company')]),
      topup: product('Top-up')
        .prices(fixed().amount(usd(9), eur(5)))
        .once(),
    }),
  })

test('a config satisfies the SDK contract', () => {
  const config = demo(undefined)
  type Resources = SdkResourcesOf<typeof config>

  config satisfies SdkConfigLike
  config satisfies SdkConfigLike<Resources>
  expectTypeOf<Resources['products']>().toEqualTypeOf<'pro' | 'topup'>()
  expectTypeOf<Resources['meters']>().toEqualTypeOf<'tool_call'>()
  expectTypeOf<Resources['customFields']>().toEqualTypeOf<'company' | 'terms'>()
  expectTypeOf<keyof Resources['benefits']>().toEqualTypeOf<
    'custom_servers' | 'tool_calls' | 'support_channel'
  >()
  expectTypeOf<Resources['benefits']['custom_servers']>().toEqualTypeOf<{
    readonly tag: string
    readonly rank: number
  }>()
  expectTypeOf<
    Resources['benefits']['tool_calls']
  >().toEqualTypeOf<BenefitMetadata>()
  expectTypeOf<keyof Resources['events']>().toEqualTypeOf<
    'tool_call' | 'heartbeat' | 'completion'
  >()
  expectTypeOf<Resources['events']['tool_call']>().toEqualTypeOf<{
    tool: string
    server: 'builtin' | 'custom'
    success: boolean
    duration_ms: number
  }>()
  expectTypeOf<Resources['events']['heartbeat']>().toEqualTypeOf<undefined>()
  expectTypeOf<NonNullable<Resources['events']['completion']>>().toHaveProperty(
    '_llm',
  )
})

test('a config hands the SDK its keys and event schemas at runtime', async () => {
  const runtime = demo('slack-integration')['~runtime']()

  runtime satisfies SdkRuntimeResources
  expect(runtime).toMatchObject({
    products: ['pro', 'topup'],
    meters: ['tool_call'],
    benefits: ['custom_servers', 'tool_calls', 'support_channel'],
  })
  expect(Object.keys(runtime.events ?? {})).toEqual([
    'tool_call',
    'heartbeat',
    'completion',
  ])
  expect(runtime.events?.['heartbeat']).toBeNull()

  const toolCall = runtime.events?.['tool_call']
  const completion = runtime.events?.['completion']
  expect(
    await toolCall?.['~standard'].validate({
      tool: 'search',
      server: 'builtin',
      success: true,
      duration_ms: 12,
    }),
  ).toEqual({
    value: {
      tool: 'search',
      server: 'builtin',
      success: true,
      duration_ms: 12,
    },
  })
  expect(
    (await toolCall?.['~standard'].validate({ tool: 'search' }))?.issues,
  ).toBeDefined()
  expect((await completion?.['~standard'].validate({}))?.issues).toBeDefined()
  expect(demo(undefined)['~runtime']().benefits).not.toContain(
    'support_channel',
  )
})

test('a config leaves the sections it does not declare open', () => {
  const config = defineConfig({})
  type Resources = SdkResourcesOf<typeof config>

  config satisfies SdkConfigLike<Resources>
  expectTypeOf<Resources>().toEqualTypeOf<{
    readonly products: string
    readonly meters: string
    readonly customFields: string
    readonly benefits: Record<string, BenefitMetadata>
    readonly events: Record<string, OpenEventMetadata | undefined>
  }>()
  expectTypeOf<Resources>().toExtend<ConfigResources>()
  expectTypeOf<Resources>().toExtend<SdkResources>()
  expect(config['~runtime']()).toEqual({
    products: [],
    meters: [],
    benefits: [],
  })
  expectTypeOf(config['~runtime']()).toEqualTypeOf<RuntimeResources>()
})

test('a section given but empty declares no keys', () => {
  const config = defineConfig({
    events: () => ({}),
    products: () => ({}),
  })
  type Resources = SdkResourcesOf<typeof config>

  expectTypeOf<Resources['products']>().toEqualTypeOf<never>()
  expectTypeOf<keyof Resources['events']>().toEqualTypeOf<never>()
  expectTypeOf<Resources['meters']>().toEqualTypeOf<string>()
  expect(config['~runtime']().events).toEqual({})
})

test('the resources are type-only', () => {
  expect(Object.keys(defineConfig({}))).toEqual(['toJSON', '~runtime'])
})
