import pytest
from polar_currency import PresentmentCurrency
from pydantic import ValidationError
from pytest_mock import MockerFixture

from polar.config import settings
from polar.enums import SubscriptionProrationBehavior
from polar.models.organization import (
    OrganizationSubscriptionSettings,
    resolve_default_customer_email_settings,
)
from polar.organization import legacy_schemas
from polar.organization.schemas import (
    OrganizationCreate,
    OrganizationDetailsInput,
    OrganizationUpdate,
)


def test_reset_proration_behavior_accepted_in_schema() -> None:
    org = OrganizationCreate(
        name="Test Org",
        slug="test-org",
        email=None,
        website=None,
        details=None,
        country=None,
        subscription_settings=OrganizationSubscriptionSettings(
            allow_multiple_subscriptions=True,
            proration_behavior=SubscriptionProrationBehavior.reset,
            benefit_revocation_grace_period=1,
            prevent_trial_abuse=True,
            allow_customer_updates=True,
        ),
        default_presentment_currency=PresentmentCurrency.usd,
    )
    assert org.subscription_settings is not None
    assert (
        org.subscription_settings["proration_behavior"]
        == SubscriptionProrationBehavior.reset
    )


class TestNameEmoji:
    @pytest.mark.parametrize(
        "name",
        [
            "Acme 🚀",
            "🇸🇪 Acme",
            "Acme ❤️",
            "Acme ⭐",
            "Acme 1️⃣",
            "👩‍💻 Acme",
            "Acme \u203c",
            "Acme \u3297",
            "Acme \u25fe",
        ],
    )
    def test_rejected(self, name: str) -> None:
        with pytest.raises(ValidationError, match="Emojis are not allowed"):
            OrganizationCreate(name=name, slug="acme")
        with pytest.raises(ValidationError, match="Emojis are not allowed"):
            OrganizationUpdate(name=name)

    @pytest.mark.parametrize(
        "name",
        ["Acme 123 #*", "Acme™ ©®", "Café & Søn", "株式会社ポーラー", "شركة", "नमस्ते"],
    )
    def test_accepted(self, name: str) -> None:
        assert OrganizationCreate(name=name, slug="acme").name == name


class TestNameStyledLetters:
    @pytest.mark.parametrize(
        "name",
        [
            "𝔍acme",
            "𝓐𝓬𝓶𝓮",
            "𝗔𝗰𝗺𝗲",
            "𝙰𝚌𝚖𝚎",
            "Acme 𝟙𝟚𝟛",
            "Acme 🯱🯲🯳",
            "ℌello",
            "Acme ℝ",
            "Ⓐⓒⓜⓔ",
        ],
    )
    def test_rejected(self, name: str) -> None:
        with pytest.raises(ValidationError, match="Stylized letters are not allowed"):
            OrganizationCreate(name=name, slug="acme")
        with pytest.raises(ValidationError, match="Stylized letters are not allowed"):
            OrganizationUpdate(name=name)

    @pytest.mark.parametrize(
        "name",
        [
            "Łódź Straße",
            "Công ty Việt",
            "Ελληνικά",
            "Компания",
            "חברה",
            "شركة",
            "नमस्ते",
            "บริษัท",
            "주식회사",
            "株式会社ポーラー",
            "ＡＣＭＥ株式会社",
            "𠮷野家",
        ],
    )
    def test_accepted(self, name: str) -> None:
        assert OrganizationCreate(name=name, slug="acme").name == name


class TestBlockedWords:
    @pytest.mark.parametrize(
        "name",
        [
            "Porn Hub",
            "Sex Shop",
            "NSFW Art",
            "xxx studio",
            "SeX",
            "PORN",
        ],
    )
    def test_blocked_name_on_create(self, name: str) -> None:
        with pytest.raises(ValidationError, match="not allowed"):
            OrganizationCreate(name=name, slug="clean-slug")

    @pytest.mark.parametrize(
        "slug",
        [
            "porn-shop",
            "sex-shop",
            "nsfw-art",
            "xxx-studio",
        ],
    )
    def test_blocked_slug_on_create(self, slug: str) -> None:
        with pytest.raises(ValidationError, match="not allowed"):
            OrganizationCreate(name="Clean Name", slug=slug)

    @pytest.mark.parametrize(
        "name",
        [
            "Porn Hub",
            "Sex Shop",
            "NSFW Art",
        ],
    )
    def test_blocked_name_on_update(self, name: str) -> None:
        with pytest.raises(ValidationError, match="not allowed"):
            OrganizationUpdate(name=name)

    @pytest.mark.parametrize(
        "name",
        [
            "Essex County",
            "Middlesex Corp",
            "Sextant Navigation",
            "Acme Inc",
        ],
    )
    def test_allows_substring_matches(self, name: str) -> None:
        org = OrganizationCreate(name=name, slug="clean-slug")
        assert org.name == name

    def test_update_without_name_skips_validation(self) -> None:
        org = OrganizationUpdate()
        assert "name" not in org.model_dump()

    def test_update_rejects_null_name(self) -> None:
        with pytest.raises(ValidationError, match="name"):
            OrganizationUpdate.model_validate({"name": None})


