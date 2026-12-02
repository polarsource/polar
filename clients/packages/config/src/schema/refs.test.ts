import { expectTypeOf, test } from 'vitest'
import { z } from 'zod'
import { defineConfig } from './config'
import { usd } from './money'
import type { LLMMetadata } from './event'
import type { ConfigRefs, RefKey, RefsOf } from './refs'

const flagged = process.env.REFS_TEST_FLAG

const config = defineConfig({
  events: ({ event }) => ({
    call: event(z.object({ tool: z.string(), retries: z.int().optional() })),
    signup: event(),
    completion: event(z.object({ feature: z.string() })).withTokens(),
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

type Refs = RefsOf<typeof config>

test('a config carries its products, billing and deprecation as refs', () => {
  expectTypeOf<Refs['products']>().toEqualTypeOf<{
    readonly free: { readonly billing: 'recurring'; readonly deprecated: false }
    readonly pro: { readonly billing: 'recurring'; readonly deprecated: false }
    readonly legacy: {
      readonly billing: 'recurring'
      readonly deprecated: true
    }
    readonly topup: { readonly billing: 'once'; readonly deprecated: false }
  }>()
  expectTypeOf<
    RefKey<Refs, 'products', { billing: 'recurring'; deprecated: false }>
  >().toEqualTypeOf<'free' | 'pro'>()
  expectTypeOf<RefKey<Refs, 'products', { deprecated: false }>>().toEqualTypeOf<
    'free' | 'pro' | 'topup'
  >()
  expectTypeOf<RefKey<Refs, 'products'>>().toEqualTypeOf<
    'free' | 'pro' | 'legacy' | 'topup'
  >()
})

test('a config carries its events and the metadata they take as refs', () => {
  expectTypeOf<RefKey<Refs, 'events'>>().toEqualTypeOf<
    'call' | 'signup' | 'completion'
  >()
  expectTypeOf<Refs['events']['call']['metadata']>().toEqualTypeOf<{
    tool: string
    retries?: number | undefined
  }>()
  expectTypeOf<Refs['events']['signup']['metadata']>().toEqualTypeOf<
    Record<never, never>
  >()
  expectTypeOf<
    Refs['events']['completion']['metadata']['_llm']
  >().toEqualTypeOf<LLMMetadata>()
})

test('a config carries its benefits, meters and custom fields as refs', () => {
  expectTypeOf<RefKey<Refs, 'benefits', { deprecated: false }>>()
    // A benefit declared conditionally is still one of the config's keys
    .toEqualTypeOf<'api' | 'included' | 'support'>()
  expectTypeOf<
    RefKey<Refs, 'meters', { deprecated: true }>
  >().toEqualTypeOf<'legacy_calls'>()
  expectTypeOf<Refs['customFields']>().toEqualTypeOf<{
    readonly company: { readonly type: 'text' }
    readonly terms: { readonly type: 'checkbox' }
    readonly plan_size: { readonly type: 'select' }
  }>()
})

test('entries given as tuples become refs too', () => {
  const tuples = defineConfig({
    benefits: ({ flag }) => [['api', flag('API access')]],
    products: ({ product, free }) => [
      ['starter', product('Starter').prices(free()).once()],
    ],
  })
  expectTypeOf<RefsOf<typeof tuples>['products']>().toEqualTypeOf<{
    readonly starter: { readonly billing: 'once'; readonly deprecated: false }
  }>()
  expectTypeOf<
    RefKey<RefsOf<typeof tuples>, 'benefits'>
  >().toEqualTypeOf<'api'>()
})

test('a config without a section has no refs for it', () => {
  const empty = defineConfig({})
  expectTypeOf<RefKey<RefsOf<typeof empty>, 'products'>>().toBeNever()
  expectTypeOf<RefKey<RefsOf<typeof empty>, 'customFields'>>().toBeNever()
  expectTypeOf<RefKey<RefsOf<typeof empty>, 'events'>>().toBeNever()
  expectTypeOf<Refs>().toExtend<ConfigRefs>()
})
