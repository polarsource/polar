from generator.ir import APIVersion
from generator.metering import metering_from_ir


def test_tagged_fields_define_helper_inputs() -> None:
    string = {"kind": "primitive", "type": "string"}
    api = APIVersion.model_validate(
        {
            "version": "2027-01",
            "servers": [],
            "services": [
                {
                    "name": "Test",
                    "services": [],
                    "methods": [
                        {
                            "name": "ingest",
                            "operation_id": "events:ingest",
                            "http_method": "POST",
                            "path": "/events",
                            "path_params": [],
                            "query_params": [],
                            "body": {"kind": "model", "name": "Batch"},
                            "response_type": "none",
                        },
                        {
                            "name": "list",
                            "operation_id": "customer_meters:list",
                            "http_method": "GET",
                            "path": "/customer-meters",
                            "path_params": [],
                            "query_params": [
                                {
                                    "name": name,
                                    "parameter_name": name,
                                    "type": string,
                                    "required": False,
                                    "metering": role,
                                }
                                for name, role in (
                                    ("account_id", "customer"),
                                    ("custom_meter_id", "meter"),
                                    ("extra_filter", "filter"),
                                    ("limit", None),
                                )
                            ],
                            "response_type": "none",
                        },
                    ],
                }
            ],
            "input_models": [
                {
                    "name": "Batch",
                    "fields": [
                        {
                            "name": "events",
                            "required": True,
                            "type": {
                                "kind": "array",
                                "items": {"kind": "model", "name": "Event"},
                            },
                        }
                    ],
                },
                {
                    "name": "Event",
                    "fields": [
                        {
                            "name": "account_id",
                            "type": string,
                            "required": True,
                            "metering": "actor",
                        },
                        {"name": "name", "type": string, "required": True},
                        {
                            "name": "extra_event_field",
                            "type": string,
                            "required": False,
                        },
                    ],
                },
            ],
            "input_unions": [],
            "output_models": [],
            "output_unions": [],
            "webhooks": [],
            "enums": [],
        }
    )

    metering = metering_from_ir(api)

    assert metering is not None
    assert [field.name for field in metering.actor[0].fields] == ["account_id"]
    assert [field.name for field in metering.actor_event.fields] == [
        "name",
        "extra_event_field",
    ]
    assert [(field.name, field.required) for field in metering.meter[0].fields] == [
        ("custom_meter_id", True),
        ("account_id", True),
        ("extra_filter", False),
    ]
