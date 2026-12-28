from typing import Any

import pytest
from pydantic import ValidationError
from pytest_mock import MockerFixture
from sqlalchemy.exc import IntegrityError

from polar.auth.models import AuthSubject, is_user
from polar.customer.repository import CustomerRepository
from polar.customer.schemas.customer import (
    CustomerIndividualCreate,
    CustomerUpdate,
)
from polar.customer.service import customer as customer_service
from polar.event.system import SystemEvent
from polar.exceptions import PolarRequestValidationError
from polar.kit.address import Address, AddressInput, CountryAlpha2, CountryAlpha2Input
from polar.kit.anonymization import anonymize_for_deletion
from polar.kit.pagination import PaginationParams
from polar.kit.utils import utc_now
from polar.kit.versioning import APIVersion, api_version_context
from polar.member.repository import MemberRepository
from polar.models import Customer, Organization, User, UserOrganization
from polar.models.customer import CustomerType
from polar.models.member import Member, MemberRole
from polar.models.webhook_endpoint import CustomerWebhookEventType, WebhookEventType
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.tax.tax_id import TaxIDFormat
from polar.version import V2026_04, V2026_10
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer, create_member


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth
    async def test_not_accessible_organization(
        self, session: AsyncSession, auth_subject: AuthSubject[User], customer: Customer
    ) -> None:
        customers, total = await customer_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )
        assert len(customers) == 0
        assert total == 0

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_metadata_filter(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        customer1 = await create_customer(
            save_fixture,
            organization=organization,
            email="customer1@example.com",
            user_metadata={"user_id": "ABC"},
        )
        customer2 = await create_customer(
            save_fixture,
            organization=organization,
            email="customer2@example.com",
            user_metadata={"user_id": "DEF"},
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="customer3@example.com",
            user_metadata={"user_id": "GHI"},
        )

        customers, total = await customer_service.list(
            session,
            auth_subject,
            metadata={"user_id": ["ABC", "DEF"]},
            pagination=PaginationParams(1, 10),
        )

        assert len(customers) == 2
        assert total == 2

        assert customer1 in customers
        assert customer2 in customers

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_query_escapes_percent_character(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # `%` is a SQL LIKE wildcard for any string; it must be treated
        # literally so a search for it does not return every customer.
        await create_customer(
            save_fixture,
            organization=organization,
            email="alice@example.com",
            name="Alice 50% Off",
        )
        # `bob` has "50" (without `%`) in his name: the buggy unescaped
        # pattern `%50%%` would match him too, the fixed one must not.
        await create_customer(
            save_fixture,
            organization=organization,
            email="bob@example.com",
            name="Bob 50 Off",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="carol@example.com",
            name="Carol",
        )

        customers, total = await customer_service.list(
            session,
            auth_subject,
            query="50%",
            pagination=PaginationParams(1, 10),
        )

        assert total == 1
        assert customers[0].email == "alice@example.com"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_query_escapes_underscore_character(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # `_` is a SQL LIKE wildcard for any single character; it must be
        # treated literally so `user_one` does not also match `userAone`.
        await create_customer(
            save_fixture,
            organization=organization,
            email="user_one@example.com",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="userAone@example.com",
        )

        customers, total = await customer_service.list(
            session,
            auth_subject,
            query="user_one",
            pagination=PaginationParams(1, 10),
        )

        assert total == 1
        assert customers[0].email == "user_one@example.com"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_query_external_id_is_prefix_match(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        # external_id keeps prefix-match semantics: a non-prefix substring
        # must not match it (guards istartswith against regressing to contains).
        await create_customer(
            save_fixture,
            organization=organization,
            email="c1@example.com",
            external_id="ext_1_23",
        )
        await create_customer(
            save_fixture,
            organization=organization,
            email="c2@example.com",
            external_id="other_ext_1_23",
        )

        customers, total = await customer_service.list(
            session,
            auth_subject,
            query="ext_1",
            pagination=PaginationParams(1, 10),
        )
        assert total == 1
        assert customers[0].external_id == "ext_1_23"

        # "1_23" is a suffix of both external_ids but a prefix of neither,
        # and the underscore keeps it out of the randomized fixture emails.
        customers, total = await customer_service.list(
            session,
            auth_subject,
            query="1_23",
            pagination=PaginationParams(1, 10),
        )
        assert total == 0


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_not_accessible_organization(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await customer_service.create(
                session,
                CustomerIndividualCreate(
                    email="customer@example.com", organization_id=organization.id
                ),
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_existing_external_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
        customer_external_id: Customer,
    ) -> None:
        payload: dict[str, Any] = {
            "email": "customer@example.com",
            "external_id": customer_external_id.external_id,
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError):
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
            await session.flush()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_existing_email(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        assert customer.email is not None
        payload: dict[str, Any] = {
            "email": customer.email.upper()  # Check case-insensitive index
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError):
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
            await session.flush()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_valid(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload: dict[str, Any] = {
            "email": "customer.new@example.com",
            "external_id": "123",
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        customer = await customer_service.create(
            session, CustomerIndividualCreate.model_validate(payload), auth_subject
        )
        await session.flush()

        assert customer.external_id == "123"
        assert customer.email == "customer.new@example.com"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_creates_owner_member_when_flag_enabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        payload: dict[str, Any] = {
            "email": "customer.with.member@example.com",
            "name": "Test Customer",
            "external_id": "member_test_123",
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        customer = await customer_service.create(
            session, CustomerIndividualCreate.model_validate(payload), auth_subject
        )
        await session.flush()

        assert customer.email == "customer.with.member@example.com"
        assert customer.name == "Test Customer"

        member_repository = MemberRepository.from_session(session)
        member = await member_repository.get_by_customer_and_email(customer)
        assert member is not None
        assert member.customer_id == customer.id
        assert member.email == customer.email
        assert member.name == customer.name
        assert member.external_id == customer.external_id
        assert member.role == MemberRole.owner

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_owner_override_all_fields(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that owner email, name, and external_id can be overridden."""
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        payload: dict[str, Any] = {
            "email": "customer@polar.sh",
            "name": "Customer Name",
            "external_id": "customer_ext_123",
            "owner": {
                "email": "owner@polar.sh",
                "name": "Owner Name",
                "external_id": "owner_ext_456",
            },
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        customer = await customer_service.create(
            session, CustomerIndividualCreate.model_validate(payload), auth_subject
        )
        await session.flush()

        assert customer.email == "customer@polar.sh"
        assert customer.name == "Customer Name"
        assert customer.external_id == "customer_ext_123"

        member_repository = MemberRepository.from_session(session)
        member = await member_repository.get_owner_by_customer_id(customer.id)
        assert member is not None
        assert member.customer_id == customer.id
        assert member.email == "owner@polar.sh"
        assert member.name == "Owner Name"
        assert member.external_id == "owner_ext_456"
        assert member.role == MemberRole.owner

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_concurrent_create_duplicate_email(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
        customer: Customer,
    ) -> None:
        """Race condition: pre-check passes but INSERT hits unique constraint on email."""
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        mocker.patch.object(
            CustomerRepository,
            "get_by_email_and_organization",
            return_value=None,
        )

        payload: dict[str, Any] = {
            "email": customer.email,
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
        assert exc_info.value.errors()[0]["loc"] == ("body", "email")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_concurrent_create_duplicate_external_id(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
        customer_external_id: Customer,
    ) -> None:
        """Race condition: pre-check passes but INSERT hits unique constraint on external_id."""
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        mocker.patch.object(
            CustomerRepository,
            "get_by_email_and_organization",
            return_value=None,
        )
        mocker.patch.object(
            CustomerRepository,
            "get_by_external_id_and_organization",
            return_value=None,
        )

        payload: dict[str, Any] = {
            "email": "unique.race.condition@example.com",
            "external_id": customer_external_id.external_id,
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
        assert exc_info.value.errors()[0]["loc"] == ("body", "external_id")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_tax_id_without_billing_address(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Creating a customer with tax_id but no billing_address should fail."""
        payload: dict[str, Any] = {
            "email": "taxid-no-address@example.com",
            "tax_id": "FR61954506077",
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
        assert exc_info.value.errors()[0]["loc"] == ("body", "billing_address")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_invalid_tax_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Creating a customer with an invalid tax_id should fail."""
        payload: dict[str, Any] = {
            "email": "invalid-taxid@example.com",
            "tax_id": "INVALID",
            "billing_address": {"country": "FR"},
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.create(
                session, CustomerIndividualCreate.model_validate(payload), auth_subject
            )
        assert exc_info.value.errors()[0]["loc"] == ("body", "tax_id")

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_valid_tax_id(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Creating a customer with a valid tax_id should validate and store it as a tuple."""
        payload: dict[str, Any] = {
            "email": "valid-taxid@example.com",
            "tax_id": "FR61954506077",
            "billing_address": {"country": "FR"},
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        customer = await customer_service.create(
            session, CustomerIndividualCreate.model_validate(payload), auth_subject
        )
        await session.flush()

        assert customer.tax_id is not None
        assert customer.tax_id[0] == "FR61954506077"
        assert customer.tax_id[1] == TaxIDFormat.eu_vat

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"), AuthSubjectFixture(subject="organization")
    )
    async def test_billing_name(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        payload: dict[str, Any] = {
            "email": "billing-name@example.com",
            "name": "John Doe",
            "billing_name": "Acme Inc.",
        }
        if is_user(auth_subject):
            payload["organization_id"] = str(organization.id)

        customer = await customer_service.create(
            session, CustomerIndividualCreate.model_validate(payload), auth_subject
        )
        await session.flush()

        assert customer.name == "John Doe"
        assert customer.actual_billing_name == "Acme Inc."


@pytest.mark.anyio
class TestCreateForOrganization:
    @pytest.mark.parametrize("send_webhooks", [True, False])
    async def test_member_created_webhook_follows_send_webhooks(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        send_webhooks: bool,
    ) -> None:
        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)
        webhook_send_mock = mocker.patch("polar.member.service.webhook_service.send")

        customer = await customer_service.create_for_organization(
            session,
            organization,
            email="imported@example.com",
            send_webhooks=send_webhooks,
        )

        assert customer.owner is not None
        member_created_calls = [
            call
            for call in webhook_send_mock.call_args_list
            if call.args[2] == WebhookEventType.member_created
        ]
        assert len(member_created_calls) == (1 if send_webhooks else 0)


@pytest.mark.anyio
class TestUpdate:
    async def test_existing_external_id(
        self, session: AsyncSession, customer: Customer, customer_external_id: Customer
    ) -> None:
        assert customer_external_id.external_id is not None
        with pytest.raises(PolarRequestValidationError):
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(external_id=customer_external_id.external_id),
            )
            await session.flush()

    @pytest.mark.parametrize(
        "external_id",
        [
            pytest.param("123", id="different external_id"),
            pytest.param(None, id="remove external_id"),
        ],
    )
    async def test_cant_update_external_id(
        self,
        external_id: str | None,
        session: AsyncSession,
        customer_external_id: Customer,
    ) -> None:
        if external_id is None:
            with pytest.raises(ValidationError):
                CustomerUpdate.model_validate({"external_id": None})
            return
        with pytest.raises(PolarRequestValidationError):
            await customer_service.update(
                session,
                customer_external_id,
                CustomerUpdate(external_id=external_id),
            )
            await session.flush()

    async def test_explicit_null_billing_address(self) -> None:
        with pytest.raises(ValidationError):
            CustomerUpdate.model_validate({"billing_address": None})

    @pytest.mark.parametrize("api_version", [V2026_04, V2026_10], ids=str)
    async def test_legacy_null_fields_leave_customer_unchanged(
        self,
        api_version: APIVersion,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        billing_address = Address(country=CountryAlpha2("FR"))
        customer = await create_customer(
            save_fixture,
            organization=organization,
            external_id="legacy-customer",
            billing_address=billing_address,
        )

        with api_version_context(api_version):
            update = CustomerUpdate.model_validate(
                {"external_id": None, "billing_address": None}
            )
            await customer_service.update(session, customer, update)

        await session.flush()
        await session.refresh(customer)
        assert customer.external_id == "legacy-customer"
        assert customer.billing_address == billing_address

    async def test_existing_email(
        self, session: AsyncSession, customer: Customer, customer_second: Customer
    ) -> None:
        assert customer_second.email is not None
        with pytest.raises(PolarRequestValidationError):
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(email=customer_second.email),
            )
            await session.flush()

    @pytest.mark.parametrize(
        "email",
        [
            pytest.param("customer@example.com", id="same email"),
            pytest.param("customer.updated@example.cm", id="different email"),
        ],
    )
    async def test_valid_email(
        self, email: str, session: AsyncSession, customer: Customer
    ) -> None:
        customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email=email, name="John"),
        )
        await session.flush()

        assert customer.email == email
        assert customer.name == "John"

    async def test_valid_external_id(
        self, session: AsyncSession, customer: Customer
    ) -> None:
        customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(external_id="123", name="John"),
        )
        await session.flush()

        assert customer.external_id == "123"
        assert customer.name == "John"

    async def test_valid_same_external_id(
        self, session: AsyncSession, customer_external_id: Customer
    ) -> None:
        assert customer_external_id.external_id is not None
        customer = await customer_service.update(
            session,
            customer_external_id,
            CustomerUpdate(external_id=customer_external_id.external_id),
        )
        await session.flush()

        assert customer.external_id == customer_external_id.external_id

    async def test_explicit_null_email(self) -> None:
        with pytest.raises(ValidationError):
            CustomerUpdate.model_validate({"email": None})

    async def test_valid_billing_address(
        self, session: AsyncSession, customer: Customer
    ) -> None:
        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(
                billing_address=AddressInput(
                    line1="123 Main St",
                    city="San Francisco",
                    state="CA",
                    postal_code="94102",
                    country=CountryAlpha2Input("US"),
                )
            ),
        )
        await session.flush()
        await session.refresh(updated_customer)

        assert updated_customer.billing_address is not None
        assert updated_customer.billing_address.line1 == "123 Main St"
        assert updated_customer.billing_address.city == "San Francisco"
        assert updated_customer.billing_address.state == "US-CA"
        assert updated_customer.billing_address.postal_code == "94102"
        assert updated_customer.billing_address.country == "US"

    async def test_set_billing_name(
        self, session: AsyncSession, customer: Customer
    ) -> None:
        updated_customer = await customer_service.update(
            session, customer, CustomerUpdate(billing_name="Acme Inc.")
        )

        assert updated_customer.actual_billing_name == "Acme Inc."

    async def test_clear_billing_name(
        self, save_fixture: SaveFixture, session: AsyncSession, customer: Customer
    ) -> None:
        customer.billing_name = "Acme Inc."
        await save_fixture(customer)

        updated_customer = await customer_service.update(
            session, customer, CustomerUpdate.model_validate({"billing_name": None})
        )

        assert updated_customer.actual_billing_name is None
        assert updated_customer.billing_name == customer.name

    async def test_upgrade_type_individual_to_team(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Test that customer type can be upgraded from individual to team."""

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="individual@example.com",
        )
        # Ensure customer starts as individual
        customer.type = CustomerType.individual
        await save_fixture(customer)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(type=CustomerType.team),
        )
        await session.flush()

        assert updated_customer.type == CustomerType.team

    async def test_cannot_downgrade_type_team_to_individual(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Test that customer type cannot be downgraded from team to individual."""

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="team@example.com",
        )
        # Set customer as team
        customer.type = CustomerType.team
        await save_fixture(customer)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(type=CustomerType.individual),
            )

        assert "downgraded" in exc_info.value.errors()[0]["msg"].lower()

    async def test_explicit_null_type(self) -> None:
        with pytest.raises(ValidationError):
            CustomerUpdate.model_validate({"type": None})

    async def test_null_type_on_individual_ignored(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="individual-null@example.com",
        )

        with api_version_context(V2026_10):
            update = CustomerUpdate.model_validate({"type": None})
            updated_customer = await customer_service.update(session, customer, update)
        await session.flush()

        assert updated_customer.type == CustomerType.individual

    async def test_same_type_update_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Test that updating to the same type is allowed."""

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="same-type@example.com",
        )
        customer.type = CustomerType.team
        await save_fixture(customer)

        # Should not raise when updating to same type
        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(type=CustomerType.team),
        )
        await session.flush()

        assert updated_customer.type == CustomerType.team

    async def test_tax_id_without_billing_address(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        """Updating a customer with tax_id but no billing_address should fail."""
        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(tax_id="FR61954506077"),
            )
        assert exc_info.value.errors()[0]["loc"] == ("body", "billing_address")

    async def test_invalid_tax_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Updating a customer with an invalid tax_id should fail."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="invalid-taxid-update@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
        )
        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(tax_id="INVALID"),
            )
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "tax_id")
        assert errors[0]["input"] == "INVALID"

    async def test_valid_tax_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Updating a customer with a valid tax_id should validate and store it as a tuple."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="valid-taxid-update@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
        )
        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(tax_id="FR61954506077"),
        )
        await session.flush()

        assert updated_customer.tax_id is not None
        assert updated_customer.tax_id[0] == "FR61954506077"
        assert updated_customer.tax_id[1] == TaxIDFormat.eu_vat

    async def test_billing_address_change_revalidates_tax_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Changing billing_address should re-validate existing tax_id against new country."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="revalidate-taxid@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )
        # Changing country to US should fail because FR VAT is not valid in US
        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_service.update(
                session,
                customer,
                CustomerUpdate(
                    billing_address=AddressInput(country=CountryAlpha2Input("US"))
                ),
            )
        errors = exc_info.value.errors()
        assert errors[0]["loc"] == ("body", "tax_id")
        assert errors[0]["input"] == "FR61954506077"

    async def test_clear_tax_id_with_empty_string(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Sending tax_id="" (normalized to None) clears an existing tax_id."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="clear-taxid-empty@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )
        assert customer.tax_id is not None

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(tax_id=""),
        )
        await session.flush()

        assert updated_customer.tax_id is None

    async def test_clear_tax_id_with_explicit_none(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Explicitly sending tax_id=null clears an existing tax_id."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="clear-taxid-none@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )
        assert customer.tax_id is not None

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(tax_id=None),
        )
        await session.flush()

        assert updated_customer.tax_id is None

    async def test_update_name_does_not_revalidate_tax_id(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Updating an unrelated field must not re-validate an existing tax_id."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="no-revalidate@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )

        mock_validate = mocker.patch("polar.customer.service.validate_tax_id")
        mock_validate.return_value = ("FR61954506077", TaxIDFormat.eu_vat)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(name="New Name"),
        )
        await session.flush()

        assert not mock_validate.called
        assert updated_customer.name == "New Name"
        # tax_id is unchanged
        assert updated_customer.tax_id is not None
        assert updated_customer.tax_id[0] == "FR61954506077"

    async def test_update_tax_id_to_new_valid_value(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Replacing an existing tax_id with a new valid value validates and stores it."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="replace-taxid@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(tax_id="FR00300076965"),
        )
        await session.flush()

        assert updated_customer.tax_id is not None
        assert updated_customer.tax_id[0] == "FR00300076965"
        assert updated_customer.tax_id[1] == TaxIDFormat.eu_vat

    async def test_clear_tax_id_no_billing_address_required(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Clearing tax_id should NOT require a billing_address to be present."""
        # Customer has a tax_id and a billing_address.
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="clear-no-billing@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(tax_id=""),
        )
        await session.flush()

        assert updated_customer.tax_id is None
        # billing_address untouched
        assert updated_customer.billing_address is not None
        assert updated_customer.billing_address.country == CountryAlpha2("FR")

    async def test_billing_address_change_revalidates_tax_id_to_valid_country(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Changing billing_address to a country where the existing tax_id is still
        valid should succeed and keep the tax_id."""
        # Use a valid DE VAT number; re-supplying DE as billing address country
        # re-validates the existing tax_id successfully.
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="revalidate-valid@example.com",
            billing_address=Address(country=CountryAlpha2("DE")),
            tax_id=("DE114103379", TaxIDFormat.eu_vat),
        )

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(
                billing_address=AddressInput(country=CountryAlpha2Input("DE"))
            ),
        )
        await session.flush()

        # tax_id remains set and unchanged (re-validated against DE again)
        assert updated_customer.tax_id is not None
        assert updated_customer.tax_id[0] == "DE114103379"
        assert updated_customer.tax_id[1] == TaxIDFormat.eu_vat

    async def test_update_tax_id_omitted_keeps_existing(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        """Omitting tax_id from the update entirely keeps the existing value
        and does not trigger validation."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="omit-taxid@example.com",
            billing_address=Address(country=CountryAlpha2("FR")),
            tax_id=("FR61954506077", TaxIDFormat.eu_vat),
        )

        mock_validate = mocker.patch("polar.customer.service.validate_tax_id")
        mock_validate.return_value = ("FR61954506077", TaxIDFormat.eu_vat)

        # Update only email — tax_id and billing_address both omitted
        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="omit-taxid-new@example.com"),
        )
        await session.flush()

        assert not mock_validate.called
        assert updated_customer.tax_id is not None
        assert updated_customer.tax_id[0] == "FR61954506077"

    async def test_syncs_owner_member_email_for_individual_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Individual customer email change syncs the owner member's email via get_owner_by_customer_id."""

        customer = await create_customer(
            save_fixture, organization=organization, email="individual@example.com"
        )
        # Owner member email matches the customer's current email so the sanity check passes.
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="individual@example.com",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="individual-new@example.com"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "individual-new@example.com"
        # Owner member email must be normalized (strip + lowercase)
        assert member.email == "individual-new@example.com"

    async def test_no_owner_member_email_sync_for_team_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Team customer email change does NOT sync any member emails."""

        customer = await create_customer(
            save_fixture, organization=organization, email="team@example.com"
        )
        customer.type = CustomerType.team
        await save_fixture(customer)

        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="team@example.com",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="team-new@example.com"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "team-new@example.com"
        # Member email must NOT be synced for team customers
        assert member.email == "team@example.com"

    async def test_syncs_owner_member_email_on_email_change(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """When customer email changes, active members with the old email are synced."""

        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="old@example.com"
        )
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="old@example.com",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="new@example.com"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "new@example.com"
        assert member.email == "new@example.com"

    async def test_does_not_sync_member_email_when_member_email_differs(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Members with custom (non-customer) emails are NOT synced on customer email change."""

        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="customer@example.com"
        )
        # This member deliberately has a different email (e.g. a team member's personal email)
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="employee@example.com",
            role=MemberRole.member,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="customer-new@example.com"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "customer-new@example.com"
        # Employee member email should NOT be changed
        assert member.email == "employee@example.com"

    async def test_no_email_sync_when_email_unchanged(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """When the email does not change, no member sync occurs."""

        organization.feature_settings = {"member_model_enabled": True}
        await save_fixture(organization)

        customer = await create_customer(
            save_fixture, organization=organization, email="same@example.com"
        )
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="same@example.com",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        # Update name only – email stays the same
        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="same@example.com", name="New Name"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "same@example.com"
        assert updated_customer.name == "New Name"
        assert member.email == "same@example.com"

    async def test_syncs_owner_member_email_when_owner_has_drifted_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Drift between owner.email and customer.email must be repaired on
        every update, otherwise the portal sign-in flow creates a duplicate."""
        customer = await create_customer(
            save_fixture, organization=organization, email="foo.bar@example.com"
        )
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="foo?bar@example.com",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session,
            customer,
            CustomerUpdate(email="foo.baz@example.com"),
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.email == "foo.baz@example.com"
        assert member.email == "foo.baz@example.com"

    async def test_syncs_owner_member_name_for_individual_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture, organization=organization, name="Old Name"
        )
        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="customer@example.com",
            name="Old Name",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session, customer, CustomerUpdate(name="New Name")
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.name == "New Name"
        assert member.name == "New Name"

    async def test_no_owner_member_name_sync_for_team_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture, organization=organization, name="Acme Inc."
        )
        customer.type = CustomerType.team
        await save_fixture(customer)

        member = Member(
            customer_id=customer.id,
            organization_id=organization.id,
            email="customer@example.com",
            name="Jane Doe",
            role=MemberRole.owner,
        )
        await save_fixture(member)

        updated_customer = await customer_service.update(
            session, customer, CustomerUpdate(name="Acme Corp.")
        )
        await session.flush()
        await session.refresh(member)

        assert updated_customer.name == "Acme Corp."
        assert member.name == "Jane Doe"


@pytest.mark.anyio
class TestDelete:
    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="delete-me@example.com",
            external_id="external-id",
            user_metadata={"user_id": "ABC"},
        )
        assert customer.deleted_at is None
        soft_deleted = await customer_service.delete(session, customer)
        await session.flush()
        await session.refresh(soft_deleted)
        assert soft_deleted.deleted_at is not None
        assert soft_deleted.external_id is None
        assert soft_deleted.user_metadata["__external_id"] == "external-id"
        assert soft_deleted.user_metadata["user_id"] == "ABC"

    async def test_valid_recycled_email(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="delete-me@example.com",
            external_id="will-be-recycled",
            user_metadata={"user_id": "ABC"},
        )
        soft_deleted = await customer_service.delete(session, customer)
        assert soft_deleted.deleted_at
        assert soft_deleted.external_id is None
        await session.flush()

    async def test_delete_with_anonymize(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Delete with anonymize=True should anonymize and delete."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="delete-anon@example.com",
            name="Delete Anon User",
            user_metadata={"user_id": "ABC"},
        )
        deleted = await customer_service.delete(session, customer, anonymize=True)
        assert deleted.deleted_at is not None
        assert deleted.email is not None
        assert deleted.email.endswith("@anonymized.polar.sh")
        assert deleted.name is not None
        assert deleted.name != "Delete Anon User"
        assert len(deleted.name) == 64  # SHA-256 hex
        await session.flush()

        assert customer.email is not None
        try:
            recycled = await create_customer(
                save_fixture,
                organization=organization,
                email=customer.email,
                external_id="will-be-recycled",
                user_metadata={"user_id": "ABC"},
            )
        except IntegrityError:
            pytest.fail("Should not raise IntegrityError")

        assert recycled.id is not None
        assert recycled.id != customer.id
        assert recycled.deleted_at is None
        assert recycled.external_id == "will-be-recycled"

        assert recycled.email is not None
        with pytest.raises(IntegrityError):
            await create_customer(
                save_fixture,
                organization=organization,
                email=recycled.email,
                external_id=recycled.external_id,
                user_metadata=recycled.user_metadata,
            )

    async def test_delete_with_anonymize_recycled_external_id(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Delete with anonymize=True should free the external ID for reuse."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="delete-anon-external@example.com",
            external_id="will-be-recycled",
            user_metadata={"user_id": "ABC"},
        )

        deleted = await customer_service.delete(session, customer, anonymize=True)
        assert deleted.deleted_at is not None
        assert deleted.external_id is None
        # Anonymization and deletion each write metadata; neither clobbers the
        # other's key, nor the customer's own.
        assert deleted.saved_external_id == "will-be-recycled"
        assert "__anonymized_at" in deleted.user_metadata
        assert deleted.user_metadata["user_id"] == "ABC"
        await session.flush()

        try:
            recycled = await create_customer(
                save_fixture,
                organization=organization,
                email="recycled-anon@example.com",
                external_id="will-be-recycled",
            )
        except IntegrityError:
            pytest.fail("Should not raise IntegrityError")

        assert recycled.id != customer.id
        assert recycled.deleted_at is None
        assert recycled.external_id == "will-be-recycled"

    @pytest.mark.parametrize("anonymize", [False, True])
    async def test_delete_enqueues_deleted_webhook_and_event(
        self,
        anonymize: bool,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Both delete paths should notify integrators that the customer is gone."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="deleted-webhook@example.com",
            name="Deleted Webhook User",
        )
        enqueue_job_mock = mocker.patch("polar.customer.repository.enqueue_job")

        await customer_service.delete(session, customer, anonymize=anonymize)

        enqueue_job_mock.assert_any_call(
            "customer.webhook", WebhookEventType.customer_deleted, customer.id
        )
        enqueue_job_mock.assert_any_call(
            "customer.event", customer.id, SystemEvent.customer_deleted
        )

    async def test_delete_soft_deletes_members(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Deleting a customer should soft-delete its members."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="member-cleanup@example.com",
        )
        member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
        )

        assert member.deleted_at is None
        await customer_service.delete(session, customer)
        await session.flush()

        repository = MemberRepository.from_session(session)
        active_members = await repository.list_by_customer(customer.id)
        assert len(active_members) == 0

    async def test_delete_prevents_duplicate_members_on_recreate(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """
        Reproducer for the duplicate member bug:
        1. Create customer → member auto-created
        2. Delete customer → member should be deleted too
        3. Create new customer with same email → new member created
        4. Only ONE active member should exist for this email+org
        """
        customer1 = await create_customer(
            save_fixture,
            organization=organization,
            email="duplicate-test@example.com",
        )
        member1 = await create_member(
            save_fixture,
            customer=customer1,
            organization=organization,
            role=MemberRole.owner,
        )

        await customer_service.delete(session, customer1)
        await session.flush()

        customer2 = await create_customer(
            save_fixture,
            organization=organization,
            email="duplicate-test@example.com",
        )
        member2 = await create_member(
            save_fixture,
            customer=customer2,
            organization=organization,
            role=MemberRole.owner,
        )

        repository = MemberRepository.from_session(session)
        active_members = await repository.list_by_email_and_organization(
            "duplicate-test@example.com", organization.id
        )
        assert len(active_members) == 1
        assert active_members[0].id == member2.id
        assert active_members[0].customer_id == customer2.id

    async def test_delete_with_anonymize_soft_deletes_members(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Deleting with anonymize=True should also soft-delete members."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="anon-member@example.com",
            name="Anon Member User",
        )
        member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
        )

        assert member.deleted_at is None
        await customer_service.delete(session, customer, anonymize=True)
        await session.flush()

        repository = MemberRepository.from_session(session)
        active_members = await repository.list_by_customer(customer.id)
        assert len(active_members) == 0

    async def test_delete_with_anonymize_anonymizes_members(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        mocker: MockerFixture,
        organization: Organization,
    ) -> None:
        customer = await create_customer(
            save_fixture, organization=organization, email="owner@example.com"
        )
        active_member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
            name="Active Member",
        )
        deleted_member = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            email="deleted@example.com",
            name="Deleted Member",
        )
        deleted_member.deleted_at = utc_now()
        for member in (active_member, deleted_member):
            member._oauth_accounts = {"github:1": {"account_id": "1"}}
            await save_fixture(member)

        webhook_emails: list[str] = []

        async def send(
            session: AsyncSession,
            target: Organization,
            event: WebhookEventType,
            data: Member,
        ) -> None:
            webhook_emails.append(data.email)

        mocker.patch("polar.member.service.webhook_service.send", side_effect=send)

        await customer_service.delete(session, customer, anonymize=True)
        await session.flush()

        for member, name in (
            (active_member, "Active Member"),
            (deleted_member, "Deleted Member"),
        ):
            await session.refresh(member)
            assert member.deleted_at is not None
            assert member.email.endswith("@anonymized.polar.sh")
            assert member.name == anonymize_for_deletion(name, member.created_at)
            assert member.oauth_accounts == {}
        assert webhook_emails == [active_member.email]

    async def test_delete_with_multiple_members(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Deleting a customer should soft-delete all its members."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="multi-member@example.com",
        )
        member_owner = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.owner,
            email="multi-member@example.com",
        )
        member_regular = await create_member(
            save_fixture,
            customer=customer,
            organization=organization,
            role=MemberRole.member,
            email="team-member@example.com",
        )

        await customer_service.delete(session, customer)
        await session.flush()

        repository = MemberRepository.from_session(session)
        active_members = await repository.list_by_customer(customer.id)
        assert len(active_members) == 0


@pytest.mark.anyio
class TestAnonymize:
    async def test_individual_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Individual customers (no tax_id) should have their name hashed."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="individual@example.com",
            name="John Doe",
            user_metadata={"user_id": "ABC"},
        )

        anonymized = await customer_service.anonymize(session, customer)

        # Email should be hashed
        assert anonymized.email is not None
        assert anonymized.email.endswith("@anonymized.polar.sh")
        assert anonymized.email != "individual@example.com"
        assert anonymized.email_verified is False

        # Name should be hashed (64-char hex string from SHA-256)
        assert anonymized.name is not None
        assert len(anonymized.name) == 64
        assert anonymized.name != "John Doe"

        # Metadata should have anonymization timestamp
        assert "__anonymized_at" in anonymized.user_metadata
        # Original user metadata should be preserved
        assert anonymized.user_metadata["user_id"] == "ABC"

        # Anonymizing on its own does not delete the customer
        assert anonymized.deleted_at is None

    async def test_business_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Business customers (has tax_id) should have their name preserved."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="business@example.com",
            name="Acme Corp",
            tax_id=("DE123456789", TaxIDFormat.eu_vat),
        )

        anonymized = await customer_service.anonymize(session, customer)

        # Email should be hashed
        assert anonymized.email is not None
        assert anonymized.email.endswith("@anonymized.polar.sh")
        assert anonymized.email_verified is False

        # Name should be PRESERVED for businesses
        assert anonymized.name == "Acme Corp"

        # Tax ID should be PRESERVED for legal reasons
        assert anonymized.tax_id is not None
        assert anonymized.tax_id[0] == "DE123456789"

    async def test_idempotent(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Calling anonymize twice should succeed without changes."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="idempotent@example.com",
            name="Test User",
        )

        # First anonymize
        anonymized = await customer_service.anonymize(session, customer)
        first_email = anonymized.email
        first_name = anonymized.name

        # Second anonymize should be no-op
        anonymized_again = await customer_service.anonymize(session, anonymized)

        assert anonymized_again.email == first_email
        assert anonymized_again.name == first_name

    async def test_clears_billing_address(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Billing address should be cleared (invoices retain original)."""

        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="billing@example.com",
            billing_address=Address(
                line1="123 Main St",
                city="San Francisco",
                state="CA",
                postal_code="94102",
                country=CountryAlpha2("US"),
            ),
        )
        assert customer.billing_address is not None

        anonymized = await customer_service.anonymize(session, customer)

        assert anonymized.billing_address is None

    async def test_clears_oauth_accounts(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """OAuth accounts should be cleared."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="oauth@example.com",
        )
        # Manually set OAuth accounts
        customer._oauth_accounts = {
            "github:12345": {"access_token": "secret", "account_id": "12345"}
        }
        await save_fixture(customer)

        anonymized = await customer_service.anonymize(session, customer)

        assert anonymized._oauth_accounts == {}

    async def test_preserves_external_id(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """External ID should be preserved: only deletion frees it."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="external@example.com",
            external_id="ext-123",
        )

        anonymized = await customer_service.anonymize(session, customer)

        # External ID should be PRESERVED
        assert anonymized.external_id == "ext-123"

    async def test_hashes_billing_name(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Billing name should be hashed."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="billing-name@example.com",
            name="Personal Name",
        )
        # Set billing_name directly since create_customer doesn't support it
        customer._billing_name = "Business Billing Name"
        await save_fixture(customer)

        anonymized = await customer_service.anonymize(session, customer)

        # Billing name should be hashed (64-char hex string from SHA-256)
        assert anonymized._billing_name is not None
        assert len(anonymized._billing_name) == 64
        assert anonymized._billing_name != "Business Billing Name"

    async def test_already_deleted_customer(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        """Can anonymize already-deleted customers for GDPR compliance."""
        customer = await create_customer(
            save_fixture,
            organization=organization,
            email="deleted@example.com",
            name="Deleted User",
        )

        # Soft delete first
        await customer_service.delete(session, customer)
        assert customer.deleted_at is not None

        # Should still be able to anonymize
        anonymized = await customer_service.anonymize(session, customer)

        assert anonymized.email is not None
        assert anonymized.email.endswith("@anonymized.polar.sh")
        assert anonymized.deleted_at is not None


@pytest.mark.anyio
class TestWebhook:
    @pytest.mark.parametrize(
        "event_type",
        [
            WebhookEventType.customer_created,
            WebhookEventType.customer_updated,
            WebhookEventType.customer_deleted,
        ],
    )
    async def test_scalar_events(
        self,
        event_type: CustomerWebhookEventType,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        send_mock = mocker.patch("polar.webhook.service.webhook.send")

        await customer_service.webhook(session, redis, event_type, customer)

        assert send_mock.call_count == 2

    async def test_state_changed_event(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        customer: Customer,
    ) -> None:
        send_mock = mocker.patch("polar.webhook.service.webhook.send")

        await customer_service.webhook(
            session, redis, WebhookEventType.customer_state_changed, customer
        )

        assert send_mock.call_count == 1


@pytest.mark.anyio
class TestGetEmailRecipients:
    async def test_individual_customer(
        self,
        session: AsyncSession,
        customer: Customer,
    ) -> None:
        recipients = await customer_service.get_email_recipients(session, customer)
        assert recipients == [customer.email]

    async def test_team_customer_includes_billing_managers(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        team_customer = await create_customer(
            save_fixture,
            organization=organization,
            email="team@example.com",
        )
        team_customer.type = CustomerType.team
        await save_fixture(team_customer)

        await create_member(
            save_fixture,
            customer=team_customer,
            organization=organization,
            role=MemberRole.owner,
            email="owner@example.com",
        )
        await create_member(
            save_fixture,
            customer=team_customer,
            organization=organization,
            role=MemberRole.billing_manager,
            email="billing@example.com",
        )
        await create_member(
            save_fixture,
            customer=team_customer,
            organization=organization,
            role=MemberRole.member,
            email="readonly@example.com",
        )

        recipients = await customer_service.get_email_recipients(session, team_customer)
        assert "team@example.com" in recipients
        assert "owner@example.com" in recipients
        assert "billing@example.com" in recipients
        assert "readonly@example.com" not in recipients

    async def test_sandbox_filters_non_members(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.customer.service.settings.is_sandbox", return_value=True)

        # The customer's email doesn't match any user in the org -> filtered out.
        recipients = await customer_service.get_email_recipients(session, customer)
        assert recipients == []

    async def test_sandbox_allows_organization_members(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch("polar.customer.service.settings.is_sandbox", return_value=True)

        member_customer = await create_customer(
            save_fixture,
            organization=organization,
            email=user.email,
        )

        recipients = await customer_service.get_email_recipients(
            session, member_customer
        )
        assert recipients == [user.email]

    @pytest.mark.parametrize(
        ("member_email", "recipient", "allowed"),
        [
            ("member@example.com", "member+sandbox@example.com", True),
            ("first.last@googlemail.com", "firstlast+sandbox@gmail.com", True),
            ("firstlast@gmail.com", "first.last+sandbox@googlemail.com", True),
            ("first-last@proton.me", "first_last+sandbox@proton.me", True),
            ("first.last@example.com", "firstlast@example.com", False),
            ("firstlast@proton.me", "firstlast@pm.me", False),
        ],
    )
    async def test_sandbox_matches_recipient_mailbox(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        user: User,
        user_organization: UserOrganization,
        member_email: str,
        recipient: str,
        allowed: bool,
    ) -> None:
        mocker.patch("polar.customer.service.settings.is_sandbox", return_value=True)

        user.email = member_email
        await save_fixture(user)
        member_customer = await create_customer(
            save_fixture,
            organization=organization,
            email=recipient,
        )

        recipients = await customer_service.get_email_recipients(
            session, member_customer
        )
        assert recipients == ([recipient] if allowed else [])
