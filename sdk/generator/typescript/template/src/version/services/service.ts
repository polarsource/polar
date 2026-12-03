import type { ClientBase{% if service.methods %}, RequestOptions{% endif %} } from "{{ base_import }}";
{% if imports.resources %}
import type { {{ imports.resources | join(", ") }} } from "{{ resources_import }}";
{% endif %}
{% if imports.models %}
import type { {% for name in imports.models %}{{ name }}{% if not loop.last %}, {% endif %}{% endfor %} } from "{{ models_import }}";
{% endif %}
{% if imports.errors %}
import { {% for name in imports.errors %}{{ name }}{% if not loop.last %}, {% endif %}{% endfor %}} from "{{ errors_import }}";
{% endif %}
{% for sub_service in service.services %}
import { create{{ sub_service.name }}Service } from "./{{ sub_service.name | snake }}";
{% endfor %}

{% for method in service.methods %}
{% set method_type_parameters = resources_type_parameters if method | uses_resources(generics) else "" %}
{% set method_type_arguments = "<R>" if method | uses_resources(generics) else "" %}
export const {{ method.name | exported_operation_name(service.name) }} = {{ method_type_parameters }}(
  client: ClientBase,
) => {
/**
{% if method.description %}
{{ method.description | format_description }}
{% endif %}
*
{% for param in method.path_params %}
* @param {{ param.parameter_name }}{% if param.description %} - {{ param.description }}{% endif +%}
{% endfor %}
{% if method.query_params %}
* @param query - Query parameters
{% endif %}
{% if method.body %}
* @param body - Request body{% if method.body.description %}: {{ method.body.description }}{% endif +%}
{% endif %}
* @param requestOptions - Request options
{% if method.response_type == 'json' %}
* @returns {{'{'}}{{ method.response | ts_type }}{{'}'}}
{% elif method.response_type == 'text' %}
* @returns {string}
{% else %}
* @returns {void}
{% endif %}
* @throws {{'{'}}PolarNetworkError{{'}'}} When a network error occurs
* @throws {{'{'}}PolarRateLimitError{{'}'}} When the rate limit is exceeded
* @throws {{'{'}}PolarServerError{{'}'}} When the server returns a 5xx error
{% for error in method.errors %}
* @throws {{'{'}}{{ error.name }}{{'}'}} {{ error.description or 'Error with status code ' + error.status_code }}
{% endfor %}
*/
  return async (
    {% for param in method.path_params %}
    {{ param.parameter_name }}: {{ param.type | ts_type(generics=generics) }},
    {% endfor %}
    {% if method.query_params %}
    query{{ "?" if not method.query_params | selectattr("required", "eq", true) | list else "" }}: {
      {% for param in method.query_params %}
      {{ param.name }}{% if not param.required %}?{% endif %}: {{ param.type | ts_type(generics=generics) }};{% endfor %}
    },
    {% endif %}
    {% if method.body %}
    body: {{ method.body | ts_type(generics=generics) }},
    {% endif %}
    requestOptions?: RequestOptions,
  ): Promise<{{ method.response | ts_type if method.response_type == 'json' else 'string' if method.response_type == 'text' else 'void' }}> => {
    const pathParams = {
      {% for param in method.path_params %}"{{ param.name }}": {{ param.parameter_name }},{% endfor %}
    };
    const queryParams = {% if method.query_params %}{
      {% for param in method.query_params %}"{{ param.name }}": query{{ "" if param.required else "?" }}.{{ param.name }}{% if param.default %} ?? {{ param.default | format_default }}{% endif %}{% if not loop.last %}, {% endif %}{% endfor %}
      }{% else %}{}{% endif %};
    const request = client.buildRequest(
      "{{ method.http_method | upper }}",
      "{{ method.path }}",
      pathParams,
      queryParams,
      {% if method.body %}body{% else %}undefined{% endif %}
    );
    const response = await client.sendRequest(request, requestOptions);
    return client.parseResponse<{{ method.response | ts_type if method.response_type == 'json' else 'string' if method.response_type == 'text' else 'void' }}>(
      response,
      "{{ method.response_type }}",
      {
        {% for error in method.errors %}
        {{ error.status_code }}: {{ error.name }},
        {% endfor %}
      }
    );
  };
};
{% if method.pagination %}
/**
{% if method.description %}
{{ method.description | format_description }}
{% endif %}
*
{% for param in method.path_params %}
* @param {{ param.parameter_name }}{% if param.description %} - {{ param.description }}{% endif +%}
{% endfor %}
{% if method.query_params %}
* @param query - Query parameters
{% endif %}
{% if method.body %}
* @param body - Request body{% if method.body.description %}: {{ method.body.description }}{% endif +%}
{% endif %}
* @param requestOptions - Request options
* @returns {AsyncGenerator<{{ method.pagination.item_schema | ts_type }}>} A generator that yields items of type {{ method.pagination.item_schema | ts_type }}.
* @throws {{'{'}}PolarNetworkError{{'}'}} When a network error occurs
* @throws {{'{'}}PolarRateLimitError{{'}'}} When the rate limit is exceeded
* @throws {{'{'}}PolarServerError{{'}'}} When the server returns a 5xx error
{% for error in method.errors %}
* @throws {{'{'}}{{ error.name }}{{'}'}} {{ error.description or 'Error with status code ' + error.status_code }}
{% endfor %}
*/
export const {{ method.name | exported_paginator_name(service.name) }} = {{ method_type_parameters }}(
  client: ClientBase,
) => {
  return async function* (
    {% for param in method.path_params %}
    {{ param.parameter_name }}: {{ param.type | ts_type(generics=generics) }},
    {% endfor %}
    {% if method.query_params %}
    query{{ "?" if not method.query_params | selectattr("required", "eq", true) | list else "" }}: {
      {% for param in method.query_params %}
      {{ param.name }}{% if not param.required %}?{% endif %}: {{ param.type | ts_type(generics=generics) }};{% endfor %}
    },
    {% endif %}
    {% if method.body %}
    body: {{ method.body | ts_type(generics=generics) }},
    {% endif %}
    requestOptions?: RequestOptions,
  ): AsyncGenerator<{{ method.pagination.item_schema | ts_type }}> {
    let page: number;
    {% if method.query_params %}
    {% for param in method.query_params %}
    {% if param.name == 'page' %}
    page = query?.page ?? 1;
    {% endif %}
    {% endfor %}
    {% else %}
    page = 1;
    {% endif %}
    let limit: number | undefined;
    {% if method.query_params %}
    {% for param in method.query_params %}
    {% if param.name == 'limit' %}
    limit = query?.limit;
    {% endif %}
    {% endfor %}
    {% endif %}

    while (true) {
      const response = await {{ method.name | exported_operation_name(service.name) }}{{ method_type_arguments }}(client)(
        {% for param in method.path_params %}
        {{ param.parameter_name }},
        {% endfor %}
        {% if method.query_params %}
        { ...query, page, limit },
        {% else %}
        { page, limit },
        {% endif %}
        {% if method.body %}
        body,
        {% endif %}
        requestOptions,
      );
      for (const item of response.items) {
        yield item;
      }
      if (page >= response.pagination.max_page) {
        break;
      }
      page++;
    }
  };
};
{% endif %}
{% endfor %}

{% set service_type_parameters = resources_type_parameters if service | uses_resources(generics) else "" %}
{% set service_type_arguments = "<R>" if service | uses_resources(generics) else "" %}
export function create{{ service.name }}Service{{ service_type_parameters }}(client: ClientBase) {
  return {
    {% for method in service.methods %}
    {{ method.name | operation_name }}: {{ method.name | exported_operation_name(service.name) }}{{ "<R>" if method | uses_resources(generics) else "" }}(client),{% endfor %}
    {% for method in service.methods %}
    {% if method.pagination %}
    {{ method.name | paginator_name }}: {{ method.name | exported_paginator_name(service.name) }}{{ "<R>" if method | uses_resources(generics) else "" }}(client),{% endif %}
    {% endfor %}
    {% for sub_service in service.services %}
    {{ sub_service.name | service_name }}: create{{ sub_service.name }}Service{{ "<R>" if sub_service | uses_resources(generics) else "" }}(client),{% endfor %}
  };
}

export type {{ service.name }}{{ service_type_parameters }} = ReturnType<typeof create{{ service.name }}Service{{ service_type_arguments }}>;
