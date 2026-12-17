from collections.abc import Sequence

import pytest

from polar.checkout.confirm_validation import (
    is_ready_for_payment,
    required_confirm_fields,
    validate_confirm,
)
from polar.checkout.schemas import CheckoutConfirmStripe
from polar.exceptions import ValidationError
from polar.kit.address import Address
from polar.kit.utils import utc_now
from polar.models import Customer, Organization, Product
from polar.models.organization import OrganizationStatus
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_checkout

FULL_ADDRESS = {
    "line1": "123 Market St",
    "city": "San Francisco",
    "postal_code": "94105",
    "state": "US-CA",
    "country": "US",
}


def confirm(**fields: object) -> CheckoutConfirmStripe:
    return CheckoutConfirmStripe.model_validate(fields)


def error_locs(errors: Sequence[ValidationError]) -> set[tuple[str | int, ...]]:
    return {tuple(error["loc"]) for error in errors}


@pytest.mark.anyio
class TestValidateConfirm:
    async def test_complete_paid_checkout_is_valid(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product_one_time])
        checkout.customer_email = "buyer@example.com"
        checkout.customer_billing_address = Address.model_validate(FULL_ADDRESS)

        assert validate_confirm(checkout, confirm(confirmation_token_id="ctoken")) == []

    async def test_collects_every_error_at_once(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product_one_time])
        assert checkout.product_price is not None
        checkout.product_price.is_archived = True

        errors = validate_confirm(checkout, confirm())

        assert error_locs(errors) == {
            ("body", "product_price_id"),
            ("body", "customer_email"),
            ("body", "customer_billing_address"),
            ("body", "customer_billing_address", "country"),
            ("body", "confirmation_token_id"),
        }

    async def test_fields_given_in_the_request_count_as_present(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product_one_time])
        checkout.customer_billing_address = Address.model_validate(FULL_ADDRESS)

        errors = validate_confirm(
            checkout,
            confirm(customer_email="buyer@example.com", confirmation_token_id="ctoken"),
        )

        assert errors == []

    async def test_full_billing_address_required(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_one_time], require_billing_address=True
        )
        checkout.customer_email = "buyer@example.com"
        checkout.customer_billing_address = Address.model_validate({"country": "FR"})

        errors = validate_confirm(checkout, confirm(confirmation_token_id="ctoken"))

        assert ("body", "customer_billing_address") in error_locs(errors)
        assert any(
            error["msg"] == "Full billing address is required." for error in errors
        )


@pytest.mark.anyio
class TestRequiredConfirmFields:
    async def test_free_checkout_only_needs_email(
        self, save_fixture: SaveFixture, product_one_time_free_price: Product
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price]
        )

        assert required_confirm_fields(checkout) == {("customer_email",)}

    async def test_identified_customer_needs_no_email(
        self,
        save_fixture: SaveFixture,
        product_one_time_free_price: Product,
        customer: Customer,
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price], customer=customer
        )

        assert required_confirm_fields(checkout) == set()

    async def test_business_customer_needs_billing_name(
        self, save_fixture: SaveFixture, product_one_time_free_price: Product
    ) -> None:
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price]
        )
        checkout.is_business_customer = True

        assert ("customer_billing_name",) in required_confirm_fields(checkout)


@pytest.mark.anyio
class TestIsReadyForPayment:
    async def test_active_organization(
        self, save_fixture: SaveFixture, product_one_time: Product
    ) -> None:
        checkout = await create_checkout(save_fixture, products=[product_one_time])

        assert is_ready_for_payment(checkout)

    async def test_denied_organization_blocks_even_free_checkouts(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product_one_time_free_price: Product,
    ) -> None:
        organization.set_status(OrganizationStatus.DENIED)
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price]
        )

        assert not is_ready_for_payment(checkout)

    async def test_blocked_organization_allows_free_one_time(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product_one_time_free_price: Product,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        checkout = await create_checkout(
            save_fixture, products=[product_one_time_free_price]
        )

        assert is_ready_for_payment(checkout)

    async def test_blocked_organization_rejects_paid_checkout(
        self,
        save_fixture: SaveFixture,
        organization: Organization,
        product_one_time: Product,
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        checkout = await create_checkout(save_fixture, products=[product_one_time])

        assert not is_ready_for_payment(checkout)

    async def test_blocked_organization_rejects_trial_with_future_charges(
        self, save_fixture: SaveFixture, organization: Organization, product: Product
    ) -> None:
        organization.set_status(OrganizationStatus.BLOCKED)
        checkout = await create_checkout(save_fixture, products=[product])
        checkout.trial_end = utc_now()

        assert not checkout.is_payment_required
        assert not is_ready_for_payment(checkout)
