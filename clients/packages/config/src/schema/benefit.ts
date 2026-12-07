import { Schema } from 'effect'
import { Builder } from './builder'
import { ExternalId } from './external-id'
import { withDeprecation, type HasDeprecation } from './deprecation'
import { Metadata, withMetadata, type HasMetadata } from './metadata'
import { Visibility, withVisibility, type HasVisibility } from './visibility'

const benefitFields = {
  external_id: ExternalId,
  description: Schema.String.check(
    Schema.isMinLength(3),
    Schema.isMaxLength(42),
  ),
  metadata: Schema.optionalKey(Metadata),
  visibility: Schema.optionalKey(Visibility),
  deprecated: Schema.optionalKey(Schema.Literal(true)),
}

const PositiveInt32 = Schema.Int.check(
  Schema.isGreaterThan(0),
  Schema.isLessThanOrEqualTo(2147483647),
)

const LicenseKeyTimeframe = Schema.Literals(['year', 'month', 'day'])

type LicenseKeyTimeframe = typeof LicenseKeyTimeframe.Type

const maxExpiration: Record<LicenseKeyTimeframe, number> = {
  year: 457,
  month: 1200,
  day: 36500,
}

const LicenseKeyExpiration = Schema.Struct({
  ttl: PositiveInt32,
  timeframe: LicenseKeyTimeframe,
}).check(
  Schema.makeFilter(({ ttl, timeframe }) =>
    ttl <= maxExpiration[timeframe]
      ? undefined
      : {
          path: ['ttl'],
          issue: `The expiry must be at most ${maxExpiration[timeframe]} ${timeframe}s`,
        },
  ),
)

export const BenefitConfig = Schema.Union([
  Schema.Struct({
    ...benefitFields,
    type: Schema.Literal('feature_flag'),
  }),
  Schema.Struct({
    ...benefitFields,
    type: Schema.Literal('meter_credit'),
    properties: Schema.Struct({
      meter: Schema.String.check(Schema.isMinLength(1)),
      units: PositiveInt32,
      rollover: Schema.Boolean,
    }),
  }),
  Schema.Struct({
    ...benefitFields,
    type: Schema.Literal('slack_shared_channel'),
    visibility: Schema.optionalKey(Schema.Literal('public')),
    properties: Schema.Struct({
      slack_integration_id: Schema.String.check(Schema.isMinLength(1)),
      channel_name_template: Schema.String.check(
        Schema.isMinLength(1),
        Schema.isMaxLength(80),
      ),
      private: Schema.Boolean,
      welcome_message: Schema.optionalKey(
        Schema.NullOr(Schema.String.check(Schema.isMaxLength(4000))),
      ),
      archive_on_revoke: Schema.Boolean,
      team_invitees: Schema.Array(Schema.String),
    }),
  }),
  Schema.Struct({
    ...benefitFields,
    type: Schema.Literal('custom'),
    properties: Schema.Struct({
      note: Schema.optionalKey(Schema.NullOr(Schema.String)),
    }),
  }),
  Schema.Struct({
    ...benefitFields,
    type: Schema.Literal('license_keys'),
    properties: Schema.Struct({
      prefix: Schema.optionalKey(Schema.NullOr(Schema.String)),
      expires: Schema.optionalKey(Schema.NullOr(LicenseKeyExpiration)),
      activations: Schema.optionalKey(
        Schema.NullOr(
          Schema.Struct({
            limit: PositiveInt32,
            enable_customer_admin: Schema.Boolean,
          }),
        ),
      ),
      limit_usage: Schema.optionalKey(Schema.NullOr(PositiveInt32)),
    }),
  }),
])

export type BenefitConfig = typeof BenefitConfig.Type

type LicenseKeyProperties = Required<
  Extract<BenefitConfig, { type: 'license_keys' }>['properties']
>

type SlackChannelProperties = Extract<
  BenefitConfig,
  { type: 'slack_shared_channel' }
>['properties']

