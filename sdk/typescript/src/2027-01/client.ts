import type { Actor, ActorInput } from "../metering/actor";
import type { TrackedEventInput } from "../metering/event";
import type { HasRefs, RefsOf } from "../refs";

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

export interface PolarOptions<Config extends HasRefs | undefined = undefined>
  extends Omit<ClientOptions, "baseUrl" | "version">, PolarEventOptions {
  environment?: Environment;
  baseUrl?: string;
  /**
   * Your `defineConfig` from `@polar-sh/config`. Requests then accept only its
   * keys where they take an external ID, and its custom fields' answers.
   */
  config?: Config;
}

export function createPolarCore(options: PolarOptions<HasRefs | undefined>) {
  return new ClientBase({
    ...options,
    baseUrl: resolveBaseUrl(SERVERS, options.environment ?? "production", options.baseUrl),
    version: "2027-01",
  });
}

export type PolarCore = ReturnType<typeof createPolarCore>;

export function createPolar<Config extends HasRefs | undefined = undefined>(
  options: PolarOptions<Config>,
) {
  const client = createPolarCore(options);
  const events = new PolarEventClient(client, options);

  const services = {
    events: createEventsService(client),
    customerPortal: createCustomerPortalService<RefsOf<Config>>(client),
    customers: createCustomersService(client),
    checkouts: createCheckoutsService<RefsOf<Config>>(client),
    subscriptions: createSubscriptionsService<RefsOf<Config>>(client),
    products: createProductsService(client),
    licenseKeys: createLicenseKeysService<RefsOf<Config>>(client),
    orders: createOrdersService<RefsOf<Config>>(client),
    organizations: createOrganizationsService(client),
    customerMeters: createCustomerMetersService<RefsOf<Config>>(client),
    metrics: createMetricsService<RefsOf<Config>>(client),
    discounts: createDiscountsService(client),
    oauth2: createOauth2Service(client),
    meters: createMetersService(client),
    benefits: createBenefitsService(client),
    payments: createPaymentsService(client),
    disputes: createDisputesService(client),
    refunds: createRefundsService(client),
    webhooks: createWebhooksService(client),
    benefitGrants: createBenefitGrantsService<RefsOf<Config>>(client),
    checkoutLinks: createCheckoutLinksService(client),
    customerSessions: createCustomerSessionsService(client),
    files: createFilesService(client),
    customerSeats: createCustomerSeatsService(client),
    organizationDomains: createOrganizationDomainsService(client),
    customFields: createCustomFieldsService(client),
    eventTypes: createEventTypesService(client),
  };

  // The config only narrows which events are accepted.
  const actor: (input: ActorInput) => Actor<RefsOf<Config>> = events.actor.bind(events);
  const track: (event: TrackedEventInput<RefsOf<Config>>) => Promise<void> =
    events.track.bind(events);

  return {
    ...services,
    actor,
    track,
    meter: events.meter.bind(events),
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}

/** A client, typed by its config like `Polar<typeof config>`. */
export type Polar<Config extends HasRefs | undefined = undefined> = ReturnType<
  typeof createPolar<Config>
>;
