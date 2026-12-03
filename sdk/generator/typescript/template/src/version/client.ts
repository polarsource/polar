import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
{% if metering %}
import type { Actor as BoundActor } from "../metering/actor";
import type { CustomerMeter } from "../metering/meter";
import type * as Models from "./models";
{% endif %}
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

export interface PolarOptions
  extends Omit<ClientOptions, "baseUrl" | "version">, PolarEventOptions {
  environment?: Environment;
  baseUrl?: string;
}

export function createPolarCore(options: PolarOptions) {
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

{% if metering %}
{% macro union(models) %}{% for model in models %}Models.{{ model.name }}{% if not loop.last %} | {% endif %}{% endfor %}{% endmacro %}
type UnionKeys<T> = T extends unknown ? keyof T : never;
type Exclusive<T, All = T> = T extends unknown
  ? T & Partial<Record<Exclude<UnionKeys<All>, keyof T>, never>>
  : never;

export type ActorInput = Exclusive<{{ union(metering.actor) }}>;
type ActorBoundFields = Partial<Record<UnionKeys<ActorInput>, never>>;
type ActorMeterInput = Exclusive<{{ union(metering.actor_meter) }}> & ActorBoundFields;
export type Actor = BoundActor<Models.{{ metering.actor_event.name }} & ActorBoundFields, ActorMeterInput>;
type TrackInput = Exclusive<{{ union(metering.track) }}>;
type MeterInput = Exclusive<{{ union(metering.meter) }}>;

{% endif %}
export function createPolar(options: PolarOptions) {
  const client = createPolarCore(options);
  const events = new PolarEventClient(client, options);

  const services = {
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service(client),{% if not loop.last %}
    {% endif %}
    {% endfor %}
  };

  return {
    ...services,
{% if metering %}
    actor: (identity: ActorInput): Actor => events.actor<ActorMeterInput>({ ...identity }, [{% for key in metering.customer_keys %}"{{ key }}", {% endfor %}]),
    track: (event: TrackInput): Promise<void> => events.track(event),
    meter: (filters: MeterInput): Promise<CustomerMeter | null> => events.meter({ ...filters }),
{% else %}
    actor: events.actor.bind(events),
    track: events.track.bind(events),
    meter: events.meter.bind(events),
{% endif %}
    flush: events.flush.bind(events),
    close: events.close.bind(events),
  };
}

export type Polar = ReturnType<typeof createPolar>;
