from __future__ import annotations

import dataclasses
import typing

from {{ module_name }}.base import _Discriminator, deserialize
from {{ module_name }}.webhooks import (
    PolarWebhookError,
    PolarWebhookUnknownTypeError,
    PolarWebhookVerificationError,
    PolarWebhookVersionError,
    validate_event as _validate_event,
)
{% if enum_imports %}
from {{ module_name }}.{{ version }}.literals import (
{% for enum_name in enum_imports %}
    {{ enum_name }},
{% endfor %}
)
{% endif %}
{% if imports %}
from {{ module_name }}.{{ version }}.outputs import (
{% for name in imports %}
    {{ name }},
{% endfor %}
)
{% endif %}

{% for model in api.webhooks %}
@dataclasses.dataclass(kw_only=True, slots=True)
class {{ model.name }}:
{% if model.description %}
    """{{ model.description }}"""
{% endif %}
{% for field in model.fields %}
    {% if field.default is not none %}
    {{ field.name }}: {{ field.type | type_annotation }} = {{ field.default | format_default_dataclass }}
    {% elif not field.required %}
    {{ field.name }}: {{ field.type | wrap_nullable | type_annotation }} = None
    {% else %}
    {{ field.name }}: {{ field.type | type_annotation }}
    {% endif %}
{% if field.description %}
    """{{ field.description }}"""
{% endif %}

{% else %}
    ...
{% endfor %}
{% endfor %}

{% if api.webhooks %}
WebhookPayload: typing.TypeAlias = {{ webhook_union | type_annotation }}
{% else %}
WebhookPayload: typing.TypeAlias = typing.Never
{% endif %}

_KNOWN_EVENT_TYPES = frozenset({
{% for event_type in webhook_event_types %}
    {{ event_type | format_default }},
{% endfor %}
})


def validate_event(
    body: str | bytes, headers: dict[str, str], secret: str
) -> WebhookPayload:
{% if state_webhooks %}
    """Verify a raw Polar webhook request and load its typed payload. Raises
    PolarWebhookVersionError, a ValueError, for a `customer.state_changed` with grants
    from an API version before 2027-01."""
{% else %}
    """Verify a raw Polar webhook request and load its typed payload."""
{% endif %}
    return _validate_event(body, headers, secret, _KNOWN_EVENT_TYPES, _load_payload)


def _load_payload(data: dict[str, typing.Any]) -> WebhookPayload:
{% if state_webhooks %}
    if data["type"] == "customer.state_changed" and _lacks_grant_members(data):
        raise PolarWebhookVersionError(
            "customer.state_changed lists each grant's member from API version "
            "2027-01: set the webhook endpoint's API version to 2027-01 or later"
        )
{% endif %}
    return deserialize(data, WebhookPayload)
{% if state_webhooks %}


def _lacks_grant_members(data: dict[str, typing.Any]) -> bool:
    customer = data.get("data")
    grants = customer.get("granted_benefits") if isinstance(customer, dict) else None
    return isinstance(grants, list) and any(
        isinstance(grant, dict) and "member_id" not in grant for grant in grants
    )
{% endif %}

__all__ = [
    "PolarWebhookError",
    "PolarWebhookUnknownTypeError",
    "PolarWebhookVerificationError",
    "PolarWebhookVersionError",
    "validate_event",
    "WebhookPayload",
    {% for model in api.webhooks %}
    "{{ model.name }}",
    {% endfor %}
]
