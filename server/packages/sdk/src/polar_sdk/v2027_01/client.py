import typing

from polar_sdk.actor import ActorBase, validate_actor
from polar_sdk.auth import WorkloadIdentity
from polar_sdk.base import (
    OutpostOptions,
    PolarAsyncBase,
    PolarSyncBase,
    RequestTimeout,
    _DefaultEventQueue,
    resolve_base_url,
    resolve_organization,
)
from polar_sdk.benefit import GrantedBenefit
from polar_sdk.metering.meter import CustomerMeter
from polar_sdk.metering.queue import EventQueue, OnAck, OnRejected
from polar_sdk.v2027_01.services.benefit_grants import (
    BenefitGrantsAsync,
    BenefitGrantsSync,
)
from polar_sdk.v2027_01.services.benefits import BenefitsAsync, BenefitsSync
from polar_sdk.v2027_01.services.checkout_links import (
    CheckoutLinksAsync,
    CheckoutLinksSync,
)
from polar_sdk.v2027_01.services.checkouts import CheckoutsAsync, CheckoutsSync
from polar_sdk.v2027_01.services.custom_fields import (
    CustomFieldsAsync,
    CustomFieldsSync,
)
from polar_sdk.v2027_01.services.customer_meters import (
    CustomerMetersAsync,
    CustomerMetersSync,
)
from polar_sdk.v2027_01.services.customer_portal import (
    CustomerPortalAsync,
    CustomerPortalSync,
)
from polar_sdk.v2027_01.services.customer_seats import (
    CustomerSeatsAsync,
    CustomerSeatsSync,
)
from polar_sdk.v2027_01.services.customer_sessions import (
    CustomerSessionsAsync,
    CustomerSessionsSync,
)
from polar_sdk.v2027_01.services.customers import CustomersAsync, CustomersSync
from polar_sdk.v2027_01.services.discounts import DiscountsAsync, DiscountsSync
from polar_sdk.v2027_01.services.disputes import DisputesAsync, DisputesSync
from polar_sdk.v2027_01.services.event_types import EventTypesAsync, EventTypesSync
from polar_sdk.v2027_01.services.events import EventsAsync, EventsSync
from polar_sdk.v2027_01.services.files import FilesAsync, FilesSync
from polar_sdk.v2027_01.services.license_keys import LicenseKeysAsync, LicenseKeysSync
from polar_sdk.v2027_01.services.meters import MetersAsync, MetersSync
from polar_sdk.v2027_01.services.metrics import MetricsAsync, MetricsSync
from polar_sdk.v2027_01.services.oauth2 import Oauth2Async, Oauth2Sync
from polar_sdk.v2027_01.services.orders import OrdersAsync, OrdersSync
from polar_sdk.v2027_01.services.organization_domains import (
    OrganizationDomainsAsync,
    OrganizationDomainsSync,
)
from polar_sdk.v2027_01.services.organizations import (
    OrganizationsAsync,
    OrganizationsSync,
)
from polar_sdk.v2027_01.services.payments import PaymentsAsync, PaymentsSync
from polar_sdk.v2027_01.services.platform_webhooks import (
    PlatformWebhooksAsync,
    PlatformWebhooksSync,
)
from polar_sdk.v2027_01.services.products import ProductsAsync, ProductsSync
from polar_sdk.v2027_01.services.refunds import RefundsAsync, RefundsSync
from polar_sdk.v2027_01.services.subscriptions import (
    SubscriptionsAsync,
    SubscriptionsSync,
)
from polar_sdk.v2027_01.services.webhooks import WebhooksAsync, WebhooksSync
from polar_sdk.v2027_01.webhooks import (
    _KNOWN_EVENT_TYPES,
    WebhookPayload,
    _load_payload,
)
from polar_sdk.webhooks import validate_event

Environment = typing.Literal["production", "sandbox"]
SERVERS: typing.Final[dict[Environment, str]] = {
    "production": "https://api.polar.sh",
    "sandbox": "https://sandbox-api.polar.sh",
}


