import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import type {
  ActorInput,
  Actor as MeteringActor,
  EventActor as MeteringEventActor,
} from "../metering/actor";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import type { CustomerMeter } from "../metering/meter";
{% set selector_key_types = ((meter_selectors.values() | list) + (customer_selectors.values() | list)) | config_ref_types %}
import type { {% for key_type in selector_key_types %}{{ key_type }}, {% endfor %}ConfigLike, RegisteredResources, ResolveResources, Resources } from "../resources";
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

{% for type_name, selectors in [("MeterSelector", meter_selectors), ("CustomerSelector", customer_selectors)] %}
type {{ type_name }}<R extends Resources> =
{% for name, type in selectors.items() %}
  | { {{ name }}: {{ type | ts_type }}; {% for other in selectors if other != name %}{{ other }}?: never; {% endfor %}}
{% else %}
  never
{% endfor %}
;

{% endfor %}
export type Actor<R extends Resources = RegisteredResources> = MeteringActor<R, MeterSelector<R>>;
export type EventActor<R extends Resources = RegisteredResources> = MeteringEventActor<R, MeterSelector<R>>;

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
    baseUrl: resolveBaseUrl(
      SERVERS,
      options.environment ?? "production",
      options.baseUrl,
    ),
    version: "{{ api.version }}",
  });
}

export type PolarCore = ReturnType<typeof createPolarCore>;

export type Polar<R extends Resources = RegisteredResources> = {
  {% for service in api.services %}
  {{ service.name | service_name }}: ReturnType<typeof create{{ service.name }}Service{% if service | uses_resources(generics) %}<R>{% endif %}>;
  {% endfor %}
  /** Bind a customer, and optionally one of its members, to track events{% if api.version >= "2027-01" %}, check benefits, and read or credit meters{% endif %}. */
  actor(input: ActorInput): {% if api.version >= "2027-01" %}Actor<R>{% else %}EventActor<R>{% endif %};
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
    apiVersion: "{{ api.version }}",
    config,
  });

  return {
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service{% if service | uses_resources(generics) %}<R>{% endif %}(client),
    {% endfor %}
    actor: events.actor.bind(events),
    track: events.track.bind(events),
    ingest: events.ingest.bind(events),
    meter: (input) => events.meter(input),
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}
