import asyncio
import uuid
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, call

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import delete
from sqlalchemy import event as sqlalchemy_event

from polar.auth.models import AuthSubject
from polar.auth.scope import Scope
from polar.config import settings
from polar.custom_field.schemas import AttachedCustomFieldCreate
from polar.enums import SubscriptionRecurringInterval, TaxBehaviorOption
from polar.exceptions import PolarRequestValidationError
from polar.kit.currency import PresentmentCurrency
from polar.kit.db.postgres import create_async_engine, create_async_sessionmaker
from polar.kit.pagination import PaginationParams
from polar.kit.trial import TrialInterval
from polar.meter.aggregation import UniqueAggregation
from polar.meter.service import UNIQUE_AGGREGATION_DEPRECATED_MESSAGE
from polar.models import (
    Account,
    Benefit,
    Customer,
    CustomerMeter,
    File,
    Meter,
    Organization,
    Product,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.custom_field import CustomFieldType
from polar.models.discount import DiscountDuration, DiscountType
from polar.models.file import FileServiceTypes, ProductMediaFile
from polar.models.organization import OrganizationStatus
from polar.models.product_price import (
    ProductPriceAmountType,
    ProductPriceFixed,
    ProductPriceMeteredTiers,
)
from polar.organization_review.schemas import ReviewContext
from polar.postgres import AsyncSession
from polar.product.guard import (
    is_fixed_price,
    is_metered_price,
    is_metered_unit_price,
    is_seat_price,
    is_static_price,
    is_unit_price,
)
from polar.product.legacy_schemas import ProductUpdate as LegacyProductUpdate
from polar.product.schemas import (
    ExistingProductPrice,
    ProductCreate,
    ProductCreateOneTime,
    ProductCreateRecurring,
    ProductPriceCustomCreate,
    ProductPriceFixedCreate,
    ProductPriceMeteredTiersCreate,
    ProductPriceMeteredUnitCreate,
    ProductPriceSeatBasedCreate,
    ProductPriceUnitBasedCreate,
    ProductUpdate,
)
from polar.product.service import ProductNotDeletable
from polar.product.service import product as product_service
from polar.product.sorting import ProductSortProperty
from polar.product.tiers import Tiers, TiersInput, TierType
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import (
    SaveFixture,
    get_database_url,
    save_fixture_factory,
)
from tests.fixtures.random_objects import (
    METER_ID,
    create_account,
    create_benefit,
    create_checkout_link,
    create_custom_field,
    create_discount,
    create_meter,
    create_order,
    create_organization,
    create_product,
    create_product_price_metered_unit,
    create_subscription,
    create_trial_redemption,
    create_user,
    set_product_benefits,
)


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.product.service.enqueue_job")


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth
    async def test_user(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        products: list[Product],
        user: User,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
        )

        assert count == 0
        assert len(results) == 0

    @pytest.mark.auth
    async def test_user_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        products: list[Product],
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            pagination=PaginationParams(1, 10),
        )

        assert count == 2
        assert len(results) == 2

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        products: list[Product],
    ) -> None:
        # then
        session.expunge_all()

        results, count = await product_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == 2
        assert len(results) == 2

    @pytest.mark.auth
    async def test_filter_is_recurring(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        recurring_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )
        one_time_product = await create_product(
            save_fixture, organization=organization, recurring_interval=None
        )

        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[recurring_product.organization_id],
            is_recurring=True,
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert len(results) == 1
        assert results[0].id == recurring_product.id

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[recurring_product.organization_id],
            is_recurring=False,
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert len(results) == 1
        assert results[0].id == one_time_product.id

    @pytest.mark.auth
    async def test_filter_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        products: list[Product],
        product: Product,
        product_second: Product,
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[organization.id],
            pagination=PaginationParams(1, 10),
            sorting=[(ProductSortProperty.created_at, False)],
        )

        assert count == 2
        assert len(results) == 2
        assert results[0].id == product.id
        assert results[1].id == product_second.id

    @pytest.mark.auth
    async def test_filter_is_archived(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        archived_product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            is_archived=True,
        )

        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[archived_product.organization_id],
            is_archived=False,
            pagination=PaginationParams(1, 10),
        )
        assert count == 0
        assert len(results) == 0
        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[archived_product.organization_id],
            pagination=PaginationParams(1, 10),
        )
        assert count == 1
        assert len(results) == 1
        assert results[0].id == archived_product.id

    @pytest.mark.auth
    async def test_filter_benefit_id(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        products: list[Product],
        benefit_organization: Benefit,
        benefit_organization_second: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        for product in products[:2]:
            await set_product_benefits(
                save_fixture,
                product=product,
                benefits=[benefit_organization, benefit_organization_second],
            )

        # then
        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[organization.id],
            benefit_id=[benefit_organization.id],
            pagination=PaginationParams(1, 10),
            sorting=[(ProductSortProperty.created_at, False)],
        )

        assert count == 2
        assert len(results) == 2
        assert results[0].id == products[0].id
        assert results[1].id == products[1].id

    @pytest.mark.auth
    async def test_filter_meter_id(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        meter: Meter,
        product: Product,
        product_recurring_metered: Product,
        product_recurring_fixed_and_metered: Product,
        user_organization: UserOrganization,
    ) -> None:
        other_meter = await create_meter(
            save_fixture, id=uuid.uuid4(), organization=organization
        )
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[(other_meter, Decimal(100), None, "usd")],
        )

        session.expunge_all()

        results, count = await product_service.list(
            session,
            auth_subject,
            organization_id=[organization.id],
            meter_id=[meter.id],
            pagination=PaginationParams(1, 10),
            sorting=[(ProductSortProperty.created_at, False)],
        )

        assert count == 2
        assert {result.id for result in results} == {
            product_recurring_metered.id,
            product_recurring_fixed_and_metered.id,
        }


@pytest.mark.anyio
class TestGet:
    @pytest.mark.auth
    async def test_user(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
    ) -> None:
        # then
        session.expunge_all()

        retrieved_product = await product_service.get(session, auth_subject, product.id)
        assert retrieved_product is None

    @pytest.mark.auth
    async def test_user_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        user: User,
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        not_existing_product = await product_service.get(
            session, auth_subject, uuid.uuid4()
        )
        assert not_existing_product is None

        accessible_product = await product_service.get(
            session, auth_subject, product.id
        )
        assert accessible_product is not None
        assert accessible_product.id == product.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        product: Product,
    ) -> None:
        # then
        session.expunge_all()

        not_existing_product = await product_service.get(
            session, auth_subject, uuid.uuid4()
        )
        assert not_existing_product is None

        accessible_product = await product_service.get(
            session, auth_subject, product.id
        )
        assert accessible_product is not None
        assert accessible_product.id == product.id


