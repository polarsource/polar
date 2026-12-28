import { expect, expectTypeOf, test } from 'vitest'
import { z } from 'zod'
import { defineConfig } from './config'
import { usd } from './money'
import type { LLMMetadata } from './event'
import type { CatalogReferences } from './references'

const flagged = process.env.REFS_TEST_FLAG

const config = defineConfig({
  events: ({ event }) => ({
    call: event(z.object({ tool: z.string(), retries: z.int().optional() })),
    signup: event(),
    completion: event(z.object({ feature: z.string() })).withTokens(),
    request: event(
      z
        .object({ duration: z.string() })
        .transform(({ duration }) => ({ duration_ms: Number(duration) })),
    ),
  }),
  meters: ({ meter, events }) => ({
    calls: meter('Calls').on(events.call).count(),
    legacy_calls: meter('Legacy calls').deprecated().count(),
  }),
  benefits: ({ flag, credits }) => ({
    api: flag('API access'),
    included: credits('Included calls').meter('calls').units(100),
    beta: flag('Beta').deprecated(),
    ...(flagged && { support: flag('Support') }),
  }),
  customFields: ({ text, checkbox, select }) => ({
    company: text('Company'),
    terms: checkbox('Terms'),
    plan_size: select('Size', { s: 'Small', l: 'Large' }),
  }),
  products: ({ product, free, fixed }) => ({
    free: product('Free').prices(free()).recurring('monthly'),
    pro: product('Pro')
      .prices(fixed().amount(usd(20)))
      .recurring('monthly')
      .grants(['api', 'included']),
    legacy: product('Legacy')
      .prices(fixed().amount(usd(10)))
      .recurring('yearly')
      .grants(['beta'])
      .deprecated(),
    topup: product('Top-up')
      .prices(fixed().amount(usd(5)))
      .once(),
  }),
})

type ReferencesOf<Config extends { readonly '~catalogReferences'?: unknown }> =
  NonNullable<Config['~catalogReferences']>
type Keys<
  Config extends { readonly '~catalogReferences'?: CatalogReferences },
  Section extends keyof CatalogReferences,
> = keyof ReferencesOf<Config>[Section]

type References = ReferencesOf<typeof config>

test('a config carries its products as catalog references, deprecated ones included', () => {
  expectTypeOf<Keys<typeof config, 'products'>>().toEqualTypeOf<
    'free' | 'pro' | 'legacy' | 'topup'
  >()
})

test('a config carries its events and the metadata they take as catalog references', () => {
  expectTypeOf<Keys<typeof config, 'events'>>().toEqualTypeOf<
    'call' | 'signup' | 'completion' | 'request'
  >()
  expectTypeOf<References['events']['call']['metadata']>().toEqualTypeOf<{
    tool: string
    retries?: number | undefined
  }>()
  expectTypeOf<References['events']['signup']['metadata']>().toEqualTypeOf<
    Record<never, never>
  >()
  expectTypeOf<
    References['events']['completion']['metadata']['_llm']
  >().toEqualTypeOf<LLMMetadata>()
  expectTypeOf<References['events']['request']['metadata']>().toEqualTypeOf<{
    duration: string
  }>()
})

test('a config exposes its event schemas, which produce the metadata to send', async () => {
  const schemas = config['~eventSchemas']
  expect(Object.keys(schemas)).toEqual([
    'call',
    'signup',
    'completion',
    'request',
  ])
  expect(
    await schemas.request?.['~standard'].validate({ duration: '420' }),
  ).toEqual({ value: { duration_ms: 420 } })
})

test('a config carries its benefits, meters and custom fields as catalog references', () => {
  expectTypeOf<Keys<typeof config, 'benefits'>>()
    // A benefit declared conditionally is still one of the config's keys
    .toEqualTypeOf<'api' | 'included' | 'beta' | 'support'>()
  expectTypeOf<Keys<typeof config, 'meters'>>().toEqualTypeOf<
    'calls' | 'legacy_calls'
  >()
  expectTypeOf<References['customFields']>().toEqualTypeOf<{
    readonly company: { readonly type: 'text' }
    readonly terms: { readonly type: 'checkbox' }
    readonly plan_size: { readonly type: 'select' }
  }>()
})

test('a config without a section has no catalog references for it', () => {
  const empty = defineConfig({})
  expectTypeOf<Keys<typeof empty, 'products'>>().toBeNever()
  expectTypeOf<Keys<typeof empty, 'customFields'>>().toBeNever()
  expectTypeOf<Keys<typeof empty, 'events'>>().toBeNever()
  expectTypeOf<References>().toExtend<CatalogReferences>()
})
