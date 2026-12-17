import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import inspect as sa_inspect

from polar.auth.models import AuthSubject
from polar.authz.service import get_accessible_org_ids
from polar.benefit.grant.scope import plan_change_args
from polar.customer.repository import CustomerRepository
from polar.customer_seat.sender import send_seat_invitation_email
from polar.eventstream.service import publish as eventstream_publish
from polar.exceptions import PolarError
from polar.kit.crypto import generate_token_hash_pair
from polar.kit.db.postgres import AsyncSession
from polar.member.repository import MemberRepository
from polar.member.service import member_service
from polar.member_session.service import member_session as member_session_service
from polar.models import (
    Customer,
    CustomerSeat,
    Member,
    Order,
    Organization,
    Platform,
    Product,
    Subscription,
    User,
)
from polar.models.customer_seat import SeatStatus
from polar.models.webhook_endpoint import WebhookEventType
from polar.organization.repository import OrganizationRepository
from polar.postgres import AsyncReadSession
from polar.webhook.service import webhook as webhook_service
from polar.worker import enqueue_job, make_bulk_job_delay_calculator

from .repository import CustomerSeatRepository

log = structlog.get_logger()

INVITATION_TOKEN_PREFIX = "polar_st_"
INVITATION_TOKEN_TTL = timedelta(days=1)


def _generate_invitation_token() -> tuple[str, str, datetime]:
    token, token_hash = generate_token_hash_pair(prefix=INVITATION_TOKEN_PREFIX)
    return token, token_hash, datetime.now(UTC) + INVITATION_TOKEN_TTL


class SeatError(PolarError): ...


class SeatNotAvailable(SeatError):
    def __init__(self, source_id: uuid.UUID, reason: str | None = None) -> None:
        self.source_id = source_id
        message = reason or f"No available seats for {source_id}"
        super().__init__(message, 400)


class InvalidInvitationToken(SeatError):
    def __init__(self, token: str) -> None:
        self.token = token
        message = "Invalid or expired invitation token"
        super().__init__(message, 400)


class SeatAlreadyAssigned(SeatError):
    def __init__(self, customer_email: str) -> None:
        self.customer_email = customer_email
        message = "Seat is already assigned to this customer."
        super().__init__(message, 400)


class SeatNotPending(SeatError):
    def __init__(self) -> None:
        message = "Seat is not in pending status"
        super().__init__(message, 400)


class InvalidSeatAssignmentRequest(SeatError):
    def __init__(self, message: str | None = None) -> None:
        if message is None:
            message = "Exactly one of email, external_customer_id, or customer_id must be provided"
        super().__init__(message, 400)


class CustomerNotFound(SeatError):
    def __init__(self, customer_identifier: str) -> None:
        self.customer_identifier = customer_identifier
        message = f"Customer not found: {customer_identifier}"
        super().__init__(message, 404)


class MemberNotFound(SeatError):
    def __init__(self, member_identifier: str) -> None:
        self.member_identifier = member_identifier
        message = f"Member not found: {member_identifier}"
        super().__init__(message, 404)


class MemberEmailMismatch(SeatError):
    def __init__(self, external_member_id: str, expected_email: str) -> None:
        self.external_member_id = external_member_id
        self.expected_email = expected_email
        message = (
            f"Member with external_member_id '{external_member_id}' exists but "
            "has a different email."
        )
        super().__init__(message, 400)


SeatContainer = Subscription | Order


@dataclass
class SeatAssignmentTarget:
    """Resolved target for a seat assignment."""

    customer: Customer | None
    """The billing customer (purchaser) to store on the seat."""

    member: Member | None
    """The member to store on the seat (if member was created)."""

    email: str | None
    """The seat member's email, to store on the seat."""

    seat_member_email: str | None
    """The email of the person getting the seat (for invitation emails).
    None for team customers without email — invitation is skipped."""


