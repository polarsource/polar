from __future__ import annotations

import typing
{% if input_uses_extra_items or helper_inputs or track_inputs %}

import typing_extensions
{% endif %}

from polar.base import _Discriminator

{% if input_enum_imports %}
from polar.{{ version }}.literals import (
{% for enum_name in input_enum_imports %}
    {{ enum_name }},
{% endfor %}
)
{% endif %}

{% for model in api.input_models + helper_inputs %}
{% if model.additional_properties and not model.fields %}
{{ model.name }}: typing.TypeAlias = dict[str, {{ model.additional_properties | type_annotation }}]
{% if model.description %}
"""{{ model.description }}"""
{% endif %}

{% else %}
class {{ model.name }}({% if model.additional_properties %}typing_extensions.TypedDict, extra_items={{ model.additional_properties | type_annotation }}{% elif model in helper_inputs %}typing_extensions.TypedDict, closed=True{% elif model in track_inputs.values() %}typing_extensions.TypedDict{% else %}typing.TypedDict{% endif %}):
{% if model.description %}
    """{{ model.description }}"""
{% endif %}
{% for field in model.fields %}
    {% if not field.required %}
    {{ field.name }}: typing.NotRequired[{{ field.type | type_annotation }}]
    {% else %}
    {{ field.name }}: {{ field.type | type_annotation }}
    {% endif %}
    {% if field.description and model not in helper_inputs %}
    """{{ field.description }}"""
    {% endif %}

{% else %}
    ...
{% endfor %}

{% endif %}
{% endfor %}

{% for name, model in track_inputs.items() %}
class {{ name }}({{ model.name }}, closed=True):
    ...

{% endfor %}

{% for union in api.input_unions %}
{% if union.variants %}
{{ union.name }}: typing.TypeAlias = {{ union | type_annotation }}
{% if union.description %}
"""{{ union.description }}"""
{% endif %}

{% endif %}
{% endfor %}