export type BenefitDefinition<Meter extends string = string> =
  | ({
      readonly name: string | undefined
      readonly type: 'feature_flag'
    } & HasMetadata &
      HasVisibility &
      HasDeprecation)
  | ({
      readonly name: string | undefined
      readonly type: 'meter_credit'
      readonly properties: {
        readonly meter: Meter
        readonly units: number
        readonly rollover: boolean
      }
    } & HasMetadata &
      HasVisibility &
      HasDeprecation)
  | ({
      readonly name: string | undefined
      readonly type: 'slack_shared_channel'
      readonly properties: SlackChannelProperties
    } & HasMetadata &
      HasVisibility &
      HasDeprecation)
  | ({
      readonly name: string | undefined
      readonly type: 'custom'
      readonly properties: { readonly note: string | null }
    } & HasMetadata &
      HasVisibility &
      HasDeprecation)
  | ({
      readonly name: string | undefined
      readonly type: 'license_keys'
      readonly properties: LicenseKeyProperties
    } & HasMetadata &
      HasVisibility &
      HasDeprecation)

class FlagDefinition extends withDeprecation(
  withMetadata(withVisibility(Builder)),
) {
  readonly type = 'feature_flag'

  constructor(readonly name: string | undefined) {
    super()
  }
}

/** A feature your app checks a customer has. The name defaults to its key in `benefits`. */
export const flag = (name?: string): FlagDefinition => new FlagDefinition(name)

class CreditsDefinition<Meter extends string> extends withDeprecation(
  withMetadata(withVisibility(Builder)),
) {
  readonly type = 'meter_credit'

  constructor(
    readonly name: string | undefined,
    readonly properties: {
      readonly meter: Meter
      readonly units: number
      readonly rollover: boolean
    },
  ) {
    super()
  }

  /** Carries unused credits over to the next cycle instead of expiring them. */
  rollover(): this {
    return this.with({ properties: { ...this.properties, rollover: true } })
  }
}

class CreditsBuilder<Meter extends string> {
  constructor(
    private readonly name: string | undefined,
    private readonly meterExternalId: Meter,
  ) {}

  /** How many credits customers get each cycle, or once for a one-time purchase. */
  units(units: number): CreditsDefinition<Meter> {
    return new CreditsDefinition(this.name, {
      meter: this.meterExternalId,
      units,
      rollover: false,
    })
  }
}

/** Credits on a meter, used up before any usage is charged, like included tool calls. The name defaults to its key in `benefits`. */
export const credits = (name?: string) => ({
  /** The meter the credits count against. */
  meter: <const Meter extends string>(meter: Meter) =>
    new CreditsBuilder(name, meter),
})

class SlackChannelDefinition extends withDeprecation(withMetadata(Builder)) {
  readonly type = 'slack_shared_channel'

  constructor(
    readonly name: string | undefined,
    readonly properties: SlackChannelProperties,
  ) {
    super()
  }

  private withProperties(patch: Partial<SlackChannelProperties>): this {
    return this.with({ properties: { ...this.properties, ...patch } })
  }

  /** Creates public channels. Channels are private unless you call this. */
  publicChannel(): this {
    return this.withProperties({ private: false })
  }

  /** Posts this message in each channel right after it is created. */
  welcome(message: string): this {
    return this.withProperties({ welcome_message: message })
  }

  /** Leaves the channel open when a customer loses the benefit, instead of archiving it. */
  keepOnRevoke(): this {
    return this.withProperties({ archive_on_revoke: false })
  }

  /** Slack user IDs from your workspace to add to every channel. */
  invite(...users: string[]): this {
    return this.withProperties({ team_invitees: users })
  }
}

/** A Slack Connect channel shared with each customer. The name defaults to its key in `benefits`. */
export const slackChannel = (name?: string) => ({
  /** The ID of the Slack integration connected to your organization. */
  integration: (slackIntegrationId: string) => ({
    /** Template for the channel name, like `acme-{customer_name}`. */
    channel: (template: string) =>
      new SlackChannelDefinition(name, {
        slack_integration_id: slackIntegrationId,
        channel_name_template: template,
        private: true,
        welcome_message: null,
        archive_on_revoke: true,
        team_invitees: [],
      }),
  }),
})