class SeatService:
    def _resolve_billing_manager_display(self, customer: Customer) -> str:
        """Resolve billing manager display string for invitation emails."""
        if customer.email is not None:
            return customer.email
        owner = customer.owner
        return (owner.email if owner else None) or customer.display_name

    def _get_product(self, container: SeatContainer) -> Product | None:
        return container.product

    def _get_organization_id(self, container: SeatContainer) -> uuid.UUID:
        return container.organization.id

    def _get_container_id(self, container: SeatContainer) -> uuid.UUID:
        return container.id

    def _is_subscription(self, container: SeatContainer) -> bool:
        return isinstance(container, Subscription)

    async def _enqueue_benefit_grant(
        self,
        seat: CustomerSeat,
        product_id: uuid.UUID,
        *,
        plan_change_id: uuid.UUID | None = None,
    ) -> None:
        """Enqueue benefit grant job for a claimed seat."""
        if seat.subscription_id:
            enqueue_job(
                "benefit.enqueue_benefits_grants",
                task="grant",
                customer_id=seat.customer_id,
                product_id=product_id,
                member_id=seat.member_id,
                subscription_id=seat.subscription_id,
                **plan_change_args(plan_change_id),
            )
        else:
            enqueue_job(
                "benefit.enqueue_benefits_grants",
                task="grant",
                customer_id=seat.customer_id,
                product_id=product_id,
                member_id=seat.member_id,
                order_id=seat.order_id,
            )

    async def _publish_seat_claimed_event(
        self, seat: CustomerSeat, product_id: uuid.UUID
    ) -> None:
        """Publish eventstream event for seat claimed."""
        await eventstream_publish(
            "customer_seat.claimed",
            {
                "seat_id": str(seat.id),
                "subscription_id": str(seat.subscription_id)
                if seat.subscription_id
                else None,
                "order_id": str(seat.order_id) if seat.order_id else None,
                "product_id": str(product_id),
            },
            customer_id=seat.customer_id,
        )

    async def _send_seat_claimed_webhook(
        self, session: AsyncSession, organization_id: uuid.UUID, seat: CustomerSeat
    ) -> None:
        """Send webhook for seat claimed."""
        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(organization_id)
        if organization:
            await webhook_service.send(
                session,
                organization,
                WebhookEventType.customer_seat_claimed,
                seat,
            )

    async def list_seats(
        self,
        session: AsyncReadSession,
        container: SeatContainer,
    ) -> Sequence[CustomerSeat]:
        repository = CustomerSeatRepository.from_session(session)
        return await repository.list_by_container(
            container,
            options=repository.get_eager_options(),
        )

    async def get_available_seats_count(
        self,
        session: AsyncReadSession,
        container: SeatContainer,
    ) -> int:
        repository = CustomerSeatRepository.from_session(session)
        return await repository.get_available_seats_count_for_container(container)

    async def count_assigned_seats_for_subscription(
        self,
        session: AsyncReadSession,
        subscription: Subscription,
    ) -> int:
        repository = CustomerSeatRepository.from_session(session)
        return await repository.count_assigned_seats_for_subscription(subscription.id)

    async def assign_seat(
        self,
        session: AsyncSession,
        container: SeatContainer,
        *,
        email: str | None = None,
        external_customer_id: str | None = None,
        customer_id: uuid.UUID | None = None,
        external_member_id: str | None = None,
        member_id: uuid.UUID | None = None,
        metadata: dict[str, Any] | None = None,
        immediate_claim: bool = False,
        plan_change_id: uuid.UUID | None = None,
    ) -> CustomerSeat:
        product = self._get_product(container)
        source_id = self._get_container_id(container)

        if product is None:
            raise SeatNotAvailable(source_id, "Container has no associated product")

        organization_id = self._get_organization_id(container)
        billing_manager_customer = container.customer
        billing_customer_id = container.customer_id
        is_subscription = self._is_subscription(container)

        repository = CustomerSeatRepository.from_session(session)

        # Lock the container's `seats` row and re-read it before checking
        # availability. A concurrent subscription seat update (customer-portal
        # PATCH /subscriptions/{id}) locks the same subscription row with
        # FOR UPDATE while validating the new seat count; without this lock,
        # `get_available_seats_count_for_container` below would read a stale
        # `seats` value from the identity map, letting a seat assignment slip
        # in between the subscription update's validation and its commit and
        # over-provision seats. FOR UPDATE serializes the two paths on the
        # same row (same pattern as payout/service.py:cancel and
        # organization_review/tasks).
        await session.refresh(
            container, attribute_names=["seats", "status"], with_for_update=True
        )
        await self._validate_seat_container(repository, container)

        available_seats = await repository.get_available_seats_count_for_container(
            container
        )
        if available_seats <= 0:
            raise SeatNotAvailable(source_id)

        organization_repository = OrganizationRepository.from_session(session)
        organization = await organization_repository.get_by_id(organization_id)

        target = await self._resolve_member_model_target(
            session,
            repository,
            container,
            billing_customer_id,
            organization_id,
            email,
            customer_id,
            external_customer_id,
            external_member_id,
            member_id,
        )

        invitation_token: str | None = None
        invitation_token_hash: str | None = None
        token_expires_at: datetime | None = None
        if not immediate_claim:
            invitation_token, invitation_token_hash, token_expires_at = (
                _generate_invitation_token()
            )

        revoked_seat = await repository.get_revoked_seat_by_container(container)

        if revoked_seat:
            seat = revoked_seat
            seat.status = SeatStatus.claimed if immediate_claim else SeatStatus.pending
            seat.invitation_token_hash = invitation_token_hash
            seat.invitation_token_expires_at = token_expires_at
            seat.customer_id = target.customer.id if target.customer else None
            seat.member = target.member
            seat.email = target.email
            seat.seat_metadata = metadata or {}
            seat.revoked_at = None
            seat.claimed_at = datetime.now(UTC) if immediate_claim else None
        else:
            seat = CustomerSeat(
                status=SeatStatus.claimed if immediate_claim else SeatStatus.pending,
                invitation_token_hash=invitation_token_hash,
                invitation_token_expires_at=token_expires_at,
                customer=target.customer,
                member=target.member,
                email=target.email,
                seat_metadata=metadata or {},
                claimed_at=datetime.now(UTC) if immediate_claim else None,
            )
            if is_subscription:
                seat.subscription_id = source_id
            else:
                seat.order_id = source_id
            session.add(seat)

        await session.flush()

        if immediate_claim:
            log.info(
                "Seat immediately claimed",
                seat_id=seat.id,
                organization_id=organization_id,
                product_id=product.id,
                member_id=seat.member_id,
                subscription_id=seat.subscription_id,
                order_id=seat.order_id,
                customer_id=seat.customer_id,
            )
            await self._publish_seat_claimed_event(seat, product.id)
            await self._enqueue_benefit_grant(
                seat, product.id, plan_change_id=plan_change_id
            )
            await self._send_seat_claimed_webhook(session, organization_id, seat)
        else:
            log.info(
                "Seat assigned",
                seat_id=seat.id,
                organization_id=organization_id,
                product_id=product.id,
                member_id=seat.member_id,
                subscription_id=seat.subscription_id,
                order_id=seat.order_id,
                customer_id=seat.customer_id,
            )
            if organization:
                if target.seat_member_email is not None:
                    assert invitation_token is not None
                    billing_manager_display = self._resolve_billing_manager_display(
                        billing_manager_customer
                    )
                    send_seat_invitation_email(
                        customer_email=target.seat_member_email,
                        seat=seat,
                        invitation_token=invitation_token,
                        organization=organization,
                        product_name=product.name,
                        billing_manager_email=billing_manager_display,
                    )
                await webhook_service.send(
                    session,
                    organization,
                    WebhookEventType.customer_seat_assigned,
                    seat,
                )

        return seat

    async def _validate_seat_container(
        self, repository: CustomerSeatRepository, container: SeatContainer
    ) -> None:
        if isinstance(container, Subscription):
            if not container.active:
                raise SeatNotAvailable(container.id, "Subscription must be active")
        else:
            if not container.paid:
                raise SeatNotAvailable(
                    container.id, "Order must be paid before assigning seats"
                )
            if await repository.are_order_benefits_revoked(container.id):
                raise SeatNotAvailable(
                    container.id, "Order benefits were revoked by a refund or dispute"
                )

    async def get_seat_by_token(
        self,
        session: AsyncReadSession,
        invitation_token: str,
    ) -> CustomerSeat | None:
        repository = CustomerSeatRepository.from_session(session)
        seat = await repository.get_by_invitation_token(
            invitation_token,
            options=repository.get_eager_options(),
        )

        if not seat or seat.is_revoked() or seat.is_claimed():
            return None

        if (
            seat.invitation_token_expires_at
            and seat.invitation_token_expires_at < datetime.now(UTC)
        ):
            return None

        return seat

    async def claim_seat(
        self,
        session: AsyncSession,
        invitation_token: str,
    ) -> tuple[CustomerSeat, str]:
        repository = CustomerSeatRepository.from_session(session)

        seat = await repository.get_by_invitation_token(
            invitation_token,
            options=repository.get_eager_options(),
        )

        if not seat or seat.is_revoked():
            raise InvalidInvitationToken(invitation_token)

        if (
            seat.invitation_token_expires_at
            and seat.invitation_token_expires_at < datetime.now(UTC)
        ):
            raise InvalidInvitationToken(invitation_token)

        # Reject already-claimed tokens for security
        if seat.is_claimed():
            raise InvalidInvitationToken(invitation_token)

        container = seat.subscription or seat.order
        if container is None or container.is_deleted:
            raise InvalidInvitationToken(invitation_token)
        try:
            await self._validate_seat_container(repository, container)
        except SeatNotAvailable as e:
            raise InvalidInvitationToken(invitation_token) from e

        product = container.product
        if product is None:
            raise InvalidInvitationToken(invitation_token)

        organization_id = product.organization_id
        product_id = product.id

        # Validate seat has required data
        if not seat.customer_id:
            raise InvalidInvitationToken(invitation_token)

        # seat.customer_id is the billing customer (purchaser).
        customer_repository = CustomerRepository.from_session(session)
        session_customer = await customer_repository.get_by_id(seat.customer_id)
        if not session_customer:
            raise InvalidInvitationToken(invitation_token)

        if not seat.member_id:
            # Pending seat being claimed: create a member under billing customer
            if not seat.email:
                raise InvalidInvitationToken(invitation_token)
            member = await member_service.get_or_create_by_email(
                session,
                customer_id=session_customer.id,
                organization_id=organization_id,
                email=seat.email,
            )
            seat.member_id = member.id

        # Claim the seat
        seat.status = SeatStatus.claimed
        seat.claimed_at = datetime.now(UTC)
        seat.invitation_token_hash = None  # Single-use token

        await session.flush()

        await self._publish_seat_claimed_event(seat, product_id)
        await self._enqueue_benefit_grant(seat, product_id)

        assert seat.member_id is not None
        member_repository = MemberRepository.from_session(session)
        claim_member = await member_repository.get_by_id(seat.member_id)
        if claim_member is None:
            # The seat's member was deleted between assignment and claim.
            # `session_customer` is the billing (purchaser) customer, so issuing a
            # customer session here would hand the seat-claimer purchaser-scope
            # access. Reject the claim instead — the member must be re-created.
            raise InvalidInvitationToken(invitation_token)
        session_token, _ = await member_session_service.create_member_session(
            session, claim_member
        )

        log.info(
            "Seat claimed",
            seat_id=seat.id,
            customer_id=seat.customer_id,
            member_id=seat.member_id,
            subscription_id=seat.subscription_id,
            order_id=seat.order_id,
            organization_id=organization_id,
        )

        await self._send_seat_claimed_webhook(session, organization_id, seat)

        return seat, session_token

    async def revoke_seat(
        self,
        session: AsyncSession,
        seat: CustomerSeat,
    ) -> CustomerSeat:
        if seat.is_revoked():
            return seat

        # Get product and organization from either subscription or order
        if seat.subscription_id and seat.subscription:
            product_id = seat.subscription.product_id
            organization = seat.subscription.product.organization
        elif seat.order_id and seat.order and seat.order.product_id:
            product_id = seat.order.product_id
            organization = seat.order.organization
        else:
            raise ValueError("Seat must have either subscription or order")

        # Capture customer_id and member_id before clearing to avoid race condition
        original_customer_id = seat.customer_id
        original_member_id = seat.member_id

        # Revoke benefits from the customer before clearing the customer_id
        if original_customer_id:
            if seat.subscription_id:
                enqueue_job(
                    "benefit.enqueue_benefits_grants",
                    task="revoke",
                    customer_id=original_customer_id,
                    product_id=product_id,
                    member_id=original_member_id,
                    subscription_id=seat.subscription_id,
                )
            else:
                enqueue_job(
                    "benefit.enqueue_benefits_grants",
                    task="revoke",
                    customer_id=original_customer_id,
                    product_id=product_id,
                    member_id=original_member_id,
                    order_id=seat.order_id,
                )

        seat.status = SeatStatus.revoked
        seat.revoked_at = datetime.now(UTC)
        seat.invitation_token_hash = None
        seat.customer_id = None
        seat.member_id = None
        seat.email = None

        await session.flush()

        log.info(
            "Seat revoked",
            seat_id=seat.id,
            subscription_id=seat.subscription_id,
            order_id=seat.order_id,
        )

        await webhook_service.send(
            session,
            organization,
            WebhookEventType.customer_seat_revoked,
            seat,
        )

        return seat

    async def get_seat(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[Platform | User | Organization],
        seat_id: uuid.UUID,
    ) -> CustomerSeat | None:
        repository = CustomerSeatRepository.from_session(session)
        org_ids = await get_accessible_org_ids(session, auth_subject)

        seat = await repository.get_by_id_and_org_ids(
            org_ids,
            seat_id,
            options=repository.get_eager_options(),
        )

        if not seat:
            return None

        return seat

    async def resend_invitation(
        self,
        session: AsyncSession,
        seat: CustomerSeat,
    ) -> CustomerSeat:
        # Get product info and organization from either subscription or order
        if seat.subscription_id and seat.subscription and seat.subscription.product:
            organization = seat.subscription.product.organization
            product_name = seat.subscription.product.name
            billing_customer = seat.subscription.customer
        elif seat.order_id and seat.order and seat.order.product:
            organization = seat.order.organization
            product_name = seat.order.product.name
            billing_customer = seat.order.customer
        else:
            raise ValueError("Seat must have either subscription or order")

        if not seat.is_pending():
            raise SeatNotPending()

        if seat.invitation_token_hash is None:
            raise InvalidInvitationToken("")

        state = sa_inspect(seat)
        seat_member_email = None
        if seat.email:
            seat_member_email = seat.email
        elif "member" not in state.unloaded and seat.member and seat.member.email:
            seat_member_email = seat.member.email
        elif "customer" not in state.unloaded and seat.customer and seat.customer.email:
            seat_member_email = seat.customer.email

        if not seat_member_email:
            raise InvalidInvitationToken("")

        invitation_token, invitation_token_hash, token_expires_at = (
            _generate_invitation_token()
        )
        seat.invitation_token_hash = invitation_token_hash
        seat.invitation_token_expires_at = token_expires_at
        await session.flush()

        log.info(
            "Resending seat invitation",
            seat_id=seat.id,
            customer_id=seat.customer_id,
            subscription_id=seat.subscription_id,
            order_id=seat.order_id,
        )

        billing_manager_display = self._resolve_billing_manager_display(
            billing_customer
        )

        send_seat_invitation_email(
            customer_email=seat_member_email,
            seat=seat,
            invitation_token=invitation_token,
            organization=organization,
            product_name=product_name,
            billing_manager_email=billing_manager_display,
        )

        return seat

    async def get_seat_for_customer(
        self,
        session: AsyncReadSession,
        customer: Customer,
        seat_id: uuid.UUID,
    ) -> CustomerSeat | None:
        """Get a seat and verify it belongs to a subscription or order owned by the customer."""
        repository = CustomerSeatRepository.from_session(session)

        seat = await repository.get_by_id_for_customer(
            seat_id,
            customer.id,
            options=repository.get_eager_options(),
        )

        return seat

    async def revoke_all_seats_for_subscription(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> int:
        """
        Revoke all non-revoked seats for a subscription.

        This is typically called when a subscription is cancelled to ensure
        all seat holders lose access to their benefits.

        Returns the number of seats revoked.
        """
        repository = CustomerSeatRepository.from_session(session)

        all_seats = await repository.list_by_subscription_id(
            subscription.id,
            options=repository.get_eager_options(),
        )

        active_seats = [seat for seat in all_seats if not seat.is_revoked()]

        revoked_count = 0
        for seat in active_seats:
            await self.revoke_seat(session, seat)
            revoked_count += 1

        if revoked_count > 0:
            await session.flush()
            log.info(
                "Revoked all seats for subscription",
                subscription_id=subscription.id,
                seats_revoked=revoked_count,
            )

        return revoked_count

    async def revoke_all_seats_for_order(
        self,
        session: AsyncSession,
        order: Order,
    ) -> int:
        repository = CustomerSeatRepository.from_session(session)

        all_seats = await repository.list_by_order_id(
            order.id,
            options=repository.get_eager_options(),
        )

        active_seats = [seat for seat in all_seats if not seat.is_revoked()]

        for seat in active_seats:
            await self.revoke_seat(session, seat)

        if active_seats:
            log.info(
                "Revoked all seats for order",
                order_id=order.id,
                seats_revoked=len(active_seats),
            )

        return len(active_seats)

    async def _get_or_create_member_for_seat(
        self,
        session: AsyncSession,
        billing_customer_id: uuid.UUID,
        organization_id: uuid.UUID,
        email: str,
    ) -> Member:
        """
        Get or create a Member for a seat assignment under the billing customer.

        Instead of creating a separate Customer for each seat member, we create
        Members under the billing customer (the purchaser).

        Args:
            session: Database session
            billing_customer_id: The customer who purchased (billing manager)
            organization_id: Organization ID
            email: Email of the seat member

        Returns:
            Member entity for the seat member
        """
        return await member_service.get_or_create_by_email(
            session,
            customer_id=billing_customer_id,
            organization_id=organization_id,
            email=email,
        )

    async def _resolve_member_model_target(
        self,
        session: AsyncSession,
        repository: CustomerSeatRepository,
        container: SeatContainer,
        billing_customer_id: uuid.UUID,
        organization_id: uuid.UUID,
        email: str | None,
        customer_id: uuid.UUID | None,
        external_customer_id: str | None,
        external_member_id: str | None,
        member_id: uuid.UUID | None,
    ) -> SeatAssignmentTarget:
        # Backward compat: resolve customer_id/external_customer_id to email
        customer_repository = CustomerRepository.from_session(session)
        if customer_id or external_customer_id:
            if customer_id:
                customer = await customer_repository.get_by_id_and_organization(
                    customer_id, organization_id
                )
            else:
                customer = (
                    await customer_repository.get_by_external_id_and_organization(
                        external_customer_id,  # type: ignore[arg-type]
                        organization_id,
                    )
                )
            if customer is None:
                raise InvalidSeatAssignmentRequest(
                    "Customer not found for the provided "
                    "customer_id or external_customer_id."
                )
            if not email:
                email = customer.email

        member = await self._resolve_member(
            session,
            billing_customer_id,
            organization_id,
            email,
            external_member_id,
            member_id,
        )

        existing_seat = await repository.get_by_container_and_email(
            container, member.email
        )
        if existing_seat and not existing_seat.is_revoked():
            raise SeatAlreadyAssigned(member.email)

        billing_customer = await customer_repository.get_by_id(
            billing_customer_id, include_deleted=True
        )

        return SeatAssignmentTarget(
            customer=billing_customer,
            member=member,
            email=member.email,
            seat_member_email=member.email,
        )

    async def _resolve_member(
        self,
        session: AsyncSession,
        billing_customer_id: uuid.UUID,
        organization_id: uuid.UUID,
        email: str | None,
        external_member_id: str | None,
        member_id: uuid.UUID | None,
    ) -> Member:
        member_repository = MemberRepository.from_session(session)

        if member_id is not None:
            member = await member_repository.get_by_id_and_customer_id(
                member_id, billing_customer_id
            )
            if not member:
                raise MemberNotFound(str(member_id))
            return member

        if external_member_id is not None:
            return await self._resolve_member_by_external_id(
                session,
                member_repository,
                billing_customer_id,
                organization_id,
                email,
                external_member_id,
            )

        if email:
            return await self._get_or_create_member_for_seat(
                session, billing_customer_id, organization_id, email
            )

        raise InvalidSeatAssignmentRequest(
            "At least one of email, external_member_id, or member_id must be provided."
        )

    async def _resolve_member_by_external_id(
        self,
        session: AsyncSession,
        member_repository: MemberRepository,
        billing_customer_id: uuid.UUID,
        organization_id: uuid.UUID,
        email: str | None,
        external_member_id: str,
    ) -> Member:
        # 1. Look up by external_id
        member = await member_repository.get_by_customer_id_and_external_id(
            billing_customer_id, external_member_id
        )

        if member:
            if email and member.email.lower() != email.lower():
                raise MemberEmailMismatch(external_member_id, email)
            return member

        if not email:
            raise MemberNotFound(external_member_id)

        # 2. Get or create by email (no external_id — we control linking below)
        member = await member_service.get_or_create_by_email(
            session,
            customer_id=billing_customer_id,
            organization_id=organization_id,
            email=email,
        )

        # 3. Link external_id if needed
        if member.external_id is None:
            await member_repository.update(
                member, update_dict={"external_id": external_member_id}
            )
            log.info(
                "Linked external_id to existing member",
                member_id=member.id,
                customer_id=billing_customer_id,
                organization_id=organization_id,
            )
        elif member.external_id != external_member_id:
            raise MemberEmailMismatch(external_member_id, email)

        return member

    async def update_product_benefits_grants(
        self, session: AsyncReadSession, product: Product
    ) -> None:
        """Re-sync benefit grants for all claimed seats of a product.

        When a merchant updates the benefits of a seat-based product,
        we need to enqueue benefit grant jobs for each claimed seat holder
        so they receive the updated benefits.
        """
        repository = CustomerSeatRepository.from_session(session)

        sub_count = await repository.count_claimed_by_product_via_subscriptions(
            product.id
        )
        ord_count = await repository.count_claimed_by_product_via_orders(product.id)
        total_count = sub_count + ord_count
        calculate_delay = make_bulk_job_delay_calculator(total_count)

        index = 0
        sub_stmt = repository.get_claimed_by_product_via_subscriptions(product.id)
        async for seat in repository.stream(sub_stmt):
            enqueue_job(
                "benefit.enqueue_benefits_grants",
                task="grant",
                customer_id=seat.customer_id,
                product_id=product.id,
                member_id=seat.member_id,
                subscription_id=seat.subscription_id,
                delay=calculate_delay(index),
            )
            index += 1

        ord_stmt = repository.get_claimed_by_product_via_orders(product.id)
        async for seat in repository.stream(ord_stmt):
            enqueue_job(
                "benefit.enqueue_benefits_grants",
                task="grant",
                customer_id=seat.customer_id,
                product_id=product.id,
                member_id=seat.member_id,
                order_id=seat.order_id,
                delay=calculate_delay(index),
            )
            index += 1

    async def update_subscription_benefits_grants(
        self,
        session: AsyncReadSession,
        subscription: Subscription,
        *,
        plan_change_id: uuid.UUID,
    ) -> None:
        """Re-sync benefit grants for claimed seats of a single subscription.

        Used when a subscription's product changes mid-cycle: existing
        seat holders must pick up the new product's benefits (and lose any
        outdated grants from the previous product).
        """
        repository = CustomerSeatRepository.from_session(session)
        seats = await repository.list_by_subscription_id(subscription.id)
        claimed_seats = [
            seat
            for seat in seats
            if seat.status == SeatStatus.claimed and seat.customer_id is not None
        ]

        calculate_delay = make_bulk_job_delay_calculator(len(claimed_seats))
        for index, seat in enumerate(claimed_seats):
            enqueue_job(
                "benefit.enqueue_benefits_grants",
                task="grant",
                customer_id=seat.customer_id,
                product_id=subscription.product_id,
                member_id=seat.member_id,
                subscription_id=seat.subscription_id,
                delay=calculate_delay(index),
                plan_change_id=plan_change_id,
            )


seat_service = SeatService()
