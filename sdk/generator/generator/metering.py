import dataclasses

from generator.ir import (
    APIVersion,
    ArrayType,
    Model,
    ModelRef,
    Parameter,
    UnionRef,
    UnionType,
)


@dataclasses.dataclass
class MeteringSchemas:
    event_batch: Model | None
    event_models: dict[str, Model]
    meter_customers: dict[str, Parameter]
    meter_selectors: dict[str, Parameter]

    @property
    def supports_external_meter_id(self) -> bool:
        return "external_meter_id" in self.meter_selectors

    @property
    def has_client_helpers(self) -> bool:
        customers = {"customer_id", "external_customer_id"}
        return (
            self.event_batch is not None
            and customers <= self.event_models.keys()
            and customers <= self.meter_customers.keys()
            and "meter_id" in self.meter_selectors
        )


def resolve_metering(api: APIVersion) -> MeteringSchemas:
    methods = {
        method.operation_id: method
        for service in api.services
        for method in service.methods
    }
    inputs = {model.name: model for model in api.input_models}
    ingest = methods.get("events:ingest")
    event_batch = (
        inputs.get(ingest.body.name)
        if ingest is not None and isinstance(ingest.body, ModelRef)
        else None
    )
    event_models: dict[str, Model] = {}
    if event_batch is not None:
        for model in _event_items(api, event_batch, inputs):
            for field in model.fields:
                if field.required and field.name in {
                    "customer_id",
                    "external_customer_id",
                }:
                    event_models[field.name] = model

    meter_list = methods.get("customer_meters:list")
    query = {
        parameter.parameter_name: parameter
        for parameter in (meter_list.query_params if meter_list is not None else [])
    }
    return MeteringSchemas(
        event_batch,
        event_models,
        {
            name: parameter
            for name, parameter in query.items()
            if name in {"customer_id", "external_customer_id"}
        },
        {
            name: parameter
            for name, parameter in query.items()
            if name in {"meter_id", "external_meter_id"}
        },
    )


def _event_items(
    api: APIVersion, event_batch: Model, inputs: dict[str, Model]
) -> list[Model]:
    events = next(
        (field.type for field in event_batch.fields if field.name == "events"), None
    )
    if not isinstance(events, ArrayType):
        return []

    item = events.items
    if isinstance(item, UnionRef):
        variants = next(
            (union.variants for union in api.input_unions if union.name == item.name),
            [],
        )
    elif isinstance(item, UnionType):
        variants = item.variants
    else:
        variants = [item]
    return [
        inputs[variant.name]
        for variant in variants
        if isinstance(variant, ModelRef) and variant.name in inputs
    ]
