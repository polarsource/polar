from datetime import timedelta
from typing import Annotated

from annotated_types import Ge
from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    StringConstraints,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)

from polar.backoffice import forms
from polar.enums import RateLimitGroup
from polar.kit.schemas import EmptyStrToNone, HttpUrlToStr, Int32, empty_str_to_none
from polar.organization.schemas import CustomerInvoicePrefix, NameInput, SlugInput


class UpdateAccountSettingsForm(forms.BaseForm):
    """Form for editing account settings including payout_transaction_delay."""

    payout_transaction_delay: Annotated[timedelta, forms.InputField(type="text")] = (
        Field(
            title="Payout Transaction Delay",
            description=(
                "Expected format is ISO8601 duration format "
                "(e.g., 'P3D' for 3 days, or 'PT12H' for 12 hours)."
            ),
        )
    )


def _skip_unchanged_slug(
    value: str, handler: ValidatorFunctionWrapHandler, info: ValidationInfo
) -> str:
    if info.context and value == info.context.get("current_slug"):
        return value
    return handler(value)


class UpdateOrganizationBasicForm(forms.BaseForm):
    """Form for editing basic organization settings (name, slug, invoice prefix)."""

    name: NameInput
    slug: Annotated[SlugInput, WrapValidator(_skip_unchanged_slug)]
    customer_invoice_prefix: CustomerInvoicePrefix


_ORGANIZATIONS_RATE_LIMIT_GROUPS: tuple[RateLimitGroup, ...] = (
    RateLimitGroup.restricted,
    RateLimitGroup.default,
    RateLimitGroup.elevated,
)


def _validate_backoffice_rate_limit_group(value: RateLimitGroup) -> RateLimitGroup:
    if value not in _ORGANIZATIONS_RATE_LIMIT_GROUPS:
        raise ValueError(f"{value.value} cannot be set from the backoffice")
    return value


class UpdateRateLimitGroupForm(forms.BaseForm):
    rate_limit_group: Annotated[
        RateLimitGroup,
        forms.SelectField(
            options=[(g.value, g.name) for g in _ORGANIZATIONS_RATE_LIMIT_GROUPS]
        ),
        AfterValidator(_validate_backoffice_rate_limit_group),
        Field(title="Rate Limit Group"),
    ]


class UpdateCatalogLimitsForm(forms.BaseForm):
    products_limit: Annotated[
        Int32,
        forms.InputField(type="number", min=0),
        Field(ge=0, title="Products Limit"),
    ]
    benefits_limit: Annotated[
        Int32,
        forms.InputField(type="number", min=0),
        Field(ge=0, title="Benefits Limit"),
    ]


class UpdateDisputeSettingsForm(forms.BaseForm):
    alert_refund_up_to_amount: Annotated[
        Annotated[Int32, Ge(0)] | None,
        BeforeValidator(empty_str_to_none),
        forms.InputField(type="number", min=0, placeholder="10000"),
        Field(
            title="Alert refund limit in CENTS (USD)",
            description="ChargebackStop alerts up to this amount are refunded. "
            "Leave empty to use the global limit.",
        ),
    ] = None


class UpdateOrganizationDetailsDataForm(forms.BaseForm):
    about: Annotated[
        EmptyStrToNone,
        forms.TextAreaField(rows=4),
        Field(
            None,
            title="About",
            description="Brief information about you and your business",
        ),
    ]
    product_description: Annotated[
        EmptyStrToNone,
        forms.TextAreaField(rows=4),
        Field(
            None,
            title="Product Description",
            description="Description of digital products being sold",
        ),
    ]
    intended_use: Annotated[
        EmptyStrToNone,
        forms.TextAreaField(rows=3),
        Field(
            None,
            title="Intended Use",
            description="How the organization will integrate and use Polar",
        ),
    ]


class UpdateOrganizationDetailsForm(forms.BaseForm):
    email: Annotated[
        str | None,
        forms.InputField(type="email", placeholder="contact@example.com"),
        Field(
            None,
            title="Email",
            description="Support or contact email for the organization",
        ),
    ]
    website: Annotated[
        HttpUrlToStr | None,
        forms.InputField(type="url", placeholder="https://example.com"),
        Field(
            None,
            title="Website",
            description="Official website of the organization",
        ),
    ]
    details: Annotated[UpdateOrganizationDetailsDataForm, Field(title="Details")]


class AddOrganizationInternalNoteForm(forms.BaseForm):
    note: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=5000),
        forms.TextAreaField(rows=5),
        Field(title="Note"),
    ]


class AddPaymentMethodDomainForm(forms.BaseForm):
    domain_name: Annotated[
        str,
        StringConstraints(
            min_length=1,
            max_length=253,
            pattern=r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$",
        ),
        forms.InputField(type="text", placeholder="example.com"),
        Field(
            title="Domain Name",
            description="Domain to add to Apple Pay / Google Pay allowlist (e.g., example.com)",
        ),
    ]
