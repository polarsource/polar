import type { EventMetadataInput } from "./metering/event";

export type BenefitMetadata = Record<string, string | number | boolean>;

/** The keys a billing config declares, per kind of resource. */
export interface Resources {
  readonly products: string;
  readonly meters: string;
  readonly customFields: string;
  /** Benefit key to the metadata its grants carry. */
  readonly benefits: { readonly [key: string]: BenefitMetadata };
  /** Event name to the metadata it accepts. */
  readonly events: { readonly [name: string]: EventMetadataInput | undefined };
}

export interface OpenResources extends Resources {
  readonly products: string;
  readonly meters: string;
  readonly customFields: string;
  readonly benefits: Record<string, BenefitMetadata>;
  readonly events: Record<string, EventMetadataInput | undefined>;
}

/**
 * Augment to type every client in a program with a billing config:
 *
 * ```ts
 * declare module "@polar-sh/sdk/resources" {
 *   interface Register {
 *     resources: ResourcesOf<typeof import("./polar.config").default>;
 *   }
 * }
 * ```
 */
// oxlint-disable-next-line typescript/no-empty-object-type
export interface Register {}

export type RegisteredResources = Register extends { resources: infer R extends Resources }
  ? R
  : OpenResources;

export interface StandardSchemaIssue {
  readonly message: string;
  readonly path?: ReadonlyArray<PropertyKey | { readonly key: PropertyKey }> | undefined;
}

export type StandardSchemaResult =
  | { readonly value: unknown; readonly issues?: undefined }
  | { readonly issues: ReadonlyArray<StandardSchemaIssue> };

/** The part of a Standard Schema (Zod, Valibot, ArkType…) the SDK calls. */
export interface StandardSchemaLike {
  readonly "~standard": {
    readonly validate: (
      value: unknown,
    ) => StandardSchemaResult | Promise<StandardSchemaResult>;
  };
}

/** What a billing config hands the SDK at runtime. */
export interface RuntimeResources {
  readonly products: ReadonlyArray<string>;
  readonly meters: ReadonlyArray<string>;
  readonly benefits: ReadonlyArray<string>;
  /** Declared events, with a schema when the config validates their metadata. Undefined when the config declares no events. */
  readonly events?: Readonly<Record<string, StandardSchemaLike | null>>;
}

/** A billing config, such as the default export of `polar.config.ts` built with `defineConfig`. */
export interface ConfigLike<R extends Resources = Resources> {
  /** Type-only: never set at runtime. */
  readonly "~resources"?: R;
  readonly "~runtime": () => RuntimeResources;
}

export type ResourcesOf<C> = C extends { readonly "~resources"?: infer R extends Resources }
  ? R
  : OpenResources;

/** Resolves the resources for a client: its own config's, else the registered ones. */
export type ResolveResources<C> = [C] extends [never] ? RegisteredResources : ResourcesOf<C>;

export type ProductKey<R extends Resources> = R["products"];
export type MeterKey<R extends Resources> = R["meters"];
export type CustomFieldKey<R extends Resources> = R["customFields"];
export type BenefitKey<R extends Resources> = keyof R["benefits"] & string;
export type EventName<R extends Resources> = keyof R["events"] & string;