class Polar(PolarSyncBase):
    version: str = "2027-01"

    @typing.overload
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
        organization_external_id: None = None,
    ) -> None: ...
    @typing.overload
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: None = None,
        organization_external_id: str | None = None,
    ) -> None: ...
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
        organization_external_id: str | None = None,
    ) -> None:
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(
            resolved_base_url,
            access_token,
            timeout,
            resolve_organization(organization_id, organization_external_id),
        )
        self.events = EventsSync(self._client)
        self.customer_portal = CustomerPortalSync(self._client)
        self.customers = CustomersSync(self._client)
        self.checkouts = CheckoutsSync(self._client)
        self.subscriptions = SubscriptionsSync(self._client)
        self.products = ProductsSync(self._client)
        self.license_keys = LicenseKeysSync(self._client)
        self.orders = OrdersSync(self._client)
        self.organizations = OrganizationsSync(self._client)
        self.customer_meters = CustomerMetersSync(self._client)
        self.metrics = MetricsSync(self._client)
        self.discounts = DiscountsSync(self._client)
        self.oauth2 = Oauth2Sync(self._client)
        self.meters = MetersSync(self._client)
        self.benefits = BenefitsSync(self._client)
        self.payments = PaymentsSync(self._client)
        self.disputes = DisputesSync(self._client)
        self.refunds = RefundsSync(self._client)
        self.webhooks = WebhooksSync(self._client)
        self.platform_webhooks = PlatformWebhooksSync(self._client)
        self.benefit_grants = BenefitGrantsSync(self._client)
        self.checkout_links = CheckoutLinksSync(self._client)
        self.customer_sessions = CustomerSessionsSync(self._client)
        self.files = FilesSync(self._client)
        self.customer_seats = CustomerSeatsSync(self._client)
        self.organization_domains = OrganizationDomainsSync(self._client)
        self.custom_fields = CustomFieldsSync(self._client)
        self.event_types = EventTypesSync(self._client)

    def validate_webhook(
        self, body: str | bytes, headers: dict[str, str], secret: str
    ) -> WebhookPayload:
        """Verify a raw Polar webhook request and load its typed payload."""
        return validate_event(body, headers, secret, _KNOWN_EVENT_TYPES, _load_payload)


class Actor(ActorBase):
    @typing.overload
    async def meter(self, *, meter_id: str) -> CustomerMeter | None: ...
    @typing.overload
    async def meter(self, *, external_meter_id: str) -> CustomerMeter | None: ...

    async def meter(self, **selectors: str) -> CustomerMeter | None:
        return await self._meter(**selectors)

    @typing.overload
    async def benefit(self, *, benefit_id: str) -> GrantedBenefit | None: ...

    @typing.overload
    async def benefit(self, *, external_benefit_id: str) -> GrantedBenefit | None: ...

    async def benefit(
        self, *, benefit_id: str | None = None, external_benefit_id: str | None = None
    ) -> GrantedBenefit | None:
        """The benefit this customer holds, with its metadata, or None. With a member, a
        grant to that member or to the customer counts."""
        return await self._benefit(
            benefit_id=benefit_id, external_benefit_id=external_benefit_id
        )