@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_user_not_existing_organization(
        self, auth_subject: AuthSubject[User], session: AsyncSession
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=uuid.uuid4(),
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    async def test_user_not_writable_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    async def test_user_valid_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        product = await product_service.create(session, create_schema, auth_subject)
        assert product.organization_id == organization.id

        assert len(product.prices) == 1
        price = product.prices[0]
        assert is_static_price(price)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_existing_external_id(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="ext_1337",
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await product_service.create(
                session,
                ProductCreateOneTime(
                    name="Product",
                    external_id="ext_1337",
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=1000,
                            price_currency=PresentmentCurrency.usd,
                        )
                    ],
                ),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")

    @pytest.mark.auth
    async def test_active_organization_enqueues_review(
        self,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        assert organization.status == OrganizationStatus.ACTIVE

        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        await product_service.create(session, create_schema, auth_subject)

        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=organization.id,
            context=ReviewContext.PRODUCT_CHANGED,
        )

    @pytest.mark.auth
    async def test_non_active_organization_does_not_enqueue_review(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.set_status(OrganizationStatus.REVIEW)
        await save_fixture(organization)

        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        await product_service.create(session, create_schema, auth_subject)

        review_calls = [
            c
            for c in enqueue_job_mock.call_args_list
            if c.args and c.args[0] == "organization_review.run_agent"
        ]
        assert review_calls == []

    @pytest.mark.auth
    async def test_user_empty_description(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            description="",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        product = await product_service.create(session, create_schema, auth_subject)
        assert product.description is None

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_set_organization_id(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_valid(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
        )

        product = await product_service.create(session, create_schema, auth_subject)
        assert product.organization_id == organization.id

    @pytest.mark.auth
    async def test_not_existing_media(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
            medias=[uuid.uuid4()],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    async def test_multiple_not_existing_medias(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
            medias=[uuid.uuid4(), uuid.uuid4()],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    async def test_invalid_media_and_attached_custom_field(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
            medias=[uuid.uuid4()],
            attached_custom_fields=[
                AttachedCustomFieldCreate(
                    custom_field_id=uuid.uuid4(),
                    required=False,
                )
            ],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    @pytest.mark.parametrize(
        "file_kwargs",
        [
            {"service": FileServiceTypes.downloadable},
            {"is_enabled": False},
            {"is_uploaded": False},
        ],
    )
    async def test_invalid_media(
        self,
        file_kwargs: dict[str, Any],
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        file = File(
            **{
                "organization": organization,
                "name": "Product Cover",
                "path": "/product-cover.jpg",
                "mime_type": "image/jpeg",
                "size": 1024,
                "service": FileServiceTypes.product_media,
                "is_enabled": True,
                "is_uploaded": True,
                **file_kwargs,
            }
        )
        await save_fixture(file)

        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
            medias=[file.id],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.create(session, create_schema, auth_subject)

    @pytest.mark.auth
    async def test_valid_media(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        file = ProductMediaFile(
            organization=organization,
            name="Product Cover",
            path="/product-cover.jpg",
            mime_type="image/jpeg",
            size=1024,
            service=FileServiceTypes.product_media,
            is_enabled=True,
            is_uploaded=True,
        )
        await save_fixture(file)

        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=1000,
                    price_currency=PresentmentCurrency.usd,
                )
            ],
            medias=[file.id],
        )

        product = await product_service.create(session, create_schema, auth_subject)

        assert len(product.medias) == 1

    @pytest.mark.parametrize(
        "create_schema",
        [
            ProductCreateOneTime(
                name="One-time fixed",
                prices=[
                    ProductPriceFixedCreate(
                        amount_type=ProductPriceAmountType.fixed,
                        price_amount=1000,
                        price_currency=PresentmentCurrency.usd,
                    )
                ],
            ),
            ProductCreateOneTime(
                name="One-time custom",
                prices=[
                    ProductPriceCustomCreate(
                        amount_type=ProductPriceAmountType.custom,
                        minimum_amount=1000,
                        maximum_amount=2000,
                        preset_amount=1500,
                        price_currency=PresentmentCurrency.usd,
                    ),
                ],
            ),
            ProductCreateRecurring(
                name="Recurring metered unit",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(100),
                        meter_id=METER_ID,
                    )
                ],
            ),
        ],
    )
    @pytest.mark.auth
    async def test_valid_prices(
        self,
        create_schema: ProductCreate,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        create_schema.organization_id = organization.id
        product = await product_service.create(session, create_schema, auth_subject)
        assert product.organization_id == organization.id

        assert len(product.prices) == len(create_schema.prices)

    @pytest.mark.auth
    async def test_valid_tiered_metered_price(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        price_schema = _tiered_metered_price_create()

        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Recurring tiered metered",
                recurring_interval=SubscriptionRecurringInterval.month,
                organization_id=organization.id,
                prices=[price_schema],
            ),
            auth_subject,
        )

        price = product.prices[0]
        assert isinstance(price, ProductPriceMeteredTiers)
        assert price.tiers == price_schema.tiers.to_tiers()

    @pytest.mark.auth
    async def test_invalid_several_static_prices(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateOneTime(
                    name="Product",
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=1000,
                            price_currency=PresentmentCurrency.usd,
                        ),
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=2000,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_metered_not_existing_meter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=uuid.uuid4(),
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_metered_meter_from_different_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization_second)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )
        assert exc_info.value.errors()[0]["msg"] == "Meter does not exist."

    @pytest.mark.auth
    async def test_invalid_metered_unique_aggregation_meter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )
        assert (
            exc_info.value.errors()[0]["msg"] == UNIQUE_AGGREGATION_DEPRECATED_MESSAGE
        )

    @pytest.mark.auth
    async def test_invalid_metered_one_time_product(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateOneTime(
                    name="Product",
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_metered_duplicate_meters(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(200),
                            meter_id=meter.id,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_multiple_static_prices_same_currency(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """Test that multiple static prices in the same currency are not allowed"""
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateOneTime(
                    name="Product",
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=1000,
                            price_currency=PresentmentCurrency.usd,
                        ),
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=2000,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_different_price_sets_across_currencies(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        """Test that each currency must have the same set of prices"""
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=1000,
                            price_currency=PresentmentCurrency.usd,
                        ),
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=900,
                            price_currency=PresentmentCurrency.eur,
                        ),
                        # Missing metered price for EUR - should fail
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_missing_default_presentment_currency(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        """Test that the default presentment currency is included in the product prices"""
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=900,
                            price_currency=PresentmentCurrency.eur,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_valid_multi_currency_product(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        """Test that a product with multiple currencies is valid when each currency has the same price structure"""
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    # USD prices
                    ProductPriceFixedCreate(
                        amount_type=ProductPriceAmountType.fixed,
                        price_amount=1000,
                        price_currency=PresentmentCurrency.usd,
                    ),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(100),
                        meter_id=meter.id,
                    ),
                    # EUR prices (same structure as USD)
                    ProductPriceFixedCreate(
                        amount_type=ProductPriceAmountType.fixed,
                        price_amount=900,
                        price_currency=PresentmentCurrency.eur,
                    ),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.eur,
                        unit_amount=Decimal(90),
                        meter_id=meter.id,
                    ),
                    # GBP prices (same structure as USD and EUR)
                    ProductPriceFixedCreate(
                        amount_type=ProductPriceAmountType.fixed,
                        price_amount=800,
                        price_currency=PresentmentCurrency.gbp,
                    ),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.gbp,
                        unit_amount=Decimal(80),
                        meter_id=meter.id,
                    ),
                ],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert product.organization_id == organization.id
        assert len(product.prices) == 6  # 2 price types × 3 currencies

        # Verify each currency has both fixed and metered prices
        for currency in ["usd", "eur", "gbp"]:
            currency_prices = [
                p for p in product.prices if p.price_currency == currency
            ]
            assert len(currency_prices) == 2

            fixed_prices = [p for p in currency_prices if is_static_price(p)]
            metered_prices = [p for p in currency_prices if is_metered_price(p)]

            assert len(fixed_prices) == 1
            assert len(metered_prices) == 1

    @pytest.mark.auth
    async def test_seat_based_price(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = ProductCreateRecurring(
            name="Product",
            organization_id=organization.id,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[
                ProductPriceSeatBasedCreate(
                    amount_type=ProductPriceAmountType.seat_based,
                    price_currency=PresentmentCurrency.usd,
                    tiers=TiersInput.model_validate(
                        {
                            "type": TierType.volume,
                            "tiers": [{"bound": None, "unit_amount": "1000"}],
                        }
                    ),
                )
            ],
        )

        product = await product_service.create(session, create_schema, auth_subject)
        assert product.organization_id == organization.id
        assert len(product.prices) == 1

    @pytest.mark.auth
    async def test_invalid_inconsistent_tax_behavior_same_currency(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        """Test that prices for the same currency must have the same tax_behavior"""
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceFixedCreate(
                            amount_type=ProductPriceAmountType.fixed,
                            price_amount=1000,
                            price_currency=PresentmentCurrency.usd,
                            tax_behavior=TaxBehaviorOption.inclusive,
                        ),
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                            tax_behavior=TaxBehaviorOption.exclusive,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_valid_consistent_tax_behavior_same_currency(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        """Test that prices for the same currency with the same tax_behavior are valid"""
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    ProductPriceFixedCreate(
                        amount_type=ProductPriceAmountType.fixed,
                        price_amount=1000,
                        price_currency=PresentmentCurrency.usd,
                        tax_behavior=TaxBehaviorOption.inclusive,
                    ),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(100),
                        meter_id=meter.id,
                        tax_behavior=TaxBehaviorOption.inclusive,
                    ),
                ],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert product.organization_id == organization.id
        assert len(product.prices) == 2
        assert all(
            p.tax_behavior == TaxBehaviorOption.inclusive for p in product.prices
        )


def _fixed_price_create(
    *,
    amount: int = 99900,
    currency: PresentmentCurrency = PresentmentCurrency.usd,
    tax_behavior: TaxBehaviorOption | None = None,
) -> ProductPriceFixedCreate:
    return ProductPriceFixedCreate(
        amount_type=ProductPriceAmountType.fixed,
        price_amount=amount,
        price_currency=currency,
        tax_behavior=tax_behavior,
    )


def _tiered_metered_price_create() -> ProductPriceMeteredTiersCreate:
    return ProductPriceMeteredTiersCreate(
        amount_type=ProductPriceAmountType.metered_tiers,
        price_currency=PresentmentCurrency.usd,
        meter_id=METER_ID,
        tiers=TiersInput.model_validate(
            {
                "type": "graduated",
                "tiers": [
                    {"bound": 1000, "unit_amount": "0.5"},
                    {"bound": None, "unit_amount": "0.25"},
                ],
            }
        ),
    )


def _seat_price_create(
    *,
    price_per_seat: int = 2000,
    currency: PresentmentCurrency = PresentmentCurrency.usd,
    tax_behavior: TaxBehaviorOption | None = None,
) -> ProductPriceSeatBasedCreate:
    return ProductPriceSeatBasedCreate(
        amount_type=ProductPriceAmountType.seat_based,
        price_currency=currency,
        tax_behavior=tax_behavior,
        tiers=TiersInput.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": None, "unit_amount": str(price_per_seat)}],
            }
        ),
    )


def _unit_price_create(
    *,
    price_per_unit: int = 2900,
    minimum_units: int | None = None,
    currency: PresentmentCurrency = PresentmentCurrency.usd,
    tax_behavior: TaxBehaviorOption | None = None,
    unit_label: dict[str, dict[str, str]] | None = None,
) -> ProductPriceUnitBasedCreate:
    return ProductPriceUnitBasedCreate(
        amount_type=ProductPriceAmountType.unit_based,
        price_currency=currency,
        tax_behavior=tax_behavior,
        minimum_units=minimum_units,
        tiers=TiersInput.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": None, "unit_amount": str(price_per_unit)}],
            }
        ),
        unit_label=unit_label,
    )


