import typing

from polar.metering.events import ContextualEventInput
from polar.metering.meter import CustomerMeter

if typing.TYPE_CHECKING:
    from polar.base import PolarAsyncBase


class _ActorEventInput(ContextualEventInput, closed=True): ...


class Actor:
    """Customer-bound helper returned by PolarAsync.actor()."""

    _customer_keys: tuple[str, ...] = ("customer_id", "external_customer_id")

    def __init__(self, polar: "PolarAsyncBase", **identity: typing.Any) -> None:
        self.polar = polar
        self._identity = identity

    @property
    def _customer(self) -> dict[str, typing.Any]:
        return {
            key: self._identity[key]
            for key in self._customer_keys
            if key in self._identity
        }

    async def warmup(self) -> None:
        """Ask Outpost to load this customer's state when Outpost is enabled."""
        outpost = self.polar.outpost
        if outpost is None:
            return
        from polar.outpost.errors import PolarOutpostError

        try:
            await outpost.actor(**self._customer)
        except PolarOutpostError:
            pass

    async def track(self, **event: typing.Unpack[_ActorEventInput]) -> None:
        """Track an event with this actor's identifiers attached."""
        await self._track(**event)

    async def meter(self, *, meter_id: str) -> CustomerMeter | None:
        """Read this customer's meter by Polar ID."""
        return await self._meter(meter_id=meter_id)

    async def _track(self, **event: typing.Any) -> None:
        await self.polar._track(**(event | self._identity))

    async def _meter(self, **filters: typing.Any) -> CustomerMeter | None:
        return await self.polar._meter(**(filters | self._customer))
