import type { CustomFieldConfig } from './customField'

/**
 * The resources a config declares, keyed by external ID (or slug, for custom
 * fields), with each event's metadata and each custom field's type. A typed
 * client reads it to accept only those keys where the API takes an external ID.
 */
export type CatalogReferences = {
  readonly events: { readonly [name: string]: { readonly metadata: object } }
  readonly products: { readonly [externalId: string]: true }
  readonly benefits: { readonly [externalId: string]: true }
  readonly meters: { readonly [externalId: string]: true }
  readonly customFields: {
    readonly [slug: string]: { readonly type: CustomFieldConfig['type'] }
  }
}
