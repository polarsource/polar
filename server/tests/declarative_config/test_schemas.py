from pydantic.json_schema import models_json_schema

from polar.declarative_config.schemas import (
    Config,
    ConfigExport,
    config_file_json_schema,
)
from polar.version import V2027_01


def test_export_schema_is_not_split() -> None:
    _, definitions = models_json_schema(
        [(Config, "validation"), (ConfigExport, "serialization")],
        ref_template="#/components/schemas/{model}",
    )
    split = [
        name
        for name in definitions["$defs"]
        if name.startswith("Config") and name.endswith(("-Input", "-Output"))
    ]
    assert split == []


def test_custom_benefit_note_defaults_to_none() -> None:
    config = Config.model_validate(
        {
            "benefits": [
                {"type": "custom", "external_id": "support", "description": "Support"}
            ]
        }
    )

    assert config.model_dump(mode="json")["benefits"][0]["properties"] == {"note": None}


def test_file_schema_describes_what_a_file_holds() -> None:
    schema = config_file_json_schema(V2027_01)

    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {
        "$schema",
        *(set(Config.model_fields) - {"organization_id"}),
    }
    assert "metadata" in schema["$defs"]["ConfigProduct"]["properties"]
    assert {"$ref": "#/$defs/Filter"} in (
        schema["$defs"]["Filter"]["properties"]["clauses"]["items"]["anyOf"]
    )
