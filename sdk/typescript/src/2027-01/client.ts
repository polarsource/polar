import type {
  ActorInput,
  Actor as MeteringActor,
  EventActor as MeteringEventActor,
} from "../metering/actor";
import type { CustomerMeter } from "../metering/meter";
import type {
  MeterKey,
  ConfigLike,
  RegisteredResources,
  ResolveResources,
  Resources,
} from "../resources";

import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import { createBenefitGrantsService } from "./services/benefit_grants";
import { createBenefitsService } from "./services/benefits";
import { createCheckoutLinksService } from "./services/checkout_links";
import { createCheckoutsService } from "./services/checkouts";
import { createCustomFieldsService } from "./services/custom_fields";
import { createCustomerMetersService } from "./services/customer_meters";
import { createCustomerPortalService } from "./services/customer_portal";
import { createCustomerSeatsService } from "./services/customer_seats";
import { createCustomerSessionsService } from "./services/customer_sessions";
import { createCustomersService } from "./services/customers";
import { createDiscountsService } from "./services/discounts";
import { createDisputesService } from "./services/disputes";
import { createEventTypesService } from "./services/event_types";
import { createEventsService } from "./services/events";
import { createFilesService } from "./services/files";
import { createLicenseKeysService } from "./services/license_keys";
import { createMetersService } from "./services/meters";
import { createMetricsService } from "./services/metrics";
import { createOauth2Service } from "./services/oauth2";
import { createOrdersService } from "./services/orders";
import { createOrganizationDomainsService } from "./services/organization_domains";
import { createOrganizationsService } from "./services/organizations";
import { createPaymentsService } from "./services/payments";
import { createProductsService } from "./services/products";
import { createRefundsService } from "./services/refunds";
import { createSubscriptionsService } from "./services/subscriptions";
import { createWebhooksService } from "./services/webhooks";

export type Environment = "production" | "sandbox";

const SERVERS: Record<Environment, string> = {
  production: "https://api.polar.sh",
  sandbox: "https://sandbox-api.polar.sh",
};

type MeterSelector<R extends Resources> =
  | { meter_id: string; external_meter_id?: never }
  | { external_meter_id: MeterKey<R>; meter_id?: never };

type CustomerSelector<R extends Resources> =
  | { customer_id: string; external_customer_id?: never }
  | { external_customer_id: string; customer_id?: never };

export type Actor<R extends Resources = RegisteredResources> = MeteringActor<R, MeterSelector<R>>;
export type EventActor<R extends Resources = RegisteredResources> = MeteringEventActor<
  R,
  MeterSelector<R>
>;

export interface PolarCoreOptions
  extends Omit<ClientOptions, "baseUrl" | "version">, PolarEventOptions {
  environment?: Environment;
  baseUrl?: string;
}

export interface PolarOptions<C extends ConfigLike = ConfigLike> extends PolarCoreOptions {
  /**
   * Billing config, such as the default export of `polar.config.ts`. Types the client with its
   * products, meters, benefits, and events, and validates events against it before sending them.
   */
  config?: C;
}

export function createPolarCore(options: PolarCoreOptions) {
  return new ClientBase({
    ...options,
    baseUrl: resolveBaseUrl(SERVERS, options.environment ?? "production", options.baseUrl),
    version: "2027-01",
  });
}

export type PolarCore = ReturnType<typeof createPolarCore>;

