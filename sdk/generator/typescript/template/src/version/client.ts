import { ClientBase, ClientOptions, resolveBaseUrl } from "../base";
import { PolarEventClient, type PolarEventOptions } from "../metering/client";
{% if metering.has_client_helpers %}
import type { Actor as MeteringActor, ActorInput as MeteringActorInput } from "../metering/actor";
import type { CustomerMeter } from "../metering/meter";
import type { {{ metering.event_models.customer_id.name }}, {{ metering.event_models.external_customer_id.name }}, {{ metering.event_batch.name }} } from "./models";
import type { CustomerMeters } from "./services/customer_meters";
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

{% if metering.has_client_helpers %}
export type ActorInput = MeteringActorInput<{{ metering.event_models.customer_id.name }}, {{ metering.event_models.external_customer_id.name }}>;
type TrackEvent = {{ metering.event_batch.name }}["events"][number] & ActorInput;
type ActorEvent = Omit<TrackEvent, keyof ActorInput> & { [Key in keyof ActorInput]?: never };
type MeterQuery = NonNullable<Parameters<CustomerMeters["list"]>[0]>;
type MeterIdentifier = Extract<MeterQuery["meter_id"], string>
{% if metering.supports_external_meter_id %}
  | { external_meter_id: Extract<MeterQuery["external_meter_id"], string>; meter_id?: never }
{% endif %}
;
type MeterInput =
  | { customer_id: Extract<MeterQuery["customer_id"], string>; external_customer_id?: never }
  | { external_customer_id: Extract<MeterQuery["external_customer_id"], string>; customer_id?: never };

export type Actor = MeteringActor<ActorEvent, MeterIdentifier>;

{% endif %}
export function createPolar(options: PolarOptions) {
  const client = createPolarCore(options);
  const events = new PolarEventClient(client, options{% if metering.supports_external_meter_id %}, true{% endif %});
{% if metering.has_client_helpers %}
  const actor: (input: ActorInput) => Actor = events.actor.bind(events);
  const track: (event: TrackEvent) => Promise<void> = events.track.bind(events);
  const meter: (meterId: MeterIdentifier, input: MeterInput) => Promise<CustomerMeter | null> =
    events.meter.bind(events);
{% endif %}

  const services = {
    {% for service in api.services %}
    {{ service.name | service_name }}: create{{ service.name }}Service(client),{% if not loop.last %}
    {% endif %}
    {% endfor %}
  };

  return {
    ...services,
{% if metering.has_client_helpers %}
    actor,
    track,
    meter,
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
