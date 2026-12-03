import typing

{% if actor_event %}
from polar.actor import Actor as ActorBase
{% endif %}
from polar.base import OutpostOptions, PolarAsyncBase, PolarSyncBase, RequestTimeout, _DefaultEventQueue, resolve_base_url
{% if metering.meter_selectors %}
from polar.metering.meter import CustomerMeter
{% endif %}
from polar.metering.queue import EventQueue, OnAck, OnRejected

{% if helper_inputs %}
from polar.{{ version }}.inputs import (
{% for model in helper_inputs %}
    {{ model.name }},
{% endfor %}
{% for name in track_inputs %}
    {{ name }},
{% endfor %}
)
{% endif %}
{% for service in api.services %}
from polar.{{ version }}.services.{{ service.name | service_name }} import {{ service.name }}Async
from polar.{{ version }}.services.{{ service.name | service_name }} import {{ service.name }}Sync
{% endfor %}

Environment = typing.Literal[{% for server in api.servers %}"{{ server.environment }}"{% if not loop.last %}, {% endif %}{% endfor %}]
SERVERS: typing.Final[dict[Environment, str]] = {
{% for server in api.servers %}
    "{{ server.environment }}": "{{ server.url }}",
{% endfor %}
}


class Polar(PolarSyncBase):
    version: str = "{{ api.version }}"

    def __init__(
        self,
        access_token: str,
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
    ) -> None:
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(resolved_base_url, access_token, timeout, organization_id)
{% for service in api.services %}
        self.{{ service.name | service_name }} = {{ service.name }}Sync(self._client)
{% endfor %}


{% if actor_event %}
class Actor(ActorBase):
    async def track(self, **event: typing.Unpack[{{ actor_event.name }}]) -> None:
        """Track an event with this actor's identifiers attached."""
        await self._track(**event)

{% if "external_meter_id" in metering.meter_selectors %}
    @typing.overload
    async def meter(self, meter_id: {{ metering.meter_selectors.meter_id.type | scalar_filter_annotation }}) -> CustomerMeter | None: ...

    @typing.overload
    async def meter(self, *, external_meter_id: {{ metering.meter_selectors.external_meter_id.type | scalar_filter_annotation }}) -> CustomerMeter | None: ...

    async def meter(
        self, meter_id: str | None = None, *, external_meter_id: str | None = None
    ) -> CustomerMeter | None:
        """Read this customer's meter by Polar or external ID."""
        return await self._meter(meter_id, external_meter_id=external_meter_id)
{% elif "meter_id" in metering.meter_selectors %}
    async def meter(self, meter_id: {{ metering.meter_selectors.meter_id.type | scalar_filter_annotation }}) -> CustomerMeter | None:
        """Read this customer's meter by Polar ID."""
        return await self._meter(meter_id)
{% endif %}


{% endif %}
class PolarAsync(PolarAsyncBase):
    version: str = "{{ api.version }}"

    def __init__(
        self,
        access_token: str,
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
        event_queue: EventQueue | None | typing.Literal[_DefaultEventQueue.MEMORY] = _DefaultEventQueue.MEMORY,
        on_event_ack: OnAck | None = None,
        on_event_rejected: OnRejected | None = None,
        outpost: OutpostOptions | None = None,
    ) -> None:
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(
            resolved_base_url, access_token, timeout, organization_id,
            event_queue=event_queue, on_event_ack=on_event_ack,
            on_event_rejected=on_event_rejected, outpost=outpost,
        )
{% for service in api.services %}
        self.{{ service.name | service_name }} = {{ service.name }}Async(self._client)
{% endfor %}

{% if track_inputs %}
{% if track_inputs | length > 1 %}
{% for name in track_inputs %}
    @typing.overload
    async def track(self, **event: typing.Unpack[{{ name }}]) -> None: ...

{% endfor %}
{% endif %}
    async def track(self, **event: {% if track_inputs | length == 1 %}typing.Unpack[{{ track_inputs | first }}]{% else %}typing.Any{% endif %}) -> None:
        """Enqueue an event and apply it to Outpost when enabled."""
        await self._track(**event)

{% if actor_identities | length > 1 %}
{% for model in actor_identities %}
    @typing.overload
    def actor(self, **identity: typing.Unpack[{{ model.name }}]) -> Actor: ...

{% endfor %}
{% endif %}
    def actor(self, **identity: {% if actor_identities | length == 1 %}typing.Unpack[{{ actor_identities[0].name }}]{% else %}typing.Any{% endif %}) -> Actor:
        """Bind event tracking and meter reads to a customer."""
        return self._actor(Actor, **identity)

{% endif %}
{% if metering.meter_selectors %}
{% for customer, customer_parameter in metering.meter_customers.items() %}
{% for selector, parameter in metering.meter_selectors.items() %}
    @typing.overload
    async def meter(
        self, {% if selector != "meter_id" %}*, {% endif %}{{ selector }}: {{ parameter.type | scalar_filter_annotation }}, {% if selector == "meter_id" %}*, {% endif %}{{ customer }}: {{ customer_parameter.type | scalar_filter_annotation }}
    ) -> CustomerMeter | None: ...

{% endfor %}
{% endfor %}
    async def meter(
        self,
        meter_id: {% if metering.supports_external_meter_id %}str | None = None{% else %}str{% endif %},
        *,
{% if metering.supports_external_meter_id %}
        external_meter_id: str | None = None,
{% endif %}
        customer_id: str | None = None,
        external_customer_id: str | None = None,
    ) -> CustomerMeter | None:
        """Read usage, credits, and balance for a customer's meter."""
        return await self._meter(
            meter_id,
{% if metering.supports_external_meter_id %}
            external_meter_id=external_meter_id,
{% endif %}
            customer_id=customer_id,
            external_customer_id=external_customer_id,
        )
{% endif %}

__all__ = ["Environment", "Polar", "PolarAsync"]
