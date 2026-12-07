import type { StandardSchemaV1 } from '@standard-schema/spec'
import { Predicate, Schema, SchemaTransformation } from 'effect'
import { Builder } from './builder'

type Scalar = string | number | boolean

export const LLMMetadata = Schema.Struct({
  vendor: Schema.String,
  model: Schema.String,
  prompt: Schema.optionalKey(Schema.NullOr(Schema.String)),
  response: Schema.optionalKey(Schema.NullOr(Schema.String)),
  input_tokens: Schema.Int,
  cached_input_tokens: Schema.optionalKey(Schema.Int),
  uncached_input_tokens: Schema.optionalKey(Schema.Int),
  cache_read_input_tokens: Schema.optionalKey(Schema.Int),
  cache_write_input_tokens: Schema.optionalKey(Schema.Int),
  cache_write_1h_input_tokens: Schema.optionalKey(Schema.Int),
  output_tokens: Schema.Int,
  reasoning_output_tokens: Schema.optionalKey(Schema.Int),
  total_tokens: Schema.Int,
})

export type LLMMetadata = typeof LLMMetadata.Type

// The API stores costs as decimals with 5 whole digits and 12 decimal places.
const decimalPlaces = (amount: number) => {
  const [, fraction = '', exponent = '0'] =
    /^-?\d+(?:\.(\d+))?(?:e([+-]\d+))?$/.exec(String(amount)) ?? []
  return Math.max(0, fraction.length - Number(exponent))
}

const decimal = /^-?(?:0|[1-9]\d*)(?:\.(\d+))?$/

// Checked on the string, as converting it to a number can round it.
const DecimalString = Schema.String.check(
  Schema.isPattern(decimal),
  Schema.makeFilter((amount) => {
    const match = decimal.exec(amount)
    if (match === null) return undefined
    const places = match[1]?.length ?? 0
    if (places > 12) {
      return `The cost amount ${amount} has more than 12 decimal places. Round it first.`
    }
    const exact = amount.replace(/^-(?=[0.]+$)/, '')
    return Number(amount).toFixed(places) === exact
      ? undefined
      : `The cost amount ${amount} has more digits than a number can hold exactly. Round it first.`
  }),
).pipe(Schema.decodeTo(Schema.Finite, SchemaTransformation.numberFromString))

export const CostMetadata = Schema.Struct({
  /** The amount in cents, as a number or a decimal string, below 100,000 and with at most 12 decimal places. */
  amount: Schema.Union([Schema.Finite, DecimalString]).check(
    Schema.isGreaterThan(-100_000),
    Schema.isLessThan(100_000),
    Schema.makeFilter((amount) =>
      decimalPlaces(amount) <= 12
        ? undefined
        : `The cost amount ${amount} has more than 12 decimal places. Round it first.`,
    ),
  ),
  currency: Schema.Literal('usd'),
})

export type CostMetadata = typeof CostMetadata.Type

export type CostMetadataInput = typeof CostMetadata.Encoded

export type EventMetadata = {
  readonly _llm?: LLMMetadata
  readonly _cost?: CostMetadata
  readonly [key: string]: Scalar | LLMMetadata | CostMetadata | undefined
}

export type EventSchema = StandardSchemaV1<unknown, EventMetadata>

export type EventSchemas = Readonly<Record<string, EventSchema>>

export type EventInput<Schema extends StandardSchemaV1> =
  StandardSchemaV1.InferInput<Schema>

export type EventOutput<Schema extends StandardSchemaV1> =
  StandardSchemaV1.InferOutput<Schema>

type ReservedProperty = 'name' | 'source' | 'timestamp' | '_llm' | '_cost'

type InvalidProperty<Metadata> = {
  [Key in keyof Metadata]-?: Key extends ReservedProperty
    ? Key
    : Exclude<Metadata[Key], undefined> extends Scalar
      ? never
      : Key
}[keyof Metadata] &
  string

type ValidSchema<Schema extends StandardSchemaV1> = [
  EventInput<Schema>,
  EventOutput<Schema>,
] extends [object, object]
  ? [InvalidProperty<EventOutput<Schema>>] extends [never]
    ? Schema
    : `Event metadata property "${InvalidProperty<EventOutput<Schema>>}" is invalid: values must be strings, numbers or booleans, and name, source, timestamp, _llm and _cost are reserved.`
  : 'Events must be described by an object schema.'

type Extension = '_llm' | '_cost'

type Extended<Metadata, Extra> = {
  [Key in keyof (Metadata & Extra)]: (Metadata & Extra)[Key]
}

const extensionSchemas = { _llm: LLMMetadata, _cost: CostMetadata }

type Validation<Output> =
  | StandardSchemaV1.Result<Output>
  | Promise<StandardSchemaV1.Result<Output>>

const then = <Value, Next>(
  value: Value | Promise<Value>,
  next: (value: Value) => Next,
): Next | Promise<Awaited<Next>> =>
  value instanceof Promise
    ? (value.then(next) as Promise<Awaited<Next>>)
    : next(value)

const noMetadata: StandardSchemaV1 = {
  '~standard': { version: 1, vendor: 'polar', validate: () => ({ value: {} }) },
}

export class EventDefinition<
  Input = Record<never, never>,
  Output = Record<never, never>,