class CustomDefinition extends withDeprecation(
  withMetadata(withVisibility(Builder)),
) {
  readonly type = 'custom'
  readonly properties: { readonly note: string | null } = { note: null }

  constructor(readonly name: string | undefined) {
    super()
  }

  /** A private note shown to customers who have the benefit, like how to reach priority support. */
  note(note: string): this {
    return this.with({ properties: { note } })
  }
}

/** Anything that doesn't fit the other benefits, like priority support. The name defaults to its key in `benefits`. */
export const custom = (name?: string): CustomDefinition =>
  new CustomDefinition(name)

class LicenseKeyDefinition extends withDeprecation(
  withMetadata(withVisibility(Builder)),
) {
  readonly type = 'license_keys'
  readonly properties: LicenseKeyProperties = {
    prefix: null,
    expires: null,
    activations: null,
    limit_usage: null,
  }

  constructor(readonly name: string | undefined) {
    super()
  }

  private withProperties(patch: Partial<LicenseKeyProperties>): this {
    return this.with({ properties: { ...this.properties, ...patch } })
  }

  /** Starts every key with this prefix, like `ACME` for `ACME-1234…`. */
  prefix(prefix: string): this {
    return this.withProperties({ prefix })
  }

  /**
   * Expires keys this long after they are issued, like `.expires(1, 'year')`.
   * Only applies to one-time purchases: a subscription's key lasts as long as
   * the subscription.
   */
  expires(
    count: number,
    timeframe: LicenseKeyTimeframe | `${LicenseKeyTimeframe}s`,
  ): this {
    return this.withProperties({
      expires: {
        ttl: count,
        timeframe: (timeframe.endsWith('s')
          ? timeframe.slice(0, -1)
          : timeframe) as LicenseKeyTimeframe,
      },
    })
  }

  /**
   * Limits how many devices or instances can activate a key. Customers can
   * deactivate them from the customer portal, unless you chain
   * `.disableCustomerDeactivation()`.
   */
  activations(limit: number): this {
    return this.withProperties({
      activations: {
        limit,
        enable_customer_admin:
          this.properties.activations?.enable_customer_admin ?? true,
      },
    })
  }

  /** Hides activations from the customer portal, so customers can't deactivate devices there. Your app can still deactivate them. */
  disableCustomerDeactivation(): this {
    const { activations } = this.properties
    if (!activations) {
      throw new Error(
        'Call .activations(n) before .disableCustomerDeactivation()',
      )
    }
    return this.withProperties({
      activations: { ...activations, enable_customer_admin: false },
    })
  }

  /** Limits how many times a key can be used, counted when your app validates it with a usage increment. */
  usageLimit(limit: number): this {
    return this.withProperties({ limit_usage: limit })
  }
}

/** A license key issued to each customer, which your app validates. The name defaults to its key in `benefits`. */
export const licenseKey = (name?: string): LicenseKeyDefinition =>
  new LicenseKeyDefinition(name)

export type BenefitHelpers<Meter extends string> = {
  /** A feature your app checks a customer has. The name defaults to its key in `benefits`. */
  readonly flag: typeof flag
  /** Credits on a meter, used up before any usage is charged, like included tool calls. The name defaults to its key in `benefits`. */
  readonly credits: (name?: string) => {
    /** The meter the credits count against. */
    readonly meter: <const Credited extends Meter>(
      meter: Credited,
    ) => CreditsBuilder<Credited>
  }
  /** A Slack Connect channel shared with each customer. The name defaults to its key in `benefits`. */
  readonly slackChannel: typeof slackChannel
  /** Anything that doesn't fit the other benefits, like priority support. The name defaults to its key in `benefits`. */
  readonly custom: typeof custom
  /** A license key issued to each customer, which your app validates. The name defaults to its key in `benefits`. */
  readonly licenseKey: typeof licenseKey
}
