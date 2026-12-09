import type { GrantedBenefit } from "../benefit";
import type { NoConfig, References } from "../references";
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

/** Exactly one benefit identifier. */
export type BenefitSelector =
  | { benefit_id: string; external_benefit_id?: never }
  | { benefit_id?: never; external_benefit_id: string };

/**
 * Customer-bound helper returned by polar.actor().
 *
 * Member identifiers apply to events; meter reads remain customer-wide.
 * The helper shares its parent's lifecycle and owns no resources.
 */
export interface Actor<MeterSelector, R extends References = NoConfig> {
  /** Ask Outpost to load this customer's state when Outpost is enabled. */
  warmup(): Promise<void>;

  /**
   * Track an event with this actor's identifiers attached.
   *
   * @param event Event name and optional metadata, timestamp, or external ID.
   */
  track(event: TrackedEvent<R>): Promise<void>;
  /**
   * Read this customer's meter.
   *
   * @param input Meter identifier.
   * @returns Consumption, credits, and balance, or null if no meter is found.
   */
  meter(input: MeterSelector): Promise<CustomerMeter | null>;
  /**
   * Check whether this customer holds a benefit. With a member, a grant to that member or to
   * the customer counts.
   *
   * @param input Benefit identifier.
   * @returns The granted benefit with its metadata, or null if the customer does not hold it.
   */
  benefit(input: BenefitSelector): Promise<GrantedBenefit | null>;
}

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

export const validateBenefit = (input: {
  benefit_id?: string;
  external_benefit_id?: string;
}): void => {
  if ((input.benefit_id == null) === (input.external_benefit_id == null)) {
    throw new TypeError("Provide exactly one benefit_id or external_benefit_id");
  }
};