class PolarAsync(PolarAsyncBase):
    version: str = "2027-01"

    @typing.overload
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str | typing.Awaitable[str]],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
        organization_external_id: None = None,
        event_queue: EventQueue
        | None
        | typing.Literal[_DefaultEventQueue.MEMORY] = _DefaultEventQueue.MEMORY,
        on_event_ack: OnAck | None = None,
        on_event_rejected: OnRejected | None = None,
        outpost: OutpostOptions | None = None,
    ) -> None: ...
    @typing.overload
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str | typing.Awaitable[str]],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: None = None,
        organization_external_id: str | None = None,
        event_queue: EventQueue
        | None
        | typing.Literal[_DefaultEventQueue.MEMORY] = _DefaultEventQueue.MEMORY,
        on_event_ack: OnAck | None = None,
        on_event_rejected: OnRejected | None = None,
        outpost: OutpostOptions | None = None,
    ) -> None: ...
    def __init__(
        self,
        access_token: str | WorkloadIdentity[str | typing.Awaitable[str]],
        *,
        environment: Environment = "production",
        base_url: str | None = None,
        timeout: RequestTimeout | None = 5.0,
        organization_id: str | None = None,
        organization_external_id: str | None = None,
        event_queue: EventQueue
        | None
        | typing.Literal[_DefaultEventQueue.MEMORY] = _DefaultEventQueue.MEMORY,
        on_event_ack: OnAck | None = None,
        on_event_rejected: OnRejected | None = None,
        outpost: OutpostOptions | None = None,
    ) -> None:
        resolved_base_url = resolve_base_url(SERVERS, environment, base_url)
        super().__init__(
            resolved_base_url,
            access_token,
            timeout,
            resolve_organization(organization_id, organization_external_id),
            event_queue=event_queue,
            on_event_ack=on_event_ack,
            on_event_rejected=on_event_rejected,
            outpost=outpost,
        )
        self.events = EventsAsync(self._client)
        self.customer_portal = CustomerPortalAsync(self._client)
        self.customers = CustomersAsync(self._client)
        self.checkouts = CheckoutsAsync(self._client)
        self.subscriptions = SubscriptionsAsync(self._client)
        self.products = ProductsAsync(self._client)
        self.license_keys = LicenseKeysAsync(self._client)
        self.orders = OrdersAsync(self._client)
        self.organizations = OrganizationsAsync(self._client)
        self.customer_meters = CustomerMetersAsync(self._client)
        self.metrics = MetricsAsync(self._client)
        self.discounts = DiscountsAsync(self._client)
        self.oauth2 = Oauth2Async(self._client)
        self.meters = MetersAsync(self._client)
        self.benefits = BenefitsAsync(self._client)
        self.payments = PaymentsAsync(self._client)
        self.disputes = DisputesAsync(self._client)
        self.refunds = RefundsAsync(self._client)
        self.webhooks = WebhooksAsync(self._client)
        self.platform_webhooks = PlatformWebhooksAsync(self._client)
        self.benefit_grants = BenefitGrantsAsync(self._client)
        self.checkout_links = CheckoutLinksAsync(self._client)
        self.customer_sessions = CustomerSessionsAsync(self._client)
        self.files = FilesAsync(self._client)
        self.customer_seats = CustomerSeatsAsync(self._client)
        self.organization_domains = OrganizationDomainsAsync(self._client)
        self.custom_fields = CustomFieldsAsync(self._client)
        self.event_types = EventTypesAsync(self._client)

    @typing.overload
    def actor(self, *, customer_id: str, member_id: str | None = None) -> Actor: ...

    @typing.overload
    def actor(
        self, *, external_customer_id: str, external_member_id: str | None = None
    ) -> Actor: ...

    def actor(
        self,
        *,
        customer_id: str | None = None,
        member_id: str | None = None,
        external_customer_id: str | None = None,
        external_member_id: str | None = None,
    ) -> Actor:
        """Create customer-bound helper.

        Args:
            customer_id: Polar customer ID; mutually exclusive with external_customer_id.
            member_id: Polar member ID, paired with customer_id.
            external_customer_id: Customer ID in your application.
            external_member_id: Member ID paired with external_customer_id.

        Returns:
            A helper that attaches this identity to events and reads customer meters.

        Raises:
            ValueError: Customer or member identifiers are inconsistent.
        """
        validate_actor(customer_id, member_id, external_customer_id, external_member_id)
        return Actor(
            self,
            customer_id=customer_id,
            member_id=member_id,
            external_customer_id=external_customer_id,
            external_member_id=external_member_id,
        )

    @typing.overload
    async def meter(
        self, *, meter_id: str, customer_id: str
    ) -> CustomerMeter | None: ...
    @typing.overload
    async def meter(
        self, *, meter_id: str, external_customer_id: str
    ) -> CustomerMeter | None: ...
    @typing.overload
    async def meter(
        self, *, external_meter_id: str, customer_id: str
    ) -> CustomerMeter | None: ...
    @typing.overload
    async def meter(
        self, *, external_meter_id: str, external_customer_id: str
    ) -> CustomerMeter | None: ...

    async def meter(self, **selectors: str) -> CustomerMeter | None:
        """Read a customer meter from Outpost or the Polar API."""
        return await self._meter(**selectors)

    @typing.overload
    async def benefit(
        self, *, customer_id: str, member_id: str | None = None, benefit_id: str
    ) -> GrantedBenefit | None: ...

    @typing.overload
    async def benefit(
        self,
        *,
        customer_id: str,
        member_id: str | None = None,
        external_benefit_id: str,
    ) -> GrantedBenefit | None: ...

    @typing.overload
    async def benefit(
        self,
        *,
        external_customer_id: str,
        external_member_id: str | None = None,
        benefit_id: str,
    ) -> GrantedBenefit | None: ...

    @typing.overload
    async def benefit(
        self,
        *,
        external_customer_id: str,
        external_member_id: str | None = None,
        external_benefit_id: str,
    ) -> GrantedBenefit | None: ...

    async def benefit(self, **selectors: str | None) -> GrantedBenefit | None:
        """The benefit a customer holds, with its metadata, or None, from Outpost or the
        Polar API. With a member, a grant to that member or to the customer counts."""
        return await self._benefit(**selectors)

    async def validate_webhook(
        self, body: str | bytes, headers: dict[str, str], secret: str
    ) -> WebhookPayload:
        """Verify a raw Polar webhook request and load its typed payload.
        With Outpost, a `customer.state_changed` also updates the customer's benefits
        before the next pull; while Redis is out of reach, the pull catches up. Raises
        ValueError for a `customer.state_changed` from an API version before 2027-01."""
        event = validate_event(body, headers, secret, _KNOWN_EVENT_TYPES, _load_payload)
        await self._apply(event)
        return event


__all__ = ["Actor", "Environment", "Polar", "PolarAsync"]
