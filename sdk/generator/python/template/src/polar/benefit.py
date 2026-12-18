import dataclasses


@dataclasses.dataclass(kw_only=True)
class GrantedBenefit:
    """A benefit the customer holds.

    Attributes:
        id: Polar benefit ID: the version granted.
        external_id: Application benefit ID, shared by every version of the benefit.
        metadata: The benefit's metadata.
    """

    id: str
    external_id: str | None
    metadata: dict[str, str | int | float | bool]
