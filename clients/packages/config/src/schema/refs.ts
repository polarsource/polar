import type { CustomFieldConfig } from './customField'

/** What a config says about one of its products. */
export type ProductRef = {
  readonly billing: 'recurring' | 'once'
  readonly deprecated: boolean
}

/** What a config says about one of its benefits or meters. */
export type ResourceRef = {
  readonly deprecated: boolean
}

/** What a config says about one of its events: the metadata you track it with. */
export type EventRef = {
  readonly metadata: object
}

/** What a config says about one of its custom fields. */
export type CustomFieldRef = {
  readonly type: CustomFieldConfig['type']
}

/**
 * The resources a config declares, keyed by external ID (or slug, for custom
 * fields). A typed client reads it to accept only those keys where the API
 * takes an external ID.
 */
export type ConfigRefs = {
  readonly events: { readonly [name: string]: EventRef }
  readonly products: { readonly [externalId: string]: ProductRef }
  readonly benefits: { readonly [externalId: string]: ResourceRef }
  readonly meters: { readonly [externalId: string]: ResourceRef }
  readonly customFields: { readonly [slug: string]: CustomFieldRef }
}

/**
 * The type-only key a config carries its `ConfigRefs` under. It's a string
 * rather than a symbol so a client can match it without depending on this
 * package. It's never set at runtime.
 */
export type RefsKey = '~refs'

/** Something that carries `ConfigRefs`, like the result of `defineConfig`. */
export type HasRefs<Refs extends ConfigRefs = ConfigRefs> = {
  readonly [Key in RefsKey]?: Refs
}

/** The `ConfigRefs` of a config, like `RefsOf<typeof config>`. */
export type RefsOf<Config> = Config extends HasRefs<infer Refs> ? Refs : never

/**
 * The keys of a section whose entries match `Filter`, like
 * `RefKey<Refs, 'products', { billing: 'recurring'; deprecated: false }>`.
 */
export type RefKey<
  Refs extends ConfigRefs,
  Section extends keyof ConfigRefs,
  Filter = unknown,
> = {
  [Key in keyof Refs[Section]]: Refs[Section][Key] extends Filter ? Key : never
}[keyof Refs[Section]] &
  string
