from generator.ir import APIVersion
from generator.metering import resolve_metering


def test_resolve_metering_uses_operation_schemas() -> None:
    string = {"kind": "primitive", "type": "string"}
    api = APIVersion.model_validate(
        {
            "version": "2027-01",
            "servers": [],
            "services": [
                {
                    "name": service,
                    "services": [],
                    "methods": [
                        {
                            "operation_id": operation_id,
                            "name": name,
                            "http_method": http_method,
                            "path": path,
                            "path_params": [],
                            "query_params": [
                                {
                                    "name": key,
                                    "parameter_name": key,
                                    "type": string,
                                    "required": False,
                                }
                                for key in query
                            ],
                            "body": {"kind": "model", "name": body} if body else None,
                            "response_type": "none",
                        }
                    ],
                }
                for service, operation_id, name, http_method, path, query, body in (
                    (
                        "Events",
                        "events:ingest",
                        "ingest",
                        "POST",
                        "/events/ingest",
                        [],
                        "Batch",
                    ),
                    (
                        "CustomerMeters",
                        "customer_meters:list",
                        "list",
                        "GET",
                        "/customer-meters/",
                        ["external_meter_id", "limit"],
                        None,
                    ),
                )
            ],
            "input_models": [
                {
                    "name": "Batch",
                    "fields": [
                        {
                            "name": "events",
                            "type": {
                                "kind": "array",
                                "items": {"kind": "union_ref", "name": "Event"},
                            },
                            "required": True,
                        }
                    ],
                },
                *[
                    {
                        "name": name,
                        "fields": [{"name": key, "type": string, "required": True}],
                    }
                    for name, key in (
                        ("Internal", "customer_id"),
                        ("External", "external_customer_id"),
                    )
                ],
            ],
            "input_unions": [
                {
                    "name": "Event",
                    "variants": [
                        {"kind": "model", "name": name}
                        for name in ("External", "Internal")
                    ],
                }
            ],
            "output_models": [],
            "output_unions": [],
            "webhooks": [],
            "enums": [],
        }
    )

    metering = resolve_metering(api)

    assert metering.event_batch == api.input_models[0]
    assert metering.event_models == {
        "customer_id": api.input_models[1],
        "external_customer_id": api.input_models[2],
    }
    assert list(metering.meter_selectors) == ["external_meter_id"]
    assert metering.supports_external_meter_id
