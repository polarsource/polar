import type { StandardSchemaV1 } from '@standard-schema/spec'
import type { LLMMetadata } from './event'

// These types meet `@polar-sh/sdk/resources` structurally: this package
// doesn't depend on the SDK, and the SDK doesn't depend on it.

export type BenefitMetadata = Record<string, string | number | boolean>

export type CostMetadataInput = {
  readonly amount: number | string
  readonly currency: string
}

/** Metadata the SDK accepts for an event the config doesn't declare. */
export type OpenEventMetadata = {
  readonly _cost?: CostMetadataInput
  readonly _llm?: LLMMetadata
  readonly [key: string]:
    | string
    | number
    | boolean
    | CostMetadataInput
    | LLMMetadata
    | undefined
}

/** The keys a config declares, per kind of resource. A section the config leaves out stays open. */
export interface ConfigResources {
  readonly products: string
  readonly meters: string
  readonly customFields: string
  /** Benefit key to the metadata its grants carry. */
  readonly benefits: { readonly [key: string]: BenefitMetadata }
  /** Event name to the metadata it accepts, or `undefined` when it has none. */
  readonly events: { readonly [name: string]: OpenEventMetadata | undefined }
}

/** What a config hands the SDK at runtime to check keys and validate event metadata. */
export interface RuntimeResources {
  readonly products: ReadonlyArray<string>
  readonly meters: ReadonlyArray<string>
  readonly benefits: ReadonlyArray<string>
  /** Declared events, with `null` for one without metadata. Undefined when the config declares no events. */
  readonly events?: Readonly<Record<string, StandardSchemaV1 | null>>
}
