import type { ActorInput, BenefitSelector, Actor as MeteringActor } from "../metering/actor";
import type {
  CatalogReferences,
  HasCatalogReferences,
  NoConfig,
  CatalogReference,
  References,
  CatalogReferencesOf,
} from "../references";

import { ClientBase, ClientOptions, resolveBaseUrl, type RequestOptions } from "../base";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import { parseEventMetadata, type EventInput, type TrackedEventInput } from "../metering/event";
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
import { createPlatformWebhooksService } from "./services/platform_webhooks";
import { createProductsService } from "./services/products";
import { createRefundsService } from "./services/refunds";
import { createSubscriptionsService } from "./services/subscriptions";
import { createWebhooksService } from "./services/webhooks";
import { validateEvent } from "./webhooks";

export type Environment = "production" | "sandbox";

const SERVERS: Record<Environment, string> = {
  production: "https://api.polar.sh",
  sandbox: "https://sandbox-api.polar.sh",
};

type MeterSelector<R extends References = NoConfig> =
  | { meter_id: string; external_meter_id?: never }
  | { external_meter_id: CatalogReference<R, "meters">; meter_id?: never };

type CustomerSelector =
  | { customer_id: string; external_customer_id?: never }
  | { external_customer_id: string; customer_id?: never };

export type Actor<R extends References = NoConfig> = MeteringActor<MeterSelector<R>, R>;

/** The body of `events.ingest()`: with a config, only its events, with the metadata each event's schema takes. */
type IngestBody<
  R extends References,
  Body extends { events: unknown[] },
> = R extends CatalogReferences ? Omit<Body, "events"> & { events: TrackedEventInput<R>[] } : Body;

export type PolarOptions<Config extends HasCatalogReferences | undefined = undefined> =
  ClientOptions &
    PolarEventOptions & {
      environment?: Environment;
      baseUrl?: string;
      /**
       * Your `defineConfig` from `@polar-sh/config`. Requests then accept only its
       * keys where they take an external ID, and its custom fields' answers.
       */
      config?: Config;
    };

export function createPolarCore(options: PolarOptions<HasCatalogReferences | undefined>) {
  return new ClientBase({
    ...options,
    baseUrl: resolveBaseUrl(SERVERS, options.environment ?? "production", options.baseUrl),
    version: "2027-01",
  });
}

export type PolarCore = ReturnType<typeof createPolarCore>;

export function createPolar<Config extends HasCatalogReferences | undefined = undefined>(
  options: PolarOptions<Config>,
) {
  const client = createPolarCore(options);
  const events = new PolarEventClient<MeterSelector<CatalogReferencesOf<Config>>>(
    client,
    options,
    options.config?.["~eventSchemas"],
  );

  const services = {
    events: createEventsService(client),
    customerPortal: createCustomerPortalService<CatalogReferencesOf<Config>>(client),
    customers: createCustomersService(client),
    checkouts: createCheckoutsService<CatalogReferencesOf<Config>>(client),
    subscriptions: createSubscriptionsService<CatalogReferencesOf<Config>>(client),
    products: createProductsService(client),
    licenseKeys: createLicenseKeysService<CatalogReferencesOf<Config>>(client),
    orders: createOrdersService<CatalogReferencesOf<Config>>(client),
    organizations: createOrganizationsService(client),
    customerMeters: createCustomerMetersService<CatalogReferencesOf<Config>>(client),
    metrics: createMetricsService<CatalogReferencesOf<Config>>(client),
    discounts: createDiscountsService(client),
    oauth2: createOauth2Service(client),
    meters: createMetersService(client),
    benefits: createBenefitsService(client),
    payments: createPaymentsService(client),
    disputes: createDisputesService(client),
    refunds: createRefundsService(client),
    webhooks: createWebhooksService(client),
    platformWebhooks: createPlatformWebhooksService(client),
    benefitGrants: createBenefitGrantsService<CatalogReferencesOf<Config>>(client),
    checkoutLinks: createCheckoutLinksService(client),
    customerSessions: createCustomerSessionsService(client),
    files: createFilesService(client),
    customerSeats: createCustomerSeatsService(client),
    organizationDomains: createOrganizationDomainsService(client),
    customFields: createCustomFieldsService(client),
    eventTypes: createEventTypesService(client),
  };

  const eventSchemas = options.config?.["~eventSchemas"] ?? {};
  const ingest = services.events.ingest;
  /**
   * Ingest batch of events. An event the config declares is sent with the metadata its schema outputs.
   *
   * @throws InvalidEventError if an event's metadata doesn't match its schema, before anything is sent.
   */
  const ingestEvents = async (
    body: IngestBody<CatalogReferencesOf<Config>, Parameters<typeof ingest>[0]>,
    requestOptions?: RequestOptions,
  ) => {
    if (!body.events.some((event) => Object.hasOwn(eventSchemas, event.name)))
      return ingest(body as Parameters<typeof ingest>[0], requestOptions);
    return ingest(
      {
        ...body,
        events: await Promise.all(
          body.events.map((event) =>
            parseEventMetadata(eventSchemas, { ...(event as EventInput) }),
          ),
        ),
      } as Parameters<typeof ingest>[0],
      requestOptions,
    );
  };

  const actor: (input: ActorInput) => Actor<CatalogReferencesOf<Config>> =
    events.actor.bind(events);
  const track = (event: TrackedEventInput<CatalogReferencesOf<Config>>) =>
    events.track(event as EventInput);

  return {
    ...services,
    events: { ...services.events, ingest: ingestEvents },
    actor,
    track,
    meter: (input: CustomerSelector & MeterSelector<CatalogReferencesOf<Config>>) =>
      events.meter(input),
    benefit: (input: ActorInput & BenefitSelector) => events.benefit(input),
    /**
     * Verify a raw Polar webhook request and return its typed payload, like `validateEvent`.
     * With Outpost, a `customer.state_changed` also updates the customer's benefits before the
     * next pull; while Redis is out of reach, the pull catches up.
     *
     * @throws TypeError if a `customer.state_changed` comes from an API version before 2027-01.
     */
    validateEvent: async (
      body: string | Uint8Array,
      headers: Record<string, string>,
      secret: string,
    ) => {
      const event = await validateEvent(body, headers, secret);
      await events.apply(event);
      return event;
    },
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}

/** A client, typed by its config like `Polar<typeof config>`. */
export type Polar<Config extends HasCatalogReferences | undefined = undefined> = ReturnType<
  typeof createPolar<Config>
>;
