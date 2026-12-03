{% macro helper(name, models, result, action, doc, sync=false) %}
{% if models | length > 1 %}
{% for model in models %}
    @typing.overload
    {{ "async " if not sync else "" }}def {{ name }}(self, **kwargs: typing.Unpack[{{ model.name }}]) -> {{ result }}: ...

{% endfor %}
{% endif %}
    {{ "async " if not sync else "" }}def {{ name }}(self, **kwargs: {% if models | length == 1 %}typing.Unpack[{{ models[0].name }}]{% else %}typing.Any{% endif %}) -> {{ result }}:
        """{{ doc }}"""
        {{ action }}

{% endmacro %}
import typing
{% if metering %}
from polar.actor import Actor as ActorBase
from polar.metering.meter import CustomerMeter
from polar.{{ version }}.inputs import (
{% for model in helper_inputs %}
    {{ model.name }},
{% endfor %}
)
{% endif %}

from polar.base import OutpostOptions, PolarAsyncBase, PolarSyncBase, RequestTimeout, _DefaultEventQueue, resolve_base_url
from polar.metering.queue import EventQueue, OnAck, OnRejected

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


{% if metering %}
class Actor(ActorBase):
    _customer_keys = ({% for key in metering.customer_keys %}"{{ key }}", {% endfor %})

{{ helper("track", [metering.actor_event], "None", "await self._track(**kwargs)", "Track an event with this actor's identifiers.") }}
{{ helper("meter", metering.actor_meter, "CustomerMeter | None", "return await self._meter(**kwargs)", "Read this customer's meter.") }}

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

{% if metering %}
{{ helper("track", track, "None", "await self._track(**kwargs)", "Enqueue an event.") }}
{{ helper("actor", metering.actor, "Actor", "return Actor(self, **kwargs)", "Bind event tracking and meter reads to a customer.", sync=true) }}
{{ helper("meter", metering.meter, "CustomerMeter | None", "return await self._meter(**kwargs)", "Read usage, credits, and balance for a customer's meter.") }}
{% endif %}
__all__ = ["Environment", "Polar", "PolarAsync"]
