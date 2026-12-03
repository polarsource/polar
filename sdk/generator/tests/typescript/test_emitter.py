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
    assert 'import { createPolar } from "./2026-04/client"' in client_tests
    assert (tmp_path / "src" / "portability.test.ts").is_file()
    assert '"src/metering/index.ts"' in (tmp_path / "tsdown.config.ts").read_text()


def test_threads_resources_through_models_and_services(
    config_refs_spec: op.OpenAPI, tmp_path: pathlib.Path
) -> None:
    TypeScriptEmitter(generate_ir(config_refs_spec), "1.2.3").emit(tmp_path)

    source = tmp_path / "src"
    assert (source / "resources.ts").is_file()
    manifest = json.loads((tmp_path / "package.json").read_text())
    assert manifest["exports"]["./resources"]["types"] == "./dist/resources.d.cts"
    assert '"src/resources.ts"' in (tmp_path / "tsdown.config.ts").read_text()

    models = (source / "2027-01" / "models.ts").read_text()
    assert 'from "../resources"' in models
    assert (
        "export interface CheckoutExternalCreate<R extends Resources = "
        "RegisteredResources>"
    ) in models
    assert "external_products: ProductKey<R>[];" in models
    assert "| CheckoutExternalCreate<R>" in models
    assert "export interface Checkout {" in models

    checkouts = (source / "2027-01" / "services" / "checkouts.ts").read_text()
    assert 'from "../../resources"' in checkouts
    assert "body: CheckoutCreate<R>," in checkouts
    assert "external_product_id?: ProductKey<R> | ProductKey<R>[] | null;" in checkouts
    assert "create: createCheckouts<R>(client)," in checkouts
    assert "Promise<Checkout>" in checkouts

    health = (source / "2027-01" / "services" / "health.ts").read_text()
    assert "resources" not in health
    assert "export function createHealthService(client: ClientBase)" in health

    client = (source / "2027-01" / "client.ts").read_text()
    assert "createCheckoutsService<R>(client)" in client
    assert "createHealthService(client)" in client
