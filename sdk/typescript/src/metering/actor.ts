import type {
  BenefitKey,
  BenefitMetadata,
  MeterKey,
  RegisteredResources,
  Resources,
} from "../resources";
import type { EventCustomerInput, EventExternalCustomerInput, TrackedEvent } from "./event";
import type { CustomerMeter } from "./meter";

/** Exactly one customer identity, with an optional member of the same identifier kind. */
export type ActorInput =
  | (Pick<EventCustomerInput, "customer_id" | "member_id"> & {
      external_customer_id?: never;
      external_member_id?: never;
    })
  | (Pick<EventExternalCustomerInput, "external_customer_id" | "external_member_id"> & {
      customer_id?: never;
      member_id?: never;
    });

export interface BenefitAccess<Metadata = BenefitMetadata> {
  granted: true;
  metadata: Metadata;
}

export interface GrantOptions {
  /** Carry unused credits over to the next meter period. Defaults to false. */
  rollover?: boolean;
  /** Retrying with the same key doesn't grant the credits twice. */
  idempotencyKey?: string;
}

export interface MeterBalance {
  /** Credited units minus consumed units; may be negative. */
  balance: number;
}

/**
 * Customer-bound helper returned by polar.actor().
 *
 * Member identifiers apply to events and benefit access; meter reads and grants remain customer-wide.
 * The helper shares its parent's lifecycle and owns no resources.
 */
export interface Actor<
  R extends Resources = RegisteredResources,
  MeterSelector = { meter_id: string },
> {
  /** Ask Outpost to load this customer's state when Outpost is enabled. */
  warmup(): Promise<void>;

  /**
   * Queue an event with this actor's identifiers attached.
   *
   * @param event Event name and metadata, and optional timestamp or external ID.
   * @throws EventValidationError if the client's billing config doesn't declare the event or refuses its metadata.
   */
  track(event: TrackedEvent<R>): Promise<void>;
  /**
   * Send events with this actor's identifiers attached in one request, and wait for Polar to accept them.
   *
   * @throws EventValidationError before sending anything if the billing config refuses any event.
   * @throws IngestRejectedError or IngestRetryableError if Polar doesn't accept the batch.
   */
  ingest(events: readonly TrackedEvent<R>[]): Promise<void>;
  /**
   * Read this customer's meter.
   *
   * @param input Meter identifier.
   * @returns Consumption, credits, and balance, or null if no meter is found.
   */
  meter(input: MeterSelector): Promise<CustomerMeter | null>;
  /**
   * Check whether this actor holds a benefit.
   *
   * @param benefit The benefit's key in the billing config.
   * @returns The grant's metadata when granted.
   * @throws UnknownBenefitError if the client's billing config doesn't declare the benefit.
   */
  access<K extends BenefitKey<R>>(
    benefit: K,
  ): Promise<BenefitAccess<R["benefits"][K]> | { granted: false }>;
  /**
   * Read this customer's balance on a meter. A customer without usage or credits on it has 0.
   *
   * @param meter The meter's key in the billing config.
   * @throws UnknownMeterError if the meter isn't in the billing config or isn't deployed.
   */
  balance(meter: MeterKey<R>): Promise<MeterBalance>;
  /**
   * Credit units on this customer's meter.
   *
   * @param meter The meter's key in the billing config.
   * @param units A whole number from 1 to 1,000,000,000.
   * @throws UnknownMeterError if the meter isn't in the billing config or isn't deployed.
   */
  grant(meter: MeterKey<R>, units: number, options?: GrantOptions): Promise<void>;
}

/** The actor API versions before 2027-01 support: they can't look up meters or benefits by key. */
export type EventActor<
  R extends Resources = RegisteredResources,
  MeterSelector = { meter_id: string },
> = Pick<Actor<R, MeterSelector>, "warmup" | "track" | "ingest" | "meter">;

export const validateActor = (input: {
  customer_id?: string;
  member_id?: string | null;
  external_customer_id?: string;
  external_member_id?: string | null;
}): void => {
  if ((input.customer_id == null) === (input.external_customer_id == null)) {
    throw new TypeError("Provide exactly one customer_id or external_customer_id");
  }
  if (input.member_id != null && input.customer_id == null) {
    throw new TypeError("member_id requires customer_id");
  }
  if (input.external_member_id != null && input.external_customer_id == null) {
    throw new TypeError("external_member_id requires external_customer_id");
  }
};
