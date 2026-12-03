/**
 * The resources a config declares, keyed by external ID (or slug, for custom fields).
 *
 * `defineConfig` from `@polar-sh/config` carries these under `~refs`. Passing that
 * config to `createPolar` makes requests accept only its keys where they take an
 * external ID.
 */
export interface ConfigRefs {
  readonly events: { readonly [name: string]: { readonly metadata: object } };
  readonly products: {
    readonly [externalId: string]: {
      readonly billing: "recurring" | "once";
      readonly deprecated: boolean;
    };
  };
  readonly benefits: { readonly [externalId: string]: { readonly deprecated: boolean } };
  readonly meters: { readonly [externalId: string]: { readonly deprecated: boolean } };
  readonly customFields: {
    readonly [slug: string]: {
      readonly type: "text" | "number" | "date" | "checkbox" | "select";
    };
  };
}

/** A config's refs, or `undefined` when the client has no config. */
export type Refs = ConfigRefs | undefined;

/** A config that carries refs, like the result of `defineConfig`. */
export interface HasRefs {
  readonly "~refs"?: ConfigRefs;
}

/** The refs of a config passed to `createPolar`. */
export type RefsOf<Config> = Config extends { readonly "~refs"?: infer Carried }
  ? [NonNullable<Carried>] extends [ConfigRefs]
    ? NonNullable<Carried>
    : undefined
  : undefined;

/**
 * The keys of a config section whose entries match `Filter`, or any string
 * without a config.
 */
export type RefKey<
  R extends Refs,
  Section extends keyof ConfigRefs,
  Filter = unknown,
> = R extends ConfigRefs
  ? { [Key in keyof R[Section]]: R[Section][Key] extends Filter ? Key : never }[keyof R[Section]] &
      string
  : string;

interface CustomFieldValues {
  text: string;
  number: number;
  /** An ISO 8601 date, like `2026-01-31`. */
  date: string;
  checkbox: boolean;
  select: string;
}

/** Answers to custom fields, keyed by the config's slugs and typed by each field's type. */
export type CustomFieldData<R extends Refs> = R extends ConfigRefs
  ? {
      -readonly [Slug in keyof R["customFields"]]?:
        | CustomFieldValues[R["customFields"][Slug]["type"]]
        | null;
    }
  : Record<string, string | number | boolean | null>;