export type Polar<R extends Resources = RegisteredResources> = {
  events: ReturnType<typeof createEventsService>;
  customerPortal: ReturnType<typeof createCustomerPortalService<R>>;
  customers: ReturnType<typeof createCustomersService>;
  checkouts: ReturnType<typeof createCheckoutsService<R>>;
  subscriptions: ReturnType<typeof createSubscriptionsService<R>>;
  products: ReturnType<typeof createProductsService<R>>;
  licenseKeys: ReturnType<typeof createLicenseKeysService<R>>;
  orders: ReturnType<typeof createOrdersService<R>>;
  organizations: ReturnType<typeof createOrganizationsService>;
  customerMeters: ReturnType<typeof createCustomerMetersService<R>>;
  metrics: ReturnType<typeof createMetricsService<R>>;
  discounts: ReturnType<typeof createDiscountsService>;
  oauth2: ReturnType<typeof createOauth2Service>;
  meters: ReturnType<typeof createMetersService<R>>;
  benefits: ReturnType<typeof createBenefitsService<R>>;
  payments: ReturnType<typeof createPaymentsService>;
  disputes: ReturnType<typeof createDisputesService>;
  refunds: ReturnType<typeof createRefundsService>;
  webhooks: ReturnType<typeof createWebhooksService>;
  benefitGrants: ReturnType<typeof createBenefitGrantsService<R>>;
  checkoutLinks: ReturnType<typeof createCheckoutLinksService>;
  customerSessions: ReturnType<typeof createCustomerSessionsService>;
  files: ReturnType<typeof createFilesService>;
  customerSeats: ReturnType<typeof createCustomerSeatsService>;
  organizationDomains: ReturnType<typeof createOrganizationDomainsService>;
  customFields: ReturnType<typeof createCustomFieldsService>;
  eventTypes: ReturnType<typeof createEventTypesService>;
  /** Bind a customer, and optionally one of its members, to track events, check benefits, and read or credit meters. */
  actor(input: ActorInput): Actor<R>;
  track: PolarEventClient<R>["track"];
  ingest: PolarEventClient<R>["ingest"];
  meter(input: CustomerSelector<R> & MeterSelector<R>): Promise<CustomerMeter | null>;
  flush: PolarEventClient<R>["flush"];
  close: PolarEventClient<R>["close"];
};

/**
 * Create a Polar client.
 *
 * Pass `config` to type the client with a billing config and validate events against it, or
 * `createPolar<typeof config>(options)` to type it without importing the config at runtime.
 * Without either, the client uses the resources registered on `Register`, or plain strings.
 */
export function createPolar<const C extends ConfigLike = never>(
  options: PolarOptions<C>,
): Polar<ResolveResources<C>> {
  const { config, ...coreOptions } = options;
  return buildPolar<ResolveResources<C>>(coreOptions, config);
}

function buildPolar<R extends Resources>(options: PolarCoreOptions, config?: ConfigLike): Polar<R> {
  const client = createPolarCore(options);
  const events = new PolarEventClient<R, MeterSelector<R>>(client, options, {
    apiVersion: "2027-01",
    config,
  });

  return {
    events: createEventsService(client),
    customerPortal: createCustomerPortalService<R>(client),
    customers: createCustomersService(client),
    checkouts: createCheckoutsService<R>(client),
    subscriptions: createSubscriptionsService<R>(client),
    products: createProductsService<R>(client),
    licenseKeys: createLicenseKeysService<R>(client),
    orders: createOrdersService<R>(client),
    organizations: createOrganizationsService(client),
    customerMeters: createCustomerMetersService<R>(client),
    metrics: createMetricsService<R>(client),
    discounts: createDiscountsService(client),
    oauth2: createOauth2Service(client),
    meters: createMetersService<R>(client),
    benefits: createBenefitsService<R>(client),
    payments: createPaymentsService(client),
    disputes: createDisputesService(client),
    refunds: createRefundsService(client),
    webhooks: createWebhooksService(client),
    benefitGrants: createBenefitGrantsService<R>(client),
    checkoutLinks: createCheckoutLinksService(client),
    customerSessions: createCustomerSessionsService(client),
    files: createFilesService(client),
    customerSeats: createCustomerSeatsService(client),
    organizationDomains: createOrganizationDomainsService(client),
    customFields: createCustomFieldsService(client),
    eventTypes: createEventTypesService(client),
    actor: events.actor.bind(events),
    track: events.track.bind(events),
    ingest: events.ingest.bind(events),
    meter: (input) => events.meter(input),
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}