>
  extends Builder
  implements StandardSchemaV1<Input, Output>
{
  protected readonly extensions: readonly Extension[] = []

  constructor(protected readonly schema: StandardSchemaV1 = noMetadata) {
    super()
  }

  /** Carries LLM usage in `_llm`, so meters can sum `_llm.input_tokens`, `_llm.output_tokens` or `_llm.total_tokens`. */
  withTokens(): EventDefinition<
    Extended<Input, { readonly _llm: LLMMetadata }>,
    Extended<Output, { readonly _llm: LLMMetadata }>
  > {
    return this.extend('_llm')
  }

  /** Carries what the event cost you in `_cost`, so meters can sum `_cost.amount`. */
  withCosts(): EventDefinition<
    Extended<Input, { readonly _cost: CostMetadataInput }>,
    Extended<Output, { readonly _cost: CostMetadata }>
  > {
    return this.extend('_cost')
  }

  private extend<Next extends EventDefinition<unknown, unknown>>(
    extension: Extension,
  ): Next {
    return this.with<Next>({
      extensions: this.extensions.includes(extension)
        ? this.extensions
        : [...this.extensions, extension],
    })
  }

  get '~standard'(): StandardSchemaV1.Props<Input, Output> {
    return {
      version: 1,
      vendor: 'polar',
      validate: (value) => this.validate(value) as Validation<Output>,
    }
  }

  private validate(value: unknown): Validation<object> {
    if (this.extensions.length === 0) {
      return this.schema['~standard'].validate(value) as Validation<object>
    }
    if (!Predicate.isObject(value) || Array.isArray(value)) {
      return { issues: [{ message: 'Expected an object' }] }
    }
    const metadata: Record<string, unknown> = { ...value }
    const extensions: Record<string, unknown> = {}
    for (const extension of this.extensions) {
      extensions[extension] = metadata[extension]
      delete metadata[extension]
    }
    const extensionSchema = Schema.toStandardSchemaV1(
      Schema.Struct(
        Object.fromEntries(
          this.extensions.map((extension) => [
            extension,
            extensionSchemas[extension],
          ]),
        ),
      ),
    )
    return then(this.schema['~standard'].validate(metadata), (own) =>
      then(extensionSchema['~standard'].validate(extensions), (extended) => {
        if (own.issues !== undefined || extended.issues !== undefined) {
          return { issues: [...(own.issues ?? []), ...(extended.issues ?? [])] }
        }
        return { value: { ...(own.value as object), ...extended.value } }
      }),
    )
  }
}

export type EventHelpers = {
  /** An event your app sends, described by an object schema. Without one, it has no metadata. */
  readonly event: typeof event
}

export const event: {
  (): EventDefinition
  <const Schema extends StandardSchemaV1>(
    schema: Schema & ValidSchema<Schema>,
  ): EventDefinition<EventInput<Schema>, EventOutput<Schema>>
} = (schema?: StandardSchemaV1) => new EventDefinition(schema)

export type EventDefinitions = Readonly<
  Record<string, EventDefinition<object, object>>
>

type Shared<Metadata> = Pick<Metadata, keyof Metadata>

export type SharedEventOutput<
  Events extends EventDefinitions,
  Name extends keyof Events,
> = Shared<EventOutput<Events[Name]>>

export const eventKey: unique symbol = Symbol.for(
  '~@polar-sh/config/EventHandle',
)
export const propertyKey: unique symbol = Symbol.for(
  '~@polar-sh/config/PropertyHandle',
)
declare const valueType: unique symbol

export interface EventHandle<Name extends string> {
  readonly [eventKey]: Name
}

export interface PropertyHandle<Name extends string, Value> {
  readonly [eventKey]: Name
  readonly [propertyKey]: string
  readonly [valueType]?: Value
}

export type PropertyOf<Metadata, Type> = {
  [Key in keyof Metadata & string]-?: NonNullable<Metadata[Key]> extends Type
    ? Key
    : NonNullable<Metadata[Key]> extends Scalar
      ? never
      : `${Key}.${PropertyOf<NonNullable<Metadata[Key]>, Type>}`
}[keyof Metadata & string]

type EventProperties<Name extends string, Metadata> = {
  readonly [Key in keyof Metadata & string]-?: NonNullable<
    Metadata[Key]
  > extends Scalar
    ? PropertyHandle<Name, NonNullable<Metadata[Key]>>
    : EventProperties<Name, NonNullable<Metadata[Key]>>
}

export type EventHandles<Events extends EventDefinitions> = {
  readonly [Name in keyof Events & string]: EventHandle<Name> &
    EventProperties<Name, EventOutput<Events[Name]>>
}

export const isEventHandle = (value: unknown): value is EventHandle<string> =>
  Predicate.hasProperty(value, eventKey)

const handle = (target: object, path: (key: string) => string): object =>
  new Proxy(target, {
    get: (target, key) =>
      typeof key === 'symbol'
        ? Reflect.get(target, key)
        : propertyHandle(Reflect.get(target, eventKey), path(key)),
  })

const propertyHandle = (name: string, property: string): object =>
  handle(
    { [eventKey]: name, [propertyKey]: property },
    (key) => `${property}.${key}`,
  )

export const createEventHandles = <Events extends EventDefinitions>(
  events: Events,
): EventHandles<Events> =>
  new Proxy({} as EventHandles<Events>, {
    get: (_, name) => {
      if (typeof name !== 'string') return undefined
      if (!Object.hasOwn(events, name)) {
        throw new Error(
          `Unknown event "${name}". Declare it in \`events\` before using it in a meter.`,
        )
      }
      return handle({ [eventKey]: name }, (key) => key)
    },
  })
