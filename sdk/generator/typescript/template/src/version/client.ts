import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import type { ActorInput, Actor as MeteringActor } from "../metering/actor";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import type { EventInput, TrackedEventInput } from "../metering/event";
import type { HasCatalogReferences, NoConfig,{% if meter_selectors.values() | selectattr("catalog_reference") | first %} CatalogReference,{% endif %} References, CatalogReferencesOf } from "../references";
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
export type Actor<R extends References = NoConfig> = MeteringActor<MeterSelector<R>, R>;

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
  const events = new PolarEventClient<MeterSelector<CatalogReferencesOf<Config>>>(client, options);

  const services = {
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service{% if scope.service_is_generic(service) %}<CatalogReferencesOf<Config>>{% endif %}(client),{% if not loop.last %}
    {% endif %}
    {% endfor %}
  };

  // The config only narrows which events are accepted.
  const actor: (input: ActorInput) => Actor<CatalogReferencesOf<Config>> = events.actor.bind(events);
  const track = (event: TrackedEventInput<CatalogReferencesOf<Config>>) =>
    events.track(event as EventInput);

  return {
    ...services,
    actor,
    track,
    meter: (input: CustomerSelector & MeterSelector<CatalogReferencesOf<Config>>) => events.meter(input),
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}

/** A client, typed by its config like `Polar<typeof config>`. */
export type Polar<Config extends HasCatalogReferences | undefined = undefined> = ReturnType<
  typeof createPolar<Config>
>;