@pytest.mark.anyio
class TestCreateUnitBasedPrice:
    @pytest.mark.auth
    async def test_valid(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    _unit_price_create(
                        minimum_units=5,
                        unit_label={"en": {"=1": "device", "other": "devices"}},
                    )
                ],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert len(product.prices) == 1
        price = product.prices[0]
        assert is_unit_price(price)
        assert price.tiers == Tiers.model_validate(
            {
                "type": TierType.volume,
                "tiers": [{"bound": None, "unit_amount": "2900"}],
            }
        )
        assert price.minimum_units == 5
        assert price.unit_label == {"en": {"=1": "device", "other": "devices"}}
        assert price.calculate_amount(3) == 8700

    @pytest.mark.auth
    async def test_one_time_product(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateOneTime(
                name="Product",
                prices=[_unit_price_create(minimum_units=5)],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert product.recurring_interval is None
        assert len(product.prices) == 1
        price = product.prices[0]
        assert is_unit_price(price)
        assert price.minimum_units == 5
        assert price.calculate_amount(5) == 14500

    @pytest.mark.auth
    async def test_two_unit_prices_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[_unit_price_create(), _unit_price_create()],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_seat_and_unit_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[_seat_price_create(), _unit_price_create()],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_custom_and_unit_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        ProductPriceCustomCreate(
                            amount_type=ProductPriceAmountType.custom,
                            price_currency=PresentmentCurrency.usd,
                        ),
                        _unit_price_create(),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_fixed_and_unit_and_metered_allowed(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    _fixed_price_create(),
                    _unit_price_create(),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(100),
                        meter_id=meter.id,
                    ),
                ],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert len(product.prices) == 3
        assert len([p for p in product.prices if is_unit_price(p)]) == 1


@pytest.mark.anyio
class TestCreateMeterCycling:
    @pytest.mark.auth
    async def test_without_meter_interval(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[_fixed_price_create()],
                organization_id=organization.id,
            ),
            auth_subject,
        )
        assert product.meter_interval is None

    @pytest.mark.auth
    async def test_with_meter_interval(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.year,
                recurring_interval_count=1,
                meter_interval=SubscriptionRecurringInterval.month,
                prices=[_fixed_price_create()],
                organization_id=organization.id,
            ),
            auth_subject,
        )
        assert product.meter_interval == SubscriptionRecurringInterval.month
        assert product.meter_interval_count == 1


