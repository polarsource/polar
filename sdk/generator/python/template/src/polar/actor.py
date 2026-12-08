import typing

from {{ module_name }}.metering.benefit import GrantedBenefit
from {{ module_name }}.metering.events import ContextualEventInput
from {{ module_name }}.metering.meter import CustomerMeter


if typing.TYPE_CHECKING:
    from {{ module_name }}.base import PolarAsyncBase


class ActorBase:
    """Customer-bound helper returned by PolarAsync.actor()."""

    def __init__(
        self,
        polar: "PolarAsyncBase",
        *,
        customer_id: str | None = None,
        member_id: str | None = None,
        external_customer_id: str | None = None,
        external_member_id: str | None = None,
    ) -> None:
        """Bind a helper to a validated actor identity.

        Args:
            polar: Polar client.
            customer_id: Polar customer ID; mutually exclusive with external_customer_id.
            member_id: Polar member ID, paired with customer_id.
            external_customer_id: Customer ID in your application.
            external_member_id: Member ID paired with external_customer_id.
        """
        self.polar = polar
        self.customer_id = customer_id
        self.member_id = member_id
        self.external_customer_id = external_customer_id
        self.external_member_id = external_member_id

    async def warmup(self) -> None:
        """Ask Outpost to load this customer's state when Outpost is enabled."""
        outpost = self.polar.outpost
        if outpost is None:
            return
        from {{ module_name }}.outpost.errors import PolarOutpostError

        try:
            await outpost.actor(
                customer_id=self.customer_id,
                external_customer_id=self.external_customer_id,
            )
        except PolarOutpostError:
            pass

    async def track(self, **event: typing.Unpack[ContextualEventInput]) -> None:
        """Track an event with this actor's identifiers attached.

        Args:
            **event: Event name and optional metadata, timestamp, or external ID.
        """
        if self.customer_id is not None:
            await self.polar.track(
                customer_id=self.customer_id, member_id=self.member_id, **event
            )
        else:
            assert self.external_customer_id is not None
            await self.polar.track(
                external_customer_id=self.external_customer_id,
                external_member_id=self.external_member_id,
                **event,
            )

    async def _meter(self, **selectors: str) -> CustomerMeter | None:
        if self.customer_id is not None:
            return await self.polar._meter(customer_id=self.customer_id, **selectors)
        assert self.external_customer_id is not None
        return await self.polar._meter(external_customer_id=self.external_customer_id, **selectors)

    async def _benefit(
        self, *, benefit_id: str | None = None, external_benefit_id: str | None = None
    ) -> GrantedBenefit | None:
        return await self.polar._benefit(
            customer_id=self.customer_id,
            external_customer_id=self.external_customer_id,
            member_id=self.member_id,
            external_member_id=self.external_member_id,
            benefit_id=benefit_id,
            external_benefit_id=external_benefit_id,
        )


def validate_actor(
    customer_id: str | None,
    member_id: str | None,
    external_customer_id: str | None,
    external_member_id: str | None,
) -> None:
    if (customer_id is None) == (external_customer_id is None):
        raise ValueError(
            "Provide exactly one customer_id or external_customer_id"
        )
    if member_id is not None and customer_id is None:
        raise ValueError("member_id requires customer_id")
    if external_member_id is not None and external_customer_id is None:
        raise ValueError("external_member_id requires external_customer_id")
