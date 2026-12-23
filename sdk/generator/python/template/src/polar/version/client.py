import typing

from {{ module_name }}.actor import ActorBase, validate_actor
from {{ module_name }}.auth import WorkloadIdentity
from {{ module_name }}.benefit import GrantedBenefit
from {{ module_name }}.metering.meter import CustomerMeter
from {{ module_name }}.base import OutpostOptions, PolarAsyncBase, PolarSyncBase, RequestTimeout, _DefaultEventQueue, resolve_base_url, resolve_organization
from {{ module_name }}.metering.queue import EventQueue, OnAck, OnRejected
{% if state_webhooks %}
from {{ module_name }}.{{ version }}.webhooks import WebhookPayload, _KNOWN_EVENT_TYPES, _load_payload
from {{ module_name }}.webhooks import validate_event
{% endif %}

{% for service in api.services %}
from {{ module_name }}.{{ version }}.services.{{ service.name | service_name }} import {{ service.name }}Async
from {{ module_name }}.{{ version }}.services.{{ service.name | service_name }} import {{ service.name }}Sync
{% endfor %}

Environment = typing.Literal[{% for server in api.servers %}"{{ server.environment }}"{% if not loop.last %}, {% endif %}{% endfor %}]
SERVERS: typing.Final[dict[Environment, str]] = {
{% for server in api.servers %}
    "{{ server.environment }}": "{{ server.url }}",
{% endfor %}
}


{% set selectors = [("str | None", "None"), ("None", "str | None"), ("str | None", "str | None")] %}
class Polar(PolarSyncBase):
    version: str = "{{ api.version }}"

{% for internal, external in selectors %}
{% if not loop.last %}
    @typing.overload
{% endif %}
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: {{ internal }} = None,
        organization_external_id: {{ external }} = None,
    ) -> None:{% if not loop.last %} ...{% endif %}

{% endfor %}
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(
            resolved_base_url, access_token, timeout,
            resolve_organization(organization_id, organization_external_id),
        )
{% for service in api.services %}
        self.{{ service.name | service_name }} = {{ service.name }}Sync(self._client)
{% endfor %}
{% if state_webhooks %}

    def validate_webhook(
        self, body: str | bytes, headers: dict[str, str], secret: str
    ) -> WebhookPayload:
        """Verify a raw Polar webhook request and load its typed payload."""
        return validate_event(body, headers, secret, _KNOWN_EVENT_TYPES, _load_payload)
{% endif %}


class Actor(ActorBase):
{% if meter_selectors | length > 1 %}
{% for name, type in meter_selectors.items() %}
    @typing.overload
    async def meter(self, *, {{ name }}: {{ type | type_annotation }}) -> CustomerMeter | None: ...
{% endfor %}

    async def meter(self, **selectors: str) -> CustomerMeter | None:
        return await self._meter(**selectors)
{% elif meter_selectors %}
{% for name, type in meter_selectors.items() %}
    async def meter(self, *, {{ name }}: {{ type | type_annotation }}) -> CustomerMeter | None:
        return await self._meter({{ name }}={{ name }})
{% endfor %}
{% elif not benefit_checks %}
    pass
{% endif %}
{% if benefit_checks %}

    @typing.overload
    async def benefit(self, *, benefit_id: str) -> GrantedBenefit | None: ...

    @typing.overload
    async def benefit(self, *, external_benefit_id: str) -> GrantedBenefit | None: ...

    async def benefit(
        self, *, benefit_id: str | None = None, external_benefit_id: str | None = None
    ) -> GrantedBenefit | None:
        """The benefit this customer holds, with its metadata, or None. With a member, a
        grant to that member or to the customer counts."""
        return await self._benefit(
            benefit_id=benefit_id, external_benefit_id=external_benefit_id
        )
{% endif %}


class PolarAsync(PolarAsyncBase):
    version: str = "{{ api.version }}"

