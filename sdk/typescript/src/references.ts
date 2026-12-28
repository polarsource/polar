/**
 * The resources a config declares, keyed by external ID (or slug, for custom fields).
 *
 * `defineConfig` from `@polar-sh/config` carries these under `~catalogReferences`. Passing that
 * config to `createPolar` makes requests accept only its keys where they take an
 * external ID.
 */
export interface CatalogReferences {
  readonly events: { readonly [name: string]: { readonly metadata: object } };
  readonly products: { readonly [externalId: string]: unknown };
  readonly benefits: { readonly [externalId: string]: unknown };
  readonly meters: { readonly [externalId: string]: unknown };
  readonly customFields: {
    readonly [slug: string]: {
      readonly type: "text" | "number" | "date" | "checkbox" | "select";
    };
  };
}

/**
 * The catalog references of a client created without a config. Its requests take any string
 * where they take an external ID, like a client without config support.
 *
 * It isn't `undefined`: with `strictNullChecks` off, `undefined` is assignable to
 * every type, so it would pass for a config with no keys.
 */
export interface NoConfig {
  readonly "~noConfig": true;
}

/** A config's catalog references, or `NoConfig` when the client has none. */
export type References = CatalogReferences | NoConfig;

/** An issue a Standard Schema reports when it refuses a value. */
export interface EventSchemaIssue {
  readonly message: string;
  readonly path?: ReadonlyArray<PropertyKey | { readonly key: PropertyKey }> | undefined;
}

type EventSchemaResult =
  | { readonly value: unknown; readonly issues?: undefined }
  | { readonly issues: ReadonlyArray<EventSchemaIssue> };

/** A Standard Schema an event's metadata is validated and transformed by. */
export interface EventSchema {
  readonly "~standard": {
    readonly validate: (value: unknown) => EventSchemaResult | Promise<EventSchemaResult>;
  };
}

/** A config that carries catalog references, like the result of `defineConfig`. */
export interface HasCatalogReferences {
  readonly "~catalogReferences"?: CatalogReferences;
  /** The schema of each declared event, which tracked metadata goes through before it's sent. */
  readonly "~eventSchemas"?: Readonly<Record<string, EventSchema>>;
}

/** The catalog references of a config passed to `createPolar`, or `NoConfig` without one. */
export type CatalogReferencesOf<Config> = [Config] extends [undefined]
  ? NoConfig
  : Config extends { readonly "~catalogReferences"?: infer Carried }
    ? [NonNullable<Carried>] extends [CatalogReferences]
      ? NonNullable<Carried>
      : NoConfig
    : NoConfig;

/** The keys of a config section, or any string without a config. */
export type CatalogReference<
  R extends References,
  Section extends keyof CatalogReferences,
> = R extends NoConfig ? string : R extends CatalogReferences ? keyof R[Section] & string : string;

/**
 * The external IDs a config declares in a section, like `ExternalId<typeof config, "products">`,
 * or any string without a config.
 */
export type ExternalId<
  Config extends HasCatalogReferences | undefined,
  Section extends "products" | "benefits" | "meters",
> = CatalogReference<CatalogReferencesOf<Config>, Section>;

interface CustomFieldValues {
  text: string;
  number: number;
  /** An ISO 8601 date, like `2026-01-31`. */
  date: string;
  checkbox: boolean;
  select: string;
}

/**
 * Answers to custom fields, keyed by the config's slugs and typed by each field's type.
 *
 * A config without custom fields takes no answers. The empty mapped type would be
 * `{}`, which accepts anything, even a number.
 */
export type CustomFieldData<R extends References> = R extends NoConfig
  ? Record<string, string | number | boolean | null>
  : R extends CatalogReferences
    ? [keyof R["customFields"]] extends [never]
      ? Record<string, never>
      : {
          -readonly [Slug in keyof R["customFields"]]?:
            | CustomFieldValues[R["customFields"][Slug]["type"]]
            | null;
        }
    : Record<string, string | number | boolean | null>;
