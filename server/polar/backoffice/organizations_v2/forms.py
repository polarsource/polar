from datetime import timedelta
from typing import Annotated

from fastapi import UploadFile
from pydantic import (
    AfterValidator,
    Field,
    StringConstraints,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)

from polar.backoffice import forms
from polar.enums import RateLimitGroup
from polar.kit.schemas import EmptyStrToNone, HttpUrlToStr, Int32
from polar.organization.schemas import NameInput, SlugInput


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
    customer_invoice_prefix: Annotated[
        str,
        StringConstraints(
            to_upper=True, min_length=3, pattern=r"^[a-zA-Z0-9\-]+[a-zA-Z0-9]$"
        ),
    ]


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


class UpdateOrganizationInternalNotesForm(forms.BaseForm):
    internal_notes: Annotated[
        str | None,
        forms.TextAreaField(rows=10),
        Field(
            None,
            title="Internal Notes",
            description="Internal notes about this organization (admin only)",
        ),
    ]


class OrganizationOrdersImportForm(forms.BaseForm):
    invoice_number_prefix: Annotated[
        str,
        StringConstraints(min_length=3, pattern=r"^[a-zA-Z0-9\-]+\-$"),
        Field(
            title="Invoice Number Prefix",
            description="Prefix to use for imported orders' invoice numbers",
            default="IMPORTED-",
        ),
    ]
    file: Annotated[
        UploadFile,
        forms.InputField(type="file"),
        Field(
            title="CSV File",
            description=(
                "CSV file containing orders to import. "
                "`email` and `product_name` columns are required."
            ),
        ),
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
