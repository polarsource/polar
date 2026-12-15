import { ClientBase, ClientOptions, resolveBaseUrl, type RequestOptions } from "../base";
import type { ActorInput,{% if benefit_checks %} BenefitSelector,{% endif %} Actor as MeteringActor } from "../metering/actor";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import { parseEventMetadata, type EventInput, type TrackedEventInput } from "../metering/event";
{% if state_webhooks %}
import { validateEvent } from "./webhooks";
{% endif %}
import type { CatalogReferences, HasCatalogReferences, NoConfig,{% if meter_selectors.values() | selectattr("catalog_reference") | first %} CatalogReference,{% endif %} References, CatalogReferencesOf } from "../references";
{% for service in api.services %}
import { create{{ service.name }}Service } from "./services/{{ service.name | snake }}";
{% endfor %}

export type Environment = {% for server in api.servers %}"{{ server.environment }}"{% if not loop.last %} | {% endif %}{% endfor %};

const SERVERS: Record<Environment, string> = {
  {% for server in api.servers %}
  "{{ server.environment }}": "{{ server.url }}",{% if not loop.last %}
  {% endif %}
  {% endfor %}
};

{% for type_name, selectors in [("MeterSelector<R extends References = NoConfig>", meter_selectors), ("CustomerSelector", customer_selectors)] %}
type {{ type_name }} =
{% for name, type in selectors.items() %}
  | { {{ name }}: {{ type | ts_type(scope) }}; {% for other in selectors if other != name %}{{ other }}?: never; {% endfor %}}
{% else %}
  never
{% endfor %}
;

{% endfor %}
export type Actor<R extends References = NoConfig> = {% if benefit_checks %}MeteringActor<MeterSelector<R>, R>{% else %}Omit<MeteringActor<MeterSelector<R>, R>, "benefit">{% endif %};

/** The body of `events.ingest()`: with a config, only its events, with the metadata each event's schema takes. */
type IngestBody<R extends References, Body extends { events: unknown[] }> = R extends CatalogReferences
  ? Omit<Body, "events"> & { events: TrackedEventInput<R>[] }
  : Body;

export interface PolarOptions<Config extends HasCatalogReferences | undefined = undefined>
  extends Omit<ClientOptions, "baseUrl" | "version">, PolarEventOptions {
  environment?: Environment;
  baseUrl?: string;
  /**
   * Your `defineConfig` from `@polar-sh/config`. Requests then accept only its
   * keys where they take an external ID, and its custom fields' answers.
   */
  config?: Config;
}

export function createPolarCore(options: PolarOptions<HasCatalogReferences | undefined>) {
  return new ClientBase({
    ...options,
    baseUrl: resolveBaseUrl(
      SERVERS,
      options.environment ?? "production",
      options.baseUrl,
    ),
    version: "{{ api.version }}",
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
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service{% if scope.service_is_generic(service) %}<CatalogReferencesOf<Config>>{% endif %}(client),{% if not loop.last %}
    {% endif %}
    {% endfor %}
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
          body.events.map((event) => parseEventMetadata(eventSchemas, { ...(event as EventInput) })),
        ),
      } as Parameters<typeof ingest>[0],
      requestOptions,
    );
  };

  const actor: (input: ActorInput) => Actor<CatalogReferencesOf<Config>> = events.actor.bind(events);
  const track = (event: TrackedEventInput<CatalogReferencesOf<Config>>) =>
    events.track(event as EventInput);

  return {
    ...services,
    events: { ...services.events, ingest: ingestEvents },
    actor,
    track,
    meter: (input: CustomerSelector & MeterSelector<CatalogReferencesOf<Config>>) => events.meter(input),
{% if benefit_checks %}
    benefit: (input: ActorInput & BenefitSelector) => events.benefit(input),
{% endif %}
{% if state_webhooks %}
    /**
     * Verify a raw Polar webhook request and return its typed payload, like `validateEvent`.
     * With Outpost, a `customer.state_changed` also updates the customer's benefits before the
     * next pull; while Redis is out of reach, the pull catches up.
     *
     * @throws TypeError if a `customer.state_changed` comes from an API version before 2027-01.
     */
    validateEvent: async (body: string | Uint8Array, headers: Record<string, string>, secret: string) => {
      const event = await validateEvent(body, headers, secret);
      await events.apply(event);
      return event;
    },
{% endif %}
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}

/** A client, typed by its config like `Polar<typeof config>`. */
export type Polar<Config extends HasCatalogReferences | undefined = undefined> = ReturnType<
  typeof createPolar<Config>
>;