@pytest.mark.anyio
class TestCreateFixedSeatComposition:
    """Validation for composing a fixed price with a seat-based price."""

    @pytest.mark.auth
    async def test_fixed_and_seat_allowed(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[_fixed_price_create(), _seat_price_create()],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert len(product.prices) == 2
        assert len([p for p in product.prices if is_fixed_price(p)]) == 1
        assert len([p for p in product.prices if is_seat_price(p)]) == 1

    @pytest.mark.auth
    async def test_fixed_and_seat_and_metered_allowed(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
        meter: Meter,
    ) -> None:
        product = await product_service.create(
            session,
            ProductCreateRecurring(
                name="Product",
                recurring_interval=SubscriptionRecurringInterval.month,
                prices=[
                    _fixed_price_create(),
                    _seat_price_create(),
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(100),
                        meter_id=meter.id,
                    ),
                ],
                organization_id=organization.id,
            ),
            auth_subject,
        )

        assert len(product.prices) == 3
        assert len([p for p in product.prices if is_fixed_price(p)]) == 1
        assert len([p for p in product.prices if is_seat_price(p)]) == 1
        assert len([p for p in product.prices if is_metered_price(p)]) == 1

    @pytest.mark.auth
    async def test_two_fixed_prices_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _fixed_price_create(amount=99900),
                        _fixed_price_create(amount=49900),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_two_seat_prices_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _seat_price_create(price_per_seat=2000),
                        _seat_price_create(price_per_seat=1500),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_seat_and_custom_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _seat_price_create(),
                        ProductPriceCustomCreate(
                            amount_type=ProductPriceAmountType.custom,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_fixed_and_custom_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _fixed_price_create(),
                        ProductPriceCustomCreate(
                            amount_type=ProductPriceAmountType.custom,
                            price_currency=PresentmentCurrency.usd,
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_cross_currency_structure_mismatch_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        """USD = fixed + seat, EUR = fixed only must be rejected."""
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _fixed_price_create(currency=PresentmentCurrency.usd),
                        _seat_price_create(currency=PresentmentCurrency.usd),
                        _fixed_price_create(
                            amount=89900, currency=PresentmentCurrency.eur
                        ),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )

    @pytest.mark.auth
    async def test_tax_behavior_mismatch_across_pair_rejected(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        with pytest.raises(PolarRequestValidationError):
            await product_service.create(
                session,
                ProductCreateRecurring(
                    name="Product",
                    recurring_interval=SubscriptionRecurringInterval.month,
                    prices=[
                        _fixed_price_create(tax_behavior=TaxBehaviorOption.inclusive),
                        _seat_price_create(tax_behavior=TaxBehaviorOption.exclusive),
                    ],
                    organization_id=organization.id,
                ),
                auth_subject,
            )


@pytest.mark.anyio
class TestUpdate:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_no_price(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(prices=[])
        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_name_change(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(name="Product Update")
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )
        assert updated_product.name == "Product Update"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_active_organization_enqueues_review(
        self,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        assert organization.status == OrganizationStatus.ACTIVE

        await product_service.update(
            session,
            product,
            ProductUpdate(name="Product Update"),
            auth_subject,
        )

        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=product.organization_id,
            context=ReviewContext.PRODUCT_CHANGED,
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_non_active_organization_does_not_enqueue_review(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.set_status(OrganizationStatus.REVIEW)
        await save_fixture(organization)

        await product_service.update(
            session,
            product,
            ProductUpdate(name="Product Update"),
            auth_subject,
        )

        review_calls = [
            c
            for c in enqueue_job_mock.call_args_list
            if c.args and c.args[0] == "organization_review.run_agent"
        ]
        assert review_calls == []

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_description_change(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(description="Description update")
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )
        assert updated_product.description == "Description update"

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_empty_description_update(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(description="")
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )
        assert updated_product.description == product.description

        assert len(updated_product.prices) == 1
        assert len(updated_product.all_prices) == 1

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_price_kept(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(
            prices=[
                ExistingProductPrice(id=product.prices[0].id),
            ]
        )
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert len(updated_product.prices) == 1
        assert updated_product.prices[0].id == product.prices[0].id

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_price_replaced(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(
            prices=[
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=12000,
                    price_currency=PresentmentCurrency.usd,
                ),
            ]
        )
        deleted_price = product.prices[0]
        assert is_static_price(deleted_price)

        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        await session.flush()

        assert len(updated_product.prices) == 1

        new_price = updated_product.prices[0]
        assert isinstance(new_price, ProductPriceFixed)
        assert new_price.price_amount == 12000

        assert len(updated_product.all_prices) == 2
        assert deleted_price in updated_product.all_prices

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_archive(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        product_second: Product,
        user_organization: UserOrganization,
    ) -> None:
        checkout_link_one_product = await create_checkout_link(
            save_fixture, products=[product]
        )
        checkout_link_two_products = await create_checkout_link(
            save_fixture, products=[product, product_second]
        )

        update_schema = ProductUpdate(is_archived=True)
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert updated_product.is_archived

        # Ensure we remove archived product from related checkout links
        await session.refresh(
            checkout_link_one_product, {"deleted_at", "checkout_link_products"}
        )
        assert checkout_link_one_product.deleted_at is not None
        assert checkout_link_one_product.checkout_link_products == []

        await session.refresh(
            checkout_link_two_products, {"deleted_at", "checkout_link_products"}
        )
        assert checkout_link_two_products.deleted_at is None
        assert len(checkout_link_two_products.checkout_link_products) == 1

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_unarchive(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.is_archived = True
        await save_fixture(product)

        update_schema = ProductUpdate(is_archived=False)
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert not updated_product.is_archived

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_not_existing_media(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(medias=[uuid.uuid4()])
        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    @pytest.mark.parametrize(
        "file_kwargs",
        [
            {"service": FileServiceTypes.downloadable},
            {"is_enabled": False},
            {"is_uploaded": False},
        ],
    )
    async def test_invalid_media(
        self,
        file_kwargs: dict[str, Any],
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        file = File(
            **{
                "organization": organization,
                "name": "Product Cover",
                "path": "/product-cover.jpg",
                "mime_type": "image/jpeg",
                "size": 1024,
                "service": FileServiceTypes.product_media,
                "is_enabled": True,
                "is_uploaded": True,
                **file_kwargs,
            }
        )
        await save_fixture(file)

        update_schema = ProductUpdate(medias=[file.id])
        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_media(
        self,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        file = ProductMediaFile(
            organization=organization,
            name="Product Cover",
            path="/product-cover.jpg",
            mime_type="image/jpeg",
            size=1024,
            service=FileServiceTypes.product_media,
            is_enabled=True,
            is_uploaded=True,
        )
        await save_fixture(file)

        update_schema = ProductUpdate(medias=[file.id])
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert len(updated_product.medias) == 1

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_change_recurring_interval_on_non_legacy_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = LegacyProductUpdate(
            recurring_interval=SubscriptionRecurringInterval.year
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_change_recurring_interval_count_on_non_legacy_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        assert product.recurring_interval_count == 1
        update_schema = LegacyProductUpdate(recurring_interval_count=3)

        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_unchanged_recurring_interval_count_on_non_legacy_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        assert product.recurring_interval_count == 1
        update_schema = LegacyProductUpdate(recurring_interval_count=1)

        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert updated_product.recurring_interval_count == 1

    def test_ignores_recurring_interval(self) -> None:
        update = ProductUpdate.model_validate({"recurring_interval": "year"})
        assert update.model_dump(exclude_unset=True) == {}

    def test_ignores_recurring_interval_count(self) -> None:
        update = ProductUpdate.model_validate({"recurring_interval_count": 3})
        assert update.model_dump(exclude_unset=True) == {}

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_omitted_recurring_interval_fields_on_non_legacy_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(name="Product Update")
        updated_product = await product_service.update(
            session,
            product,
            update_schema,
            auth_subject,
        )

        assert updated_product.name == "Product Update"
        assert updated_product.recurring_interval == SubscriptionRecurringInterval.month
        assert updated_product.recurring_interval_count == 1

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_omitted_recurring_interval_on_one_time_product(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
        user_organization: UserOrganization,
    ) -> None:
        assert product_one_time.recurring_interval is None
        assert product_one_time.recurring_interval_count is None
        update_schema = ProductUpdate()

        updated_product = await product_service.update(
            session,
            product_one_time,
            update_schema,
            auth_subject,
        )

        assert updated_product.recurring_interval is None
        assert updated_product.recurring_interval_count is None

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_several_static_prices(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(
            prices=[
                ExistingProductPrice(id=product.prices[0].id),
                ProductPriceFixedCreate(
                    amount_type=ProductPriceAmountType.fixed,
                    price_amount=2000,
                    price_currency=PresentmentCurrency.usd,
                ),
            ]
        )
        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_metered_not_existing_meter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(
            prices=[
                ProductPriceMeteredUnitCreate(
                    amount_type=ProductPriceAmountType.metered_unit,
                    price_currency=PresentmentCurrency.usd,
                    unit_amount=Decimal(100),
                    meter_id=uuid.uuid4(),
                ),
            ]
        )
        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth
    async def test_invalid_metered_unique_aggregation_meter(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await product_service.update(
                session,
                product,
                ProductUpdate(
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                    ]
                ),
                auth_subject,
            )
        assert (
            exc_info.value.errors()[0]["msg"] == UNIQUE_AGGREGATION_DEPRECATED_MESSAGE
        )

    @pytest.mark.auth
    async def test_valid_metered_unique_aggregation_meter_already_on_product(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(
            save_fixture,
            organization=organization,
            aggregation=UniqueAggregation(property="user_id"),
        )
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[],
        )
        existing_price = await create_product_price_metered_unit(
            save_fixture, product=product, meter=meter
        )
        await session.refresh(product, ["prices"])

        updated_product = await product_service.update(
            session,
            product,
            ProductUpdate(
                prices=[
                    ProductPriceMeteredUnitCreate(
                        amount_type=ProductPriceAmountType.metered_unit,
                        price_currency=PresentmentCurrency.usd,
                        unit_amount=Decimal(200),
                        meter_id=meter.id,
                    ),
                ]
            ),
            auth_subject,
        )

        assert existing_price.is_archived
        assert len(updated_product.prices) == 1
        updated_price = updated_product.prices[0]
        assert is_metered_unit_price(updated_price)
        assert updated_price.meter_id == meter.id

    @pytest.mark.auth
    async def test_invalid_metered_meter_from_different_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        product: Product,
        organization_second: Organization,
        user_organization: UserOrganization,
    ) -> None:
        meter = await create_meter(save_fixture, organization=organization_second)

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await product_service.update(
                session,
                product,
                ProductUpdate(
                    prices=[
                        ProductPriceMeteredUnitCreate(
                            amount_type=ProductPriceAmountType.metered_unit,
                            price_currency=PresentmentCurrency.usd,
                            unit_amount=Decimal(100),
                            meter_id=meter.id,
                        ),
                    ]
                ),
                auth_subject,
            )
        assert exc_info.value.errors()[0]["msg"] == "Meter does not exist."

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_invalid_trial_configuration_on_non_recurring(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_one_time: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(
            trial_interval=TrialInterval.month, trial_interval_count=1
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.update(
                session,
                product_one_time,
                update_schema,
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_unset_trial_configuration(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product_recurring_trial: Product,
        user_organization: UserOrganization,
    ) -> None:
        update_schema = ProductUpdate(trial_interval=None, trial_interval_count=None)

        product = await product_service.update(
            session,
            product_recurring_trial,
            update_schema,
            auth_subject,
        )

        assert product.trial_interval is None
        assert product.trial_interval_count is None

    @pytest.mark.auth
    async def test_same_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="ext_1337",
        )

        updated_product = await product_service.update(
            session,
            product,
            ProductUpdate(name="Renamed", external_id="ext_1337"),
            auth_subject,
        )

        assert updated_product.external_id == "ext_1337"

    @pytest.mark.auth
    async def test_external_id_cannot_be_changed(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=None,
            external_id="ext_1337",
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await product_service.update(
                session, product, ProductUpdate(external_id="ext_42"), auth_subject
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")

    async def test_concurrent_attached_custom_fields(
        self, worker_id: str, initialize_test_database: None
    ) -> None:
        engine = create_async_engine(
            dsn=get_database_url(worker_id),
            application_name=f"test_{worker_id}_product_custom_fields",
            pool_size=4,
            pool_recycle=settings.DATABASE_POOL_RECYCLE_SECONDS,
        )
        sessionmaker = create_async_sessionmaker(engine)
        organization_id: uuid.UUID | None = None
        account_id: uuid.UUID | None = None
        user_id: uuid.UUID | None = None

        try:
            async with sessionmaker() as setup_session:
                save_fixture = save_fixture_factory(setup_session)
                user = await create_user(save_fixture)
                account = await create_account(save_fixture, user)
                organization = await create_organization(save_fixture, account)
                field_a = await create_custom_field(
                    save_fixture,
                    type=CustomFieldType.text,
                    slug="field-a",
                    organization=organization,
                )
                field_b = await create_custom_field(
                    save_fixture,
                    type=CustomFieldType.text,
                    slug="field-b",
                    organization=organization,
                )
                product = await create_product(
                    save_fixture,
                    organization=organization,
                    recurring_interval=SubscriptionRecurringInterval.month,
                    attached_custom_fields=[(field_a, False)],
                )
                await setup_session.commit()
                organization_id = organization.id
                account_id = account.id
                user_id = user.id
                product_id = product.id
                field_a_id = field_a.id
                field_b_id = field_b.id

            auth_subject: AuthSubject[Organization] = AuthSubject(
                organization, set(Scope), None
            )
            barrier = asyncio.Barrier(2)

            async def replace(custom_field_id: uuid.UUID) -> None:
                async with sessionmaker() as session:
                    loaded = await product_service.get(
                        session, auth_subject, product_id
                    )
                    assert loaded is not None
                    await asyncio.wait_for(barrier.wait(), timeout=30)
                    await product_service.update(
                        session,
                        loaded,
                        ProductUpdate(
                            attached_custom_fields=[
                                AttachedCustomFieldCreate(
                                    custom_field_id=custom_field_id,
                                    required=False,
                                )
                            ]
                        ),
                        auth_subject,
                    )
                    await session.commit()

            await asyncio.gather(replace(field_a_id), replace(field_b_id))

            async with sessionmaker() as session:
                updated = await product_service.get(session, auth_subject, product_id)
                assert updated is not None
                assert [field.order for field in updated.attached_custom_fields] == [0]
                assert updated.attached_custom_fields[0].custom_field_id in {
                    field_a_id,
                    field_b_id,
                }
        finally:
            if organization_id is not None:
                async with sessionmaker() as cleanup_session:
                    await cleanup_session.execute(
                        delete(Organization).where(Organization.id == organization_id)
                    )
                    await cleanup_session.execute(
                        delete(Account).where(Account.id == account_id)
                    )
                    await cleanup_session.execute(
                        delete(User).where(User.id == user_id)
                    )
                    await cleanup_session.commit()
            await engine.dispose()

    async def test_concurrent_medias(
        self, worker_id: str, initialize_test_database: None
    ) -> None:
        engine = create_async_engine(
            dsn=get_database_url(worker_id),
            application_name=f"test_{worker_id}_product_medias",
            pool_size=4,
            pool_recycle=settings.DATABASE_POOL_RECYCLE_SECONDS,
        )
        sessionmaker = create_async_sessionmaker(engine)
        organization_id: uuid.UUID | None = None
        account_id: uuid.UUID | None = None
        user_id: uuid.UUID | None = None

        try:
            async with sessionmaker() as setup_session:
                save_fixture = save_fixture_factory(setup_session)
                user = await create_user(save_fixture)
                account = await create_account(save_fixture, user)
                organization = await create_organization(save_fixture, account)
                files = [
                    ProductMediaFile(
                        organization=organization,
                        name=f"Product Cover {i}",
                        path=f"/product-cover-{i}.jpg",
                        mime_type="image/jpeg",
                        size=1024,
                        service=FileServiceTypes.product_media,
                        is_enabled=True,
                        is_uploaded=True,
                    )
                    for i in range(3)
                ]
                for file in files:
                    await save_fixture(file)
                product = await create_product(
                    save_fixture,
                    organization=organization,
                    recurring_interval=SubscriptionRecurringInterval.month,
                )
                await setup_session.commit()
                organization_id = organization.id
                account_id = account.id
                user_id = user.id
                product_id = product.id
                file_a_id, file_b_id, file_c_id = (file.id for file in files)

            auth_subject: AuthSubject[Organization] = AuthSubject(
                organization, set(Scope), None
            )
            barrier = asyncio.Barrier(2)

            async def replace(medias: list[uuid.UUID]) -> None:
                async with sessionmaker() as session:
                    loaded = await product_service.get(
                        session, auth_subject, product_id
                    )
                    assert loaded is not None
                    await asyncio.wait_for(barrier.wait(), timeout=30)
                    await product_service.update(
                        session, loaded, ProductUpdate(medias=medias), auth_subject
                    )
                    await session.commit()

            await asyncio.gather(
                replace([file_a_id, file_b_id]), replace([file_c_id, file_a_id])
            )

            async with sessionmaker() as session:
                updated = await product_service.get(session, auth_subject, product_id)
                assert updated is not None
                assert [media.order for media in updated.product_medias] == [0, 1]
                assert [media.file_id for media in updated.product_medias] in (
                    [file_a_id, file_b_id],
                    [file_c_id, file_a_id],
                )
        finally:
            if organization_id is not None:
                async with sessionmaker() as cleanup_session:
                    await cleanup_session.execute(
                        delete(Organization).where(Organization.id == organization_id)
                    )
                    await cleanup_session.execute(
                        delete(Account).where(Account.id == account_id)
                    )
                    await cleanup_session.execute(
                        delete(User).where(User.id == user_id)
                    )
                    await cleanup_session.commit()
            await engine.dispose()


@pytest.mark.anyio
class TestUpdateBenefits:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_not_existing_benefit(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        product = await set_product_benefits(
            save_fixture, product=product, benefits=benefits
        )
        assert len(product.product_benefits) == len(benefits)

        with pytest.raises(PolarRequestValidationError):
            await product_service.update_benefits(
                session,
                product,
                [uuid.uuid4()],
                auth_subject,
            )

        assert len(product.product_benefits) == len(benefits)

    @pytest.mark.auth(AuthSubjectFixture(subject="user"))
    async def test_benefit_from_another_organization(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user: User,
        user_organization: UserOrganization,
        organization_second: Organization,
        product: Product,
    ) -> None:
        benefit_other_organization = await create_benefit(
            save_fixture, organization=organization_second
        )
        await save_fixture(
            UserOrganization(user=user, organization=organization_second)
        )

        with pytest.raises(PolarRequestValidationError) as exc_info:
            await product_service.update_benefits(
                session,
                product,
                [benefit_other_organization.id],
                auth_subject,
            )
        assert "same organization" in exc_info.value.errors()[0]["msg"]

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_added_benefits(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        await set_product_benefits(save_fixture, product=product, benefits=[])

        (
            product,
            added,
            deleted,
        ) = await product_service.update_benefits(
            session,
            product,
            [benefit.id for benefit in benefits],
            auth_subject,
        )
        await session.flush()

        assert len(product.product_benefits) == len(benefits)
        for i, product_benefit in enumerate(product.product_benefits):
            assert product_benefit.order == i
            assert benefits[i].id == product_benefit.benefit_id

        assert len(added) == len(benefits)
        assert len(deleted) == 0

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "subscription.subscription.update_product_benefits_grants",
                    product.id,
                ),
                call("order.update_product_benefits_grants", product.id),
                call(
                    "customer_seat.update_product_benefits_grants",
                    product.id,
                ),
            ]
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_order(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        await set_product_benefits(save_fixture, product=product, benefits=[])

        (
            product,
            added,
            deleted,
        ) = await product_service.update_benefits(
            session,
            product,
            [benefit.id for benefit in benefits[::-1]],
            auth_subject,
        )
        await session.flush()

        assert len(product.product_benefits) == len(benefits)
        for i, product_benefit in enumerate(product.product_benefits):
            assert product_benefit.order == i
            assert benefits[-i - 1].id == product_benefit.benefit_id

        assert len(added) == len(benefits)
        assert len(deleted) == 0

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "subscription.subscription.update_product_benefits_grants",
                    product.id,
                ),
                call("order.update_product_benefits_grants", product.id),
                call(
                    "customer_seat.update_product_benefits_grants",
                    product.id,
                ),
            ]
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_deleted(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )

        (
            product,
            added,
            deleted,
        ) = await product_service.update_benefits(session, product, [], auth_subject)
        await session.flush()

        assert len(product.product_benefits) == 0
        assert len(added) == 0
        assert len(deleted) == len(benefits)

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "subscription.subscription.update_product_benefits_grants",
                    product.id,
                ),
                call("order.update_product_benefits_grants", product.id),
                call(
                    "customer_seat.update_product_benefits_grants",
                    product.id,
                ),
            ]
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_reordering(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        benefits: list[Benefit],
    ) -> None:
        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=benefits,
        )

        (
            product,
            added,
            deleted,
        ) = await product_service.update_benefits(
            session,
            product,
            [benefit.id for benefit in benefits[::-1]],
            auth_subject,
        )

        assert len(product.product_benefits) == len(benefits)
        for i, product_benefit in enumerate(product.product_benefits):
            assert product_benefit.order == i
            assert benefits[-i - 1].id == product_benefit.benefit_id

        assert len(added) == 0
        assert len(deleted) == 0

        # Reordering the same set of benefits should not trigger grants update
        enqueue_job_mock.assert_not_called()

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_changed_benefits_enqueue_review(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        product: Product,
        organization: Organization,
        benefits: list[Benefit],
    ) -> None:
        assert organization.status == OrganizationStatus.ACTIVE
        await set_product_benefits(save_fixture, product=product, benefits=[])

        await product_service.update_benefits(
            session,
            product,
            [benefit.id for benefit in benefits],
            auth_subject,
        )

        enqueue_job_mock.assert_any_call(
            "organization_review.run_agent",
            organization_id=product.organization_id,
            context=ReviewContext.PRODUCT_CHANGED,
        )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_add_not_selectable(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
    ) -> None:
        not_selectable_benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            is_tax_applicable=True,
            organization=organization,
            selectable=False,
            properties={"note": None},
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.update_benefits(
                session,
                product,
                [not_selectable_benefit.id],
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_remove_not_selectable(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
    ) -> None:
        not_selectable_benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            is_tax_applicable=True,
            organization=organization,
            selectable=False,
            properties={"note": None},
        )

        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=[not_selectable_benefit],
        )

        with pytest.raises(PolarRequestValidationError):
            await product_service.update_benefits(
                session,
                product,
                [],
                auth_subject,
            )

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_add_with_existing_not_selectable(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        enqueue_job_mock: AsyncMock,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
        organization: Organization,
        product: Product,
    ) -> None:
        not_selectable_benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            is_tax_applicable=True,
            organization=organization,
            selectable=False,
            properties={"note": None},
        )
        selectable_benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            is_tax_applicable=True,
            organization=organization,
            description="SELECTABLE",
        )
        product = await set_product_benefits(
            save_fixture,
            product=product,
            benefits=[not_selectable_benefit],
        )

        (
            _,
            added,
            deleted,
        ) = await product_service.update_benefits(
            session,
            product,
            [not_selectable_benefit.id, selectable_benefit.id],
            auth_subject,
        )
        assert len(added) == 1
        assert selectable_benefit.id in [a.id for a in added]
        assert len(deleted) == 0

        enqueue_job_mock.assert_has_calls(
            [
                call(
                    "subscription.subscription.update_product_benefits_grants",
                    product.id,
                ),
                call("order.update_product_benefits_grants", product.id),
                call(
                    "customer_seat.update_product_benefits_grants",
                    product.id,
                ),
            ]
        )


@pytest.mark.anyio
class TestDelete:
    @pytest.mark.auth
    async def test_not_deletable_with_order(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_order(save_fixture, customer=customer, product=product)
        product = await self._reload(session, auth_subject, product)

        assert not product.is_deletable
        with pytest.raises(ProductNotDeletable):
            await product_service.delete(session, product, auth_subject)

        assert product.deleted_at is None

    @pytest.mark.auth
    async def test_not_deletable_with_subscription(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_subscription(save_fixture, product=product, customer=customer)
        product = await self._reload(session, auth_subject, product)

        assert not product.is_deletable
        with pytest.raises(ProductNotDeletable):
            await product_service.delete(session, product, auth_subject)

    @pytest.mark.auth
    async def test_not_deletable_with_trial_redemption(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        customer: Customer,
        user_organization: UserOrganization,
    ) -> None:
        await create_trial_redemption(
            save_fixture,
            customer=customer,
            customer_email="customer@example.com",
            product=product,
        )
        product = await self._reload(session, auth_subject, product)

        assert not product.is_deletable
        with pytest.raises(ProductNotDeletable):
            await product_service.delete(session, product, auth_subject)

    @pytest.mark.auth
    async def test_not_deletable_with_discount(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        organization: Organization,
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        await create_discount(
            save_fixture,
            type=DiscountType.fixed,
            amounts={"usd": 1000},
            duration=DiscountDuration.once,
            organization=organization,
            products=[product],
        )
        product = await self._reload(session, auth_subject, product)

        assert not product.is_deletable
        with pytest.raises(ProductNotDeletable):
            await product_service.delete(session, product, auth_subject)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        checkout_link = await create_checkout_link(save_fixture, products=[product])
        product = await self._reload(session, auth_subject, product)

        assert product.is_deletable
        deleted_product = await product_service.delete(session, product, auth_subject)

        assert deleted_product.deleted_at is not None
        assert deleted_product.is_archived

        await session.flush()
        await session.refresh(checkout_link, {"deleted_at"})
        assert checkout_link.deleted_at is not None

        assert await product_service.get(session, auth_subject, product.id) is None

    @pytest.mark.auth
    async def test_valid_archived(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        product: Product,
        user_organization: UserOrganization,
    ) -> None:
        product.is_archived = True
        await save_fixture(product)
        product = await self._reload(session, auth_subject, product)

        deleted_product = await product_service.delete(session, product, auth_subject)

        assert deleted_product.deleted_at is not None

    async def _reload(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        product: Product,
    ) -> Product:
        await session.refresh(product, {"is_deletable"})
        reloaded_product = await product_service.get(session, auth_subject, product.id)
        assert reloaded_product is not None
        return reloaded_product


@pytest.mark.anyio
class TestProductProperties:
    async def test_has_seat_based_price(
        self,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        product_with_seats = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            prices=[("seat", 1000, "usd")],
        )

        product_without_seats = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
        )

        assert product_with_seats.has_seat_based_price is True
        assert product_without_seats.has_seat_based_price is False


@pytest.fixture
async def ai_credits(
    save_fixture: SaveFixture, organization: Organization
) -> tuple[Meter, Meter]:
    return (
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="ai_credits",
            is_current=False,
        ),
        await create_meter(
            save_fixture,
            organization=organization,
            id=uuid.uuid4(),
            external_id="ai_credits",
        ),
    )


@pytest.mark.anyio
class TestResolveMeterVersions:
    @pytest.mark.parametrize("meter_changed", [False, True])
    async def test_customer_on_previous_meter_version(
        self,
        meter_changed: bool,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        ai_credits: tuple[Meter, Meter],
    ) -> None:
        previous, current = ai_credits
        top_up_v1, top_up_v2 = [
            await create_product(
                save_fixture,
                organization=organization,
                recurring_interval=None,
                external_id="top_up",
                is_current=is_current,
                is_archived=not is_current,
            )
            for is_current in (False, True)
        ]
        for top_up, meter in (
            (top_up_v1, previous),
            (top_up_v2, current if meter_changed else previous),
        ):
            credits = await create_benefit(
                save_fixture,
                organization=organization,
                type=BenefitType.meter_credit,
                properties={"meter_id": str(meter.id), "units": 100, "rollover": False},
            )
            await set_product_benefits(save_fixture, product=top_up, benefits=[credits])
        await save_fixture(CustomerMeter(customer=customer, meter=previous))

        resolved = await product_service.resolve_meter_versions(
            session, top_up_v2, customer.id
        )

        assert resolved == (top_up_v1 if meter_changed else top_up_v2)

    async def test_no_compatible_version(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        ai_credits: tuple[Meter, Meter],
    ) -> None:
        previous, current = ai_credits
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            prices=[(1000, "usd"), (current, Decimal(100), None, "usd")],
        )
        await save_fixture(CustomerMeter(customer=customer, meter=previous))

        assert (
            await product_service.resolve_meter_versions(session, product, customer.id)
            is None
        )

    async def test_current_product_takes_one_query(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        ai_credits: tuple[Meter, Meter],
    ) -> None:
        _, current = ai_credits
        product = await create_product(
            save_fixture,
            organization=organization,
            recurring_interval=SubscriptionRecurringInterval.month,
            external_id="pro",
            prices=[(1000, "usd"), (current, Decimal(100), None, "usd")],
        )
        await save_fixture(CustomerMeter(customer=customer, meter=current))
        queries = 0

        def count_query(*args: Any) -> None:
            nonlocal queries
            queries += 1

        bind = session.sync_session.bind
        assert bind is not None
        sqlalchemy_event.listen(bind, "before_cursor_execute", count_query)
        try:
            resolved = await product_service.resolve_meter_versions(
                session, product, customer.id
            )
        finally:
            sqlalchemy_event.remove(bind, "before_cursor_execute", count_query)

        assert (resolved, queries) == (product, 1)
