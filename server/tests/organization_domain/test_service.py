import dns.exception
import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.kit.utils import utc_now
from polar.models import (
    Notification,
    NotificationEvent,
    Organization,
    OrganizationDomain,
    User,
    UserOrganization,
)
from polar.models.organization import OrganizationStatus
from polar.models.user_organization import OrganizationRole
from polar.organization_domain.service import (
    organization_domain as organization_domain_service,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture
from tests.fixtures.notifications import DeliverEmails, assert_default_sender_emails


@pytest.mark.anyio
class TestReverify:
    async def test_manually_verified_untouched(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        lookup_txt_mock = mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value=set()
        )
        domain = OrganizationDomain(
            organization=organization, domain="acme.com", verified_at=utc_now()
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at is not None
        lookup_txt_mock.assert_not_called()

    async def test_record_still_present(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        verified_at = utc_now()
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
            verified_at=verified_at,
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at == verified_at

    async def test_record_removed_emails_the_managers(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        member_by_role_settings_off: dict[OrganizationRole, User],
        deliver_emails: DeliverEmails,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value=set()
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
            verified_at=utc_now(),
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at is None
        assert domain.verification_lost_at is not None
        assert_default_sender_emails(
            await deliver_emails(),
            [
                member_by_role_settings_off[role]
                for role in (OrganizationRole.owner, OrganizationRole.admin)
            ],
            template="domain_verification_lost",
            subject="acme.com is no longer verified",
            props={
                "domain": "acme.com",
                "organization_name": organization.name,
                "settings_url": (
                    f"{settings.FRONTEND_BASE_URL}/dashboard/{organization.slug}"
                    "/settings#domains"
                ),
                "record_name": "_polar-challenge.acme.com",
                "record_value": "TOKEN",
            },
        )

    async def test_verification_lost_again_notifies_again(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
        deliver_emails: DeliverEmails,
    ) -> None:
        mocker.patch("polar.organization_domain.service.enqueue_job")
        lookup_txt_mock = mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value=set()
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
            verified_at=utc_now(),
        )
        await save_fixture(domain)

        sent = []
        keys = set()
        for records in (set(), set(), {"TOKEN"}, set()):
            lookup_txt_mock.return_value = records
            await save_fixture(organization)
            [domain] = await organization_domain_service.reverify(session, organization)
            sent.append(len(await deliver_emails()))
            if domain.verification_lost_at is not None:
                keys.add(f"{domain.id}:{domain.verification_lost_at.isoformat()}")

        assert sent == [1, 0, 0, 1]
        events = (await session.scalars(select(NotificationEvent))).all()
        assert {event.type for event in events} == {"domain_verification_lost"}
        assert {event.dedup_key for event in events} == keys
        assert {event.organization_id for event in events} == {organization.id}
        inbox = (await session.scalars(select(Notification.user_id))).all()
        assert inbox == [user_organization.user_id] * 2

    async def test_lookup_failure_keeps_verification(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service.dns.asyncresolver.resolve",
            side_effect=dns.exception.Timeout,
        )
        verified_at = utc_now()
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
            verified_at=verified_at,
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at == verified_at
        assert domain.verification_lost_at is None

    async def test_pending_record_added(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
            verification_lost_at=utc_now(),
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at is not None
        assert domain.verification_lost_at is None

    async def test_pending_verified_elsewhere(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value={"TOKEN"}
        )
        await save_fixture(
            OrganizationDomain(
                organization=organization_second,
                domain="acme.com",
                verified_at=utc_now(),
            )
        )
        domain = OrganizationDomain(
            organization=organization,
            domain="acme.com",
            verification_record_value="TOKEN",
        )
        await save_fixture(domain)

        await organization_domain_service.reverify(session, organization)

        assert domain.verified_at is None

    async def test_record_removed_unregisters_payment_method_domains(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        mocker.patch(
            "polar.organization_domain.service._lookup_txt", return_value=set()
        )
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.embed_hosts = ["acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization,
                domain="acme.com",
                verification_record_value="TOKEN",
                verified_at=utc_now(),
            )
        )

        await organization_domain_service.reverify(session, organization)

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.unregister_payment_method_domains",
            domains=["acme.com"],
        )


@pytest.mark.anyio
class TestRegisterPaymentMethodDomains:
    async def test_only_embed_hosts_under_verified_domain(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.embed_hosts = ["shop.acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        await organization_domain_service.register_payment_method_domains(
            session, organization
        )

        enqueue_job_mock.assert_called_once_with(
            "organization_domain.register_payment_method_domains",
            domains=["shop.acme.com"],
        )

    async def test_organization_not_active(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.status = OrganizationStatus.REVIEW
        organization.embed_hosts = ["shop.acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        await organization_domain_service.register_payment_method_domains(
            session, organization
        )

        enqueue_job_mock.assert_not_called()

    async def test_organization_without_checkout(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.organization_domain.service.enqueue_job")
        organization.capabilities = {
            **organization.capabilities,
            "checkout_payments": False,
        }
        organization.embed_hosts = ["shop.acme.com"]
        await save_fixture(organization)
        await save_fixture(
            OrganizationDomain(
                organization=organization, domain="acme.com", verified_at=utc_now()
            )
        )

        await organization_domain_service.register_payment_method_domains(
            session, organization
        )

        enqueue_job_mock.assert_not_called()
