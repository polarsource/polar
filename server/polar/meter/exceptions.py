from typing import Literal, LiteralString

from polar.exceptions import PolarRequestValidationError

_REASONS: dict[str, LiteralString] = {
    "products": "still attached to active products",
    "subscriptions": "still used by active subscriptions",
    "benefits": "still referenced by active benefits",
}


class MeterInUse(PolarRequestValidationError):
    def __init__(
        self, used_by: Literal["products", "subscriptions", "benefits"]
    ) -> None:
        super().__init__(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "is_archived"),
                    "msg": f"Cannot archive meter that is {_REASONS[used_by]}",
                    "input": True,
                }
            ]
        )
