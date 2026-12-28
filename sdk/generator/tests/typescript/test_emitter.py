import json
import pathlib

import openapi_pydantic as op

from generator.ir import generate_ir
from typescript.emitter import TypeScriptEmitter


def test_emits_metering_and_outpost_submodules(
    code_samples_spec: op.OpenAPI, tmp_path: pathlib.Path
) -> None:
    TypeScriptEmitter(generate_ir(code_samples_spec), "1.2.3").emit(tmp_path)

    manifest = json.loads((tmp_path / "package.json").read_text())
    assert (
        manifest["exports"]["./outpost"]["import"]["default"]
        == "./dist/outpost/index.mjs"
    )
    assert manifest["peerDependenciesMeta"]["ioredis"]["optional"] is True
    for module in ("client", "event", "reducer", "scripts", "index"):
        assert (tmp_path / "src" / "outpost" / f"{module}.ts").is_file()
    tests = (tmp_path / "src" / "outpost" / "client.test.ts").read_text()
    assert 'from "../2026-04/client"' in tests
    assert '"src/outpost/index.ts"' in (tmp_path / "tsdown.config.ts").read_text()
    assert (
        manifest["exports"]["./metering"]["import"]["default"]
        == "./dist/metering/index.mjs"
    )
    assert (
        manifest["exports"]["./metering"]["require"]["default"]
        == "./dist/metering/index.cjs"
    )
    for module in (
        "actor",
        "client",
        "errors",
        "event",
        "meter",
        "index",
    ):
        assert (tmp_path / "src" / "metering" / f"{module}.ts").is_file()
    for module in ("memory", "memory.test"):
        assert (tmp_path / "src" / "metering" / "queue" / f"{module}.ts").is_file()
    assert not (tmp_path / "src" / "metering" / "client.test.ts").exists()
    client_tests = (tmp_path / "src" / "base.test.ts").read_text()
    assert (
        'import { createPolar, createPolarCore } from "./2026-04/client"'
        in client_tests
    )
    assert (tmp_path / "src" / "portability.test.ts").is_file()
    assert '"src/metering/index.ts"' in (tmp_path / "tsdown.config.ts").read_text()


def _reference(resource: str) -> dict[str, object]:
    return {"type": "string", "x-polar-catalog-reference": {"resource": resource}}


def _post(operation_id: str, schema: dict[str, object]) -> dict[str, object]:
    return {
        "post": {
            "operationId": operation_id,
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": schema}},
            },
            "responses": {"204": {"description": "Done"}},
        }
    }


def _references_spec() -> op.OpenAPI:
    return op.OpenAPI.model_validate(
        {
            "openapi": "3.1.0",
            "info": {"title": "References", "version": "2027-01"},
            "servers": [
                {"url": "https://api.example.com", "x-polar-environment": "production"}
            ],
            "paths": {
                "/grants": _post(
                    "grants:create", {"type": "array", "items": _reference("benefits")}
                ),
                "/answers": _post(
                    "answers:create",
                    {
                        "type": "object",
                        "propertyNames": _reference("custom_fields"),
                        "additionalProperties": {"type": "string"},
                    },
                ),
                "/prices": _post(
                    "prices:create", {"$ref": "#/components/schemas/ProductPrices"}
                ),
            },
            "components": {
                "schemas": {
                    "ProductPrices": {
                        "type": "object",
                        "properties": {"currency": {"type": "string"}},
                        "additionalProperties": _reference("products"),
                    }
                }
            },
        }
    )


def test_emits_catalog_references_in_bodies_and_additional_properties(
    tmp_path: pathlib.Path,
) -> None:
    spec = _references_spec()

    TypeScriptEmitter(generate_ir(spec), "1.2.3").emit(tmp_path)

    services = tmp_path / "src" / "2027-01" / "services"
    grants = (services / "grants.ts").read_text()
    assert "import type { CatalogReference, NoConfig, References }" in grants
    assert 'body: CatalogReference<R, "benefits">[]' in grants
    answers = (services / "answers.ts").read_text()
    assert "import type { CustomFieldData, NoConfig, References }" in answers
    assert "body: CustomFieldData<R>" in answers
    assert "body: ProductPrices<R>" in (services / "prices.ts").read_text()
    models = (tmp_path / "src" / "2027-01" / "models.ts").read_text()
    assert "export interface ProductPrices<R extends References = NoConfig>" in models
    assert '[key: string]: CatalogReference<R, "products"> | string' in models