{% for internal, external in selectors %}
{% if not loop.last %}
    @typing.overload
{% endif %}
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str | typing.Awaitable[str]],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: {{ internal }} = None,
        organization_external_id: {{ external }} = None,
        event_queue: EventQueue | None | typing.Literal[_DefaultEventQueue.MEMORY] = _DefaultEventQueue.MEMORY,
        on_event_ack: OnAck | None = None,
        on_event_rejected: OnRejected | None = None,
        outpost: OutpostOptions | None = None,
    ) -> None:{% if not loop.last %} ...{% endif %}

{% endfor %}
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(
            resolved_base_url, access_token, timeout,
            resolve_organization(organization_id, organization_external_id),
            event_queue=event_queue, on_event_ack=on_event_ack,
            on_event_rejected=on_event_rejected, outpost=outpost,
        )
{% for service in api.services %}
        self.{{ service.name | service_name }} = {{ service.name }}Async(self._client)
{% endfor %}

    @typing.overload
    def actor(
        self, *, customer_id: str, member_id: str | None = None
    ) -> Actor: ...

    @typing.overload
    def actor(
        self, *, external_customer_id: str, external_member_id: str | None = None
    ) -> Actor: ...

    def actor(
        self,
        *,
        customer_id: str | None = None,
        member_id: str | None = None,
        external_customer_id: str | None = None,
        external_member_id: str | None = None,
    ) -> Actor:
        """Create customer-bound helper.

        Args:
            customer_id: Polar customer ID; mutually exclusive with external_customer_id.
            member_id: Polar member ID, paired with customer_id.
            external_customer_id: Customer ID in your application.
            external_member_id: Member ID paired with external_customer_id.

        Returns:
            A helper that attaches this identity to events and reads customer meters.

        Raises:
            ValueError: Customer or member identifiers are inconsistent.
        """
        validate_actor(
            customer_id, member_id, external_customer_id, external_member_id
        )
        return Actor(
            self,
            customer_id=customer_id,
            member_id=member_id,
            external_customer_id=external_customer_id,
            external_member_id=external_member_id,
        )

{% if meter_selectors and customer_selectors %}
{% for meter, meter_type in meter_selectors.items() %}
{% for customer, customer_type in customer_selectors.items() %}
    @typing.overload
    async def meter(self, *, {{ meter }}: {{ meter_type | type_annotation }}, {{ customer }}: {{ customer_type | type_annotation }}) -> CustomerMeter | None: ...
{% endfor %}
{% endfor %}

    async def meter(self, **selectors: str) -> CustomerMeter | None:
        """Read a customer meter from Outpost or the Polar API."""
        return await self._meter(**selectors)
{% endif %}
{% if benefit_checks %}
{% for customer, member in [("customer_id", "member_id"), ("external_customer_id", "external_member_id")] %}
{% for benefit in ["benefit_id", "external_benefit_id"] %}

    @typing.overload
    async def benefit(
        self, *, {{ customer }}: str, {{ member }}: str | None = None, {{ benefit }}: str
    ) -> GrantedBenefit | None: ...
{% endfor %}
{% endfor %}

    async def benefit(self, **selectors: str | None) -> GrantedBenefit | None:
        """The benefit a customer holds, with its metadata, or None, from Outpost or the
        Polar API. With a member, a grant to that member or to the customer counts."""
        return await self._benefit(**selectors)
{% endif %}
{% if state_webhooks %}

    async def validate_webhook(
        self, body: str | bytes, headers: dict[str, str], secret: str
    ) -> WebhookPayload:
        """Verify a raw Polar webhook request and load its typed payload.
        With Outpost, a `customer.state_changed` also updates the customer's benefits
        before the next pull; while Redis is out of reach, the pull catches up. Raises
        ValueError for a `customer.state_changed` from an API version before 2027-01."""
        event = validate_event(
            body, headers, secret, _KNOWN_EVENT_TYPES, _load_payload
        )
        await self._apply(event)
        return event
{% endif %}

__all__ = ["Actor", "Environment", "Polar", "PolarAsync"]
