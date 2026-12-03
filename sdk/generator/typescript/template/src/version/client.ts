import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
import type { Actor, ActorInput } from "../metering/actor";
import type { TrackedEventInput } from "../metering/event";
import type { HasRefs, RefsOf } from "../refs";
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
    baseUrl: resolveBaseUrl(
      SERVERS,
      options.environment ?? "production",
      options.baseUrl,
    ),
    version: "{{ api.version }}",
  });
}

export type PolarCore = ReturnType<typeof createPolarCore>;

export function createPolar<Config extends HasRefs | undefined = undefined>(
  options: PolarOptions<Config>,
) {
  const client = createPolarCore(options);
  const events = new PolarEventClient(client, options);

  const services = {
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service{% if scope.service_is_generic(service) %}<RefsOf<Config>>{% endif %}(client),{% if not loop.last %}
    {% endif %}
    {% endfor %}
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
