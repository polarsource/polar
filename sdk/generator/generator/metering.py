import dataclasses

from generator.casing import to_pascal_case
from generator.ir import (
    APIVersion,
    ArrayType,
    Field,
    Model,
    ModelRef,
    NullableType,
    Parameter,
    TypeRef,
    UnionRef,
    UnionType,
)


@dataclasses.dataclass
class Metering:
    track: list[Model]
    actor: list[Model]
    actor_event: Model
    actor_meter: list[Model]
    meter: list[Model]
    customer_keys: list[str]

    @property
    def models(self) -> list[Model]:
        return [*self.actor, self.actor_event, *self.actor_meter, *self.meter]


def metering_from_ir(api: APIVersion) -> Metering | None:
    methods = {
        method.operation_id: method
        for service in api.services
        for method in service.methods
    }
    ingest = methods.get("events:ingest")
    read = methods.get("customer_meters:list")
    if ingest is None or read is None or not isinstance(ingest.body, ModelRef):
        return None

    inputs = {model.name: model for model in api.input_models}
    body = inputs[ingest.body.name]
    events = next(field.type for field in body.fields if field.name == "events")
    assert isinstance(events, ArrayType)
    item = events.items
    if isinstance(item, UnionRef):
        variants = next(
            union.variants for union in api.input_unions if union.name == item.name
        )
    elif isinstance(item, UnionType):
        variants = item.variants
    else:
        variants = [item]
    track = [
        inputs[variant.name] for variant in variants if isinstance(variant, ModelRef)
    ]
    actor = [
        Model(
            name=f"Actor{model.name}",
            fields=[field for field in model.fields if field.metering == "actor"],
        )
        for model in track
    ]
    customers = [
        parameter for parameter in read.query_params if parameter.metering == "customer"
    ]
    meters = [
        parameter for parameter in read.query_params if parameter.metering == "meter"
    ]
    extra = [
        Field(
            name=parameter.parameter_name,
            type=parameter.type,
            required=parameter.required,
        )
        for parameter in read.query_params
        if parameter.metering == "filter"
    ]
    if (
        not track
        or not all(model.fields for model in actor)
        or not customers
        or not meters
    ):
        return None
    return Metering(
        track=track,
        actor=actor,
        actor_event=Model(name="ActorEventInput", fields=_actor_event_fields(track)),
        actor_meter=[
            Model(
                name=f"ActorMeterBy{to_pascal_case(meter.parameter_name)}",
                fields=[_identifier(meter), *extra],
            )
            for meter in meters
        ],
        meter=[
            Model(
                name=f"MeterBy{to_pascal_case(meter.parameter_name)}For{to_pascal_case(customer.parameter_name)}",
                fields=[_identifier(meter), _identifier(customer), *extra],
            )
            for meter in meters
            for customer in customers
        ],
        customer_keys=[parameter.parameter_name for parameter in customers],
    )


def _actor_event_fields(track: list[Model]) -> list[Field]:
    variants = [
        {field.name: field for field in model.fields if field.metering != "actor"}
        for model in track
    ]
    return [
        field.model_copy(
            update={"required": any(variant[name].required for variant in variants)}
        )
        for name, field in variants[0].items()
        if all(
            name in variant and variant[name].type == field.type for variant in variants
        )
    ]


def _identifier(parameter: Parameter) -> Field:
    type_ref: TypeRef = parameter.type
    if isinstance(type_ref, NullableType):
        type_ref = type_ref.inner
    if isinstance(type_ref, UnionType):
        type_ref = next(
            variant
            for variant in type_ref.variants
            if not isinstance(variant, ArrayType)
        )
    return Field(name=parameter.parameter_name, type=type_ref, required=True)
