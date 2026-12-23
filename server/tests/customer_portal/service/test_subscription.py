import uuid
from datetime import UTC, datetime

import pytest
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.customer_portal.schemas.subscription import (
    CustomerSubscriptionChangeProduct,
    CustomerSubscriptionChangeUnits,
    CustomerSubscriptionPause,
    CustomerSubscriptionResume,
    CustomerSubscriptionUpdateClear,
    CustomerSubscriptionUpdateProduct,
    CustomerSubscriptionUpdateSeats,
    CustomerSubscriptionUpdateUnits,
)
from polar.customer_portal.service.subscription import (
    PauseResumeNotAllowed,
    PaymentMethodRequired,
    UpdateSubscriptionPlanNotAllowed,
    UpdateSubscriptionSeatsNotAllowed,
    UpdateSubscriptionUnitsNotAllowed,
)
from polar.customer_portal.service.subscription import (
    customer_subscription as customer_subscription_service,
)
from polar.enums import SubscriptionProrationBehavior, SubscriptionRecurringInterval
from polar.exceptions import PolarRequestValidationError
from polar.kit.pagination import PaginationParams
from polar.kit.trial import TrialInterval
from polar.kit.utils import utc_now
from polar.models import (
    Catalog,
    CatalogMigration,
    Customer,
    Organization,
    Product,
    ProductPriceFixed,
    Subscription,
)
from polar.models.catalog import CatalogStatus
from polar.models.payment_method import SHARED_PAYMENT_TOKEN_TYPE
from polar.models.subscription import CustomerCancellationReason, SubscriptionStatus
from polar.notifications.notification import NotificationType
from polar.postgres import AsyncSession
from polar.subscription.service import (
    AlreadyCanceledSubscription,
    NotASeatBasedSubscription,
)
from polar.subscription.update import generate_subscription_update
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    create_active_subscription,
    create_checkout_trial,
    create_payment_method,
    create_product,
    create_product_unit_based,
    create_subscription,
    create_subscription_with_seats,
    create_subscription_with_units,
    create_trialing_subscription,
)


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_valid(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        customer_second: Customer,
        product: Product,
        product_second: Product,
    ) -> None:
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )
        await create_active_subscription(
            save_fixture,
            product=product_second,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )
        await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer_second,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        results, count = await customer_subscription_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
        )

        assert len(results) == 2
        assert count == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_filters_by_product_name(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        from polar.enums import SubscriptionRecurringInterval

        product_match = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Premium Subscription",
        )
        product_no_match = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Basic Plan",
        )
        await create_active_subscription(
            save_fixture,
            product=product_match,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )
        await create_active_subscription(
            save_fixture,
            product=product_no_match,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        results, count = await customer_subscription_service.list(
            session, auth_subject, query="Premium", pagination=PaginationParams(1, 10)
        )

        assert count == 1
        assert results[0].product.name == "Premium Subscription"

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_escapes_percent_character(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Test that % in query is treated as literal, not wildcard."""
        from polar.enums import SubscriptionRecurringInterval

        product_with_percent = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="50% Off Subscription",
        )
        product_without_percent = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Half Price Subscription",
        )
        await create_active_subscription(
            save_fixture,
            product=product_with_percent,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )
        await create_active_subscription(
            save_fixture,
            product=product_without_percent,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        results, count = await customer_subscription_service.list(
            session, auth_subject, query="50%", pagination=PaginationParams(1, 10)
        )

        assert count == 1
        assert results[0].product.name == "50% Off Subscription"

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_query_escapes_underscore_character(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        """Test that _ in query is treated as literal, not single-char wildcard."""
        from polar.enums import SubscriptionRecurringInterval

        product_with_underscore = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="Pro_Plan",
        )
        product_without_underscore = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            name="ProXPlan",
        )
        await create_active_subscription(
            save_fixture,
            product=product_with_underscore,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )
        await create_active_subscription(
            save_fixture,
            product=product_without_underscore,
            customer=customer,
            started_at=datetime(2023, 1, 1, tzinfo=UTC),
            ended_at=datetime(2023, 6, 15, tzinfo=UTC),
        )

        results, count = await customer_subscription_service.list(
            session, auth_subject, query="Pro_Plan", pagination=PaginationParams(1, 10)
        )

        assert count == 1
        assert results[0].product.name == "Pro_Plan"


@pytest.mark.anyio
class TestUpdate:
    async def test_not_existing_product(
        self, session: AsyncSession, subscription: Subscription
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(product_id=uuid.uuid4()),
            )

    async def test_not_recurring_product(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        subscription: Subscription,
    ) -> None:
        product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )
        with pytest.raises(PolarRequestValidationError):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(product_id=product.id),
            )

    async def test_extraneous_tier(
        self,
        session: AsyncSession,
        subscription: Subscription,
        product_organization_second: Product,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(
                    product_id=product_organization_second.id
                ),
            )

    async def test_update_not_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        subscription: Subscription,
        product_second: Product,
        organization: Organization,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                "update_seats": False,
                "update_plan": False,
            },
        }
        await save_fixture(organization)

        with pytest.raises(UpdateSubscriptionPlanNotAllowed):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(product_id=product_second.id),
            )

        with pytest.raises(UpdateSubscriptionSeatsNotAllowed):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateSeats(seats=100),
            )

    async def test_preview_change_not_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        subscription: Subscription,
        product_second: Product,
        organization: Organization,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {"update_seats": False, "update_plan": False},
        }
        await save_fixture(organization)

        with pytest.raises(UpdateSubscriptionPlanNotAllowed):
            await customer_subscription_service.preview_change(
                session,
                subscription,
                change=CustomerSubscriptionChangeProduct(product_id=product_second.id),
            )

    async def test_paid_product_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_free_price: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product_recurring_free_price, customer=customer
        )

        with pytest.raises(PaymentMethodRequired):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(product_id=product_second.id),
            )

        assert subscription.product == product_recurring_free_price

    async def test_email_matched_trial_cannot_change_to_paid_plan_with_default(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        product_second: Product,
        customer: Customer,
    ) -> None:
        customer.default_payment_method = await create_payment_method(
            save_fixture, customer
        )
        await save_fixture(customer)
        subscription = await create_checkout_trial(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(PaymentMethodRequired):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateProduct(product_id=product_second.id),
            )

    @pytest.mark.parametrize(
        ("trial_payment_setup_required", "trial_interval_count", "allowed"),
        [
            pytest.param(False, 1, True, id="trial continues without card"),
            pytest.param(True, 1, False, id="trial continues with card required"),
            pytest.param(False, None, False, id="target product has no trial"),
        ],
    )
    async def test_trialing_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
        trial_payment_setup_required: bool,
        trial_interval_count: int | None,
        allowed: bool,
    ) -> None:
        subscription = await create_trialing_subscription(
            save_fixture, product=product, customer=customer
        )
        new_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            trial_interval=(
                TrialInterval.month if trial_interval_count is not None else None
            ),
            trial_interval_count=trial_interval_count,
            trial_payment_setup_required=trial_payment_setup_required,
        )
        updates = CustomerSubscriptionUpdateProduct(product_id=new_product.id)

        if allowed:
            updated_subscription = await customer_subscription_service.update(
                session, subscription, updates=updates
            )
            assert updated_subscription.product == new_product
            assert updated_subscription.status == SubscriptionStatus.trialing
        else:
            with pytest.raises(PaymentMethodRequired):
                await customer_subscription_service.update(
                    session, subscription, updates=updates
                )

    async def test_free_product_without_payment_method(
        self,
        session: AsyncSession,
        subscription: Subscription,
        product_recurring_free_price: Product,
    ) -> None:
        updated_subscription = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionUpdateProduct(
                product_id=product_recurring_free_price.id
            ),
        )

        assert updated_subscription.product == product_recurring_free_price

    @pytest.mark.keep_session_state
    async def test_valid(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        customer: Customer,
        product: Product,
        product_second: Product,
    ) -> None:
        await create_payment_method(save_fixture, customer)
        new_price = product_second.prices[0]
        updated_subscription = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionUpdateProduct(product_id=product_second.id),
        )

        assert isinstance(new_price, ProductPriceFixed)
        assert updated_subscription.product == product_second
        assert updated_subscription.prices == product_second.prices
        assert updated_subscription.amount == new_price.price_amount
        assert (
            updated_subscription.recurring_interval == product_second.recurring_interval
        )


@pytest.mark.anyio
class TestUpdateUnits:
    async def test_update_not_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture, organization=organization
        )
        subscription = await create_subscription_with_units(
            save_fixture, product=product, customer=customer, units=3
        )

        with pytest.raises(UpdateSubscriptionUnitsNotAllowed):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateUnits(units=5),
            )

    async def test_preview_change_not_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        product = await create_product_unit_based(
            save_fixture, organization=organization
        )
        subscription = await create_subscription_with_units(
            save_fixture, product=product, customer=customer, units=3
        )

        with pytest.raises(UpdateSubscriptionUnitsNotAllowed):
            await customer_subscription_service.preview_change(
                session,
                subscription,
                change=CustomerSubscriptionChangeUnits(units=5),
            )

    @pytest.mark.keep_session_state
    async def test_update_allowed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "update_units": True,
            },
        }
        await save_fixture(organization)
        product = await create_product_unit_based(
            save_fixture, organization=organization, price_per_unit=2900
        )
        subscription = await create_subscription_with_units(
            save_fixture, product=product, customer=customer, units=3
        )
        await create_payment_method(save_fixture, customer)

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionUpdateUnits(units=5),
        )

        assert updated.units == 5
        assert updated.amount == 5 * 2900

    async def test_increase_without_payment_method(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "update_units": True,
            },
        }
        await save_fixture(organization)
        product = await create_product_unit_based(
            save_fixture, organization=organization, price_per_unit=2900
        )
        subscription = await create_subscription_with_units(
            save_fixture, product=product, customer=customer, units=3
        )

        with pytest.raises(PaymentMethodRequired):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateUnits(units=5),
            )

        assert subscription.units == 3

    @pytest.mark.keep_session_state
    async def test_decrease_without_payment_method(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "update_units": True,
            },
        }
        await save_fixture(organization)
        product = await create_product_unit_based(
            save_fixture, organization=organization, price_per_unit=2900
        )
        subscription = await create_subscription_with_units(
            save_fixture, product=product, customer=customer, units=3
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionUpdateUnits(units=2),
        )

        assert updated.units == 2


@pytest.mark.anyio
class TestUpdateSeats:
    async def test_validates_before_payment_method(
        self,
        session: AsyncSession,
        subscription: Subscription,
    ) -> None:
        with pytest.raises(NotASeatBasedSubscription):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateSeats(seats=10),
            )

    async def test_increase_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_seat_based: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_recurring_seat_based, customer=customer
        )

        with pytest.raises(PaymentMethodRequired):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateSeats(seats=10),
            )

        assert subscription.seats == 5

    @pytest.mark.keep_session_state
    async def test_increase_with_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product_recurring_seat_based: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription_with_seats(
            save_fixture, product=product_recurring_seat_based, customer=customer
        )
        await create_payment_method(save_fixture, customer)

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionUpdateSeats(seats=10),
        )

        assert updated.seats == 10


@pytest.mark.anyio
class TestCancel:
    @pytest.mark.auth
    async def test_already_canceled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.canceled,
        )

        with pytest.raises(AlreadyCanceledSubscription):
            await customer_subscription_service.cancel(session, subscription)

    @pytest.mark.auth
    async def test_cancel_at_period_end(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        subscription: Subscription,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )
        subscription.cancel_at_period_end = True
        await save_fixture(subscription)

        with pytest.raises(AlreadyCanceledSubscription):
            await customer_subscription_service.cancel(session, subscription)

    @pytest.mark.auth
    async def test_valid(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        send_to_org_members_mock = mocker.patch(
            "polar.subscription.service.notifications_service.send_to_org_members"
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        updated_subscription = await customer_subscription_service.cancel(
            session,
            subscription,
            reason=CustomerCancellationReason.too_complex,
            comment="So many settings",
        )

        assert updated_subscription.id == subscription.id
        assert updated_subscription.status == SubscriptionStatus.active
        assert updated_subscription.ended_at is None
        assert updated_subscription.cancel_at_period_end
        assert updated_subscription.ends_at == updated_subscription.current_period_end
        assert [
            call.kwargs["notif"].type
            for call in send_to_org_members_mock.call_args_list
        ] == [NotificationType.maintainer_subscription_cancellation]


@pytest.mark.anyio
class TestClearPendingUpdate:
    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_clear_pending_product_update(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
        product_second: Product,
    ) -> None:

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=product_second,
        )
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        updates = CustomerSubscriptionUpdateClear(pending_update=None)
        updated = await customer_subscription_service.update(
            session, subscription, updates=updates
        )
        await save_fixture(updated)

        assert updated.pending_update is None

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_clear_pending_catalog_migration(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        customer: Customer,
    ) -> None:
        previous_version = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            is_current=False,
        )
        current_version = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
        )
        subscription = await create_active_subscription(
            save_fixture,
            product=previous_version,
            customer=customer,
        )
        catalog = Catalog(
            organization=organization,
            version_hash="b" * 64,
            status=CatalogStatus.live,
            published_at=utc_now(),
        )
        await save_fixture(catalog)
        migration = CatalogMigration(organization=organization, catalog=catalog)
        await save_fixture(migration)
        subscription_update, _ = generate_subscription_update(
            subscription,
            SubscriptionProrationBehavior.next_period,
            product=current_version,
        )
        subscription_update.catalog_migration_id = migration.id
        await save_fixture(subscription_update)
        subscription.pending_update = subscription_update
        await save_fixture(subscription)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionUpdateClear(pending_update=None),
            )

        assert exc_info.value.errors()[0]["loc"] == ("body", "pending_update")
        assert subscription.pending_update is subscription_update

    @pytest.mark.auth(AuthSubjectFixture(subject="customer"))
    async def test_clear_pending_update_no_pending(
        self,
        auth_subject: AuthSubject[Customer],
        session: AsyncSession,
        save_fixture: SaveFixture,
        customer: Customer,
        product: Product,
    ) -> None:

        subscription = await create_active_subscription(
            save_fixture,
            product=product,
            customer=customer,
        )

        updates = CustomerSubscriptionUpdateClear(pending_update=None)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await customer_subscription_service.update(
                session, subscription, updates=updates
            )

        errors = exc_info.value.errors()
        assert len(errors) == 1
        assert errors[0]["type"] == "value_error"
        assert errors[0]["loc"] == ("body", "pending_update")
        assert "no pending update" in errors[0]["msg"]


@pytest.mark.anyio
class TestUpdatePause:
    async def test_pause_not_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        with pytest.raises(PauseResumeNotAllowed):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionPause(pause_at_period_end=True),
            )

    async def test_pause_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        await save_fixture(organization)
        subscription = await create_active_subscription(
            save_fixture, product=product, customer=customer
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionPause(pause_at_period_end=True),
        )

        assert updated.pause_at_period_end is True

    async def test_resume_not_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        customer: Customer,
    ) -> None:
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        with pytest.raises(PauseResumeNotAllowed):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionResume(resume=True),
            )

    async def test_resume_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        with pytest.raises(PaymentMethodRequired):
            await customer_subscription_service.update(
                session,
                subscription,
                updates=CustomerSubscriptionResume(resume=True),
            )

    async def test_resume_free_subscription_without_payment_method(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product_recurring_free_price: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product_recurring_free_price,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionResume(resume=True),
        )

        assert updated.status == SubscriptionStatus.active

    async def test_resume_without_payment_method_renewals_disabled(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        organization.capabilities = {
            **organization.capabilities,
            "subscription_renewals": False,
        }
        await save_fixture(organization)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionResume(resume=True),
        )

        assert updated.status == SubscriptionStatus.paused

    async def test_resume_allowed(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        await save_fixture(organization)
        await create_payment_method(save_fixture, customer)
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            status=SubscriptionStatus.paused,
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionResume(resume=True),
        )

        assert updated.status == SubscriptionStatus.active

    async def test_resume_with_shared_payment_token(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        product: Product,
        customer: Customer,
    ) -> None:
        organization.customer_portal_settings = {
            **organization.customer_portal_settings,
            "subscription": {
                **organization.customer_portal_settings["subscription"],
                "pause": True,
            },
        }
        await save_fixture(organization)
        payment_method = await create_payment_method(
            save_fixture,
            customer,
            processor_id="spt_123",
            type=SHARED_PAYMENT_TOKEN_TYPE,
        )
        subscription = await create_subscription(
            save_fixture,
            product=product,
            customer=customer,
            payment_method=payment_method,
            status=SubscriptionStatus.paused,
        )

        updated = await customer_subscription_service.update(
            session,
            subscription,
            updates=CustomerSubscriptionResume(resume=True),
        )

        assert updated.status == SubscriptionStatus.active
