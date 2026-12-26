import json
import uuid
from unittest.mock import ANY

import pytest
from sqlalchemy import select

from polar.config import settings
from polar.models import (
    Customer,
    Notification,
    NotificationEvent,
    Organization,
    Product,
    User,
)
from polar.models.refund import RefundReason
from polar.models.user_organization import (
    OrganizationNotificationSettings,
    OrganizationRole,
    UserOrganization,
)
from polar.notifications.notification import NotificationType
from polar.notifications.service import preferences_from_legacy
from polar.postgres import AsyncSession
from polar.refund.tasks import send_chargeback_prevention_notice
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails
from tests.fixtures.random_objects import (
    create_order_and_payment,
    create_refund,
    create_user,
)


async def _add_member(
    save_fixture: SaveFixture,
    organization: Organization,
    user: User,
    role: OrganizationRole,
    notification_settings: OrganizationNotificationSettings | None = None,
) -> None:
    user_organization = UserOrganization(
        user_id=user.id,
        organization_id=organization.id,
        role=role,
    )
    if notification_settings is not None:
        user_organization.notification_settings = notification_settings
        user_organization.notification_preferences = preferences_from_legacy(
            notification_settings
        )
    await save_fixture(user_organization)


@pytest.mark.anyio
class TestSendChargebackPreventionNotice:
    async def test_missing_refund_is_noop(
        self, session: AsyncSession, deliver_emails: DeliverEmails
    ) -> None:
        await send_chargeback_prevention_notice(uuid.uuid4())
        assert await deliver_emails() == []

    async def test_fans_out_to_owner_and_admins_only(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        owner = await create_user(save_fixture)
        admin = await create_user(save_fixture)
        await _add_member(save_fixture, organization, owner, OrganizationRole.owner)
        await _add_member(save_fixture, organization, admin, OrganizationRole.admin)
        for role in (OrganizationRole.member, OrganizationRole.finance):
            await _add_member(
                save_fixture, organization, await create_user(save_fixture), role
            )

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        emails = await deliver_emails()
        recipients = {email["to_email_addr"] for email in emails}
        assert recipients == {owner.email, admin.email}
        assert len(emails) == 2

    async def test_redelivered_job_sends_nothing_twice(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        refund = await create_refund(
            save_fixture, order, payment, reason=RefundReason.dispute_prevention
        )

        await send_chargeback_prevention_notice(refund.id)
        assert len(await deliver_emails()) == 1
        await send_chargeback_prevention_notice(refund.id)
        assert await deliver_emails() == []

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.organization_id == organization.id
        assert event.type == NotificationType.chargeback_prevention_refund
        assert event.dedup_key == str(refund.id)
        inbox = (await session.scalars(select(Notification))).one()
        assert inbox.user_id == user_organization.user_id

    async def test_no_admins_sends_nothing(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        member = await create_user(save_fixture)
        await _add_member(save_fixture, organization, member, OrganizationRole.member)

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        assert await deliver_emails() == []

    async def test_email_props_and_subject(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        owner = await create_user(save_fixture)
        await _add_member(save_fixture, organization, owner, OrganizationRole.owner)

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        order.invoice_number = "POLAR-2026-00042"
        await save_fixture(order)

        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        assert await deliver_emails() == [
            {
                "to_email_addr": owner.email,
                "subject": "Chargeback prevented for order POLAR-2026-00042",
                "html_content": None,
                "template": "chargeback_prevention_refund",
                "props_json": json.dumps(
                    {
                        "email": owner.email,
                        "order_number": "POLAR-2026-00042",
                        "customer_name": customer.display_name,
                        "amount": 1250,
                        "currency": "usd",
                        "refund_date": refund.created_at.isoformat(),
                        "formatted_amount": "$12.50",
                    },
                    separators=(",", ":"),
                    ensure_ascii=False,
                ),
                "from_name": settings.EMAIL_FROM_NAME,
                "from_email_addr": (
                    f"{settings.EMAIL_FROM_LOCAL}@{settings.EMAIL_FROM_DOMAIN}"
                ),
                "email_headers": None,
                "reply_to_name": settings.EMAIL_DEFAULT_REPLY_TO_NAME,
                "reply_to_email_addr": settings.EMAIL_DEFAULT_REPLY_TO_EMAIL_ADDRESS,
                "attachments": None,
                "deduplication_key": ANY,
                "unsuppress": False,
            }
        ]

    async def test_order_number_falls_back_to_id(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        owner = await create_user(save_fixture)
        await _add_member(save_fixture, organization, owner, OrganizationRole.owner)

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        order.invoice_number = None
        await save_fixture(order)

        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        [email] = await deliver_emails()
        assert json.loads(email["props_json"])["order_number"] == str(order.id)
        assert email["subject"] == f"Chargeback prevented for order {order.id}"

    async def test_skips_members_who_opted_out(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        owner = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            owner,
            OrganizationRole.owner,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=False,
                subscription_renewal=False,
            ),
        )

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        assert await deliver_emails() == []

    async def test_respects_per_member_opt_out(
        self,
        save_fixture: SaveFixture,
        deliver_emails: DeliverEmails,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        opted_out_owner = await create_user(save_fixture)
        opted_in_admin = await create_user(save_fixture)
        await _add_member(
            save_fixture,
            organization,
            opted_out_owner,
            OrganizationRole.owner,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=False,
                subscription_renewal=False,
            ),
        )
        await _add_member(
            save_fixture,
            organization,
            opted_in_admin,
            OrganizationRole.admin,
            notification_settings=OrganizationNotificationSettings(
                new_order=True,
                new_subscription=True,
                chargeback_prevention=True,
                subscription_renewal=False,
            ),
        )

        order, payment, _ = await create_order_and_payment(
            save_fixture,
            product=product,
            customer=customer,
            subtotal_amount=1000,
            tax_amount=250,
        )
        refund = await create_refund(
            save_fixture,
            order,
            payment,
            amount=1000,
            tax_amount=250,
            reason=RefundReason.dispute_prevention,
        )

        await send_chargeback_prevention_notice(refund.id)

        emails = await deliver_emails()
        recipients = {email["to_email_addr"] for email in emails}
        assert recipients == {opted_in_admin.email}
        assert opted_out_owner.email not in recipients