class TestName:
    def test_strips_whitespace_on_create(self) -> None:
        org = OrganizationCreate(name="  Acme Inc  ", slug="acme")
        assert org.name == "Acme Inc"

    def test_strips_whitespace_on_update(self) -> None:
        update = OrganizationUpdate(name="\tAcme Inc\n")
        assert update.name == "Acme Inc"

    def test_rejects_name_too_short_after_strip(self) -> None:
        with pytest.raises(ValidationError):
            OrganizationCreate(name="  ab  ", slug="acme")


class TestSlugReservedKeywords:
    def test_email_from_local_rejected(self, mocker: MockerFixture) -> None:
        mocker.patch.object(settings, "EMAIL_FROM_LOCAL", "hello")
        with pytest.raises(ValidationError, match="reserved"):
            OrganizationCreate(name="Clean Name", slug="hello")


class TestSlugStatementDescriptorLetter:
    @pytest.mark.parametrize("slug", ["123", "123456789012345-abc"])
    def test_no_letter_in_statement_descriptor_rejected(self, slug: str) -> None:
        with pytest.raises(ValidationError, match="must contain a letter"):
            OrganizationCreate(name="Clean Name", slug=slug)


class TestSlugMaxLength:
    def test_slug_at_max_length_allowed(self) -> None:
        slug = "a" * 64
        org = OrganizationCreate(name="Clean Name", slug=slug)
        assert org.slug == slug

    def test_slug_too_long_rejected(self) -> None:
        slug = "a" * 65
        with pytest.raises(ValidationError, match="at most 64 characters"):
            OrganizationCreate(name="Clean Name", slug=slug)


class TestResolveCustomerEmailSettings:
    def test_new_email_inherits_a_disabled_subscription_cycle(self) -> None:
        """Organizations predating the key have it absent; they shouldn't get a
        new customer email switched on behind their back."""
        resolved = resolve_default_customer_email_settings(
            {"order_confirmation": False, "subscription_cycled": False}
        )

        assert resolved["payment_method_expiration_reminder"] is False

    def test_new_email_inherits_an_enabled_subscription_cycle(self) -> None:
        resolved = resolve_default_customer_email_settings(
            {"subscription_cycled": True}
        )

        assert resolved["payment_method_expiration_reminder"] is True

    def test_stored_value_wins_over_inheritance(self) -> None:
        resolved = resolve_default_customer_email_settings(
            {
                "subscription_cycled": False,
                "payment_method_expiration_reminder": True,
            }
        )

        assert resolved["payment_method_expiration_reminder"] is True

    def test_falls_back_to_enabled_when_nothing_is_stored(self) -> None:
        resolved = resolve_default_customer_email_settings({})

        assert resolved["payment_method_expiration_reminder"] is True

    def test_other_missing_keys_still_default_to_enabled(self) -> None:
        resolved = resolve_default_customer_email_settings(
            {"subscription_cycled": False}
        )

        assert resolved["order_confirmation"] is True


@pytest.mark.parametrize("schema", [OrganizationCreate, OrganizationUpdate])
def test_retired_onboarding_inputs_are_ignored(
    schema: type[OrganizationCreate | OrganizationUpdate],
) -> None:
    model = schema.model_validate(
        {
            "name": "Test Org",
            "slug": "test-org",
            "details": {
                "product_description": "Current description",
                "about": "Removed",
                "intended_use": "Removed",
                "customer_acquisition": ["Removed"],
                "future_annual_revenue": -1,
                "previous_annual_revenue": -1,
            },
        }
    )
    assert isinstance(model.details, OrganizationDetailsInput)
    assert model.details.model_dump() == {
        "product_description": "Current description",
        "selling_categories": [],
        "pricing_models": [],
        "switching": False,
        "switching_from": None,
    }


def test_legacy_onboarding_create_keeps_deprecated_fields() -> None:
    model = legacy_schemas.OrganizationCreate.model_validate(
        {
            "name": "Test Org",
            "slug": "test-org",
            "details": {
                "about": "Legacy description",
                "previous_annual_revenue": 1000,
            },
        }
    )
    assert model.details is not None
    assert model.details.about == "Legacy description"
    assert model.details.previous_annual_revenue == 1000
