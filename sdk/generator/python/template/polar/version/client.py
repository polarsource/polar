{% macro meter_parameters() %}
{% for model in meter_inputs %}
        {{ model.fields[0].name }}: {{ model.fields[0].type | type_annotation }}{% if meter_inputs | length > 1 %} | None = None{% endif %},
{% endfor %}
{% endmacro %}
{% macro meter_arguments() %}
{% for selector in metering.meter_selectors %}
            {{ selector }}={{ selector }},
{% endfor %}
{% endmacro %}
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

{% if meter_inputs %}
{% if meter_inputs | length > 1 %}
{% for model in meter_inputs %}
    @typing.overload
    async def meter(self, **meter: typing.Unpack[{{ model.name }}]) -> CustomerMeter | None: ...

{% endfor %}
{% endif %}
    async def meter(
        self,
        *,
{{ meter_parameters() }}
    ) -> CustomerMeter | None:
        """Read this customer's meter."""
        return await self._meter(
{{ meter_arguments() }}
        )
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
{% if meter_inputs %}
{% for customer, customer_parameter in metering.meter_customers.items() %}
{% for model in meter_inputs %}
    @typing.overload
    async def meter(
        self, *, {{ customer }}: {{ customer_parameter.type | scalar_filter_type | type_annotation }}, **meter: typing.Unpack[{{ model.name }}]
    ) -> CustomerMeter | None: ...

{% endfor %}
{% endfor %}
    async def meter(
        self,
        *,
{{ meter_parameters() }}
        customer_id: str | None = None,
        external_customer_id: str | None = None,
    ) -> CustomerMeter | None:
        """Read usage, credits, and balance for a customer's meter."""
        return await self._meter(
{{ meter_arguments() }}
            customer_id=customer_id,
            external_customer_id=external_customer_id,
        )
{% endif %}

__all__ = ["Environment", "Polar", "PolarAsync"]
