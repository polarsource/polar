from typing import Annotated, Literal, Self

from pydantic import MISSING, UUID4, AfterValidator, Discriminator, Field, TypeAdapter

from polar.customer.schemas.customer import CustomerBillingNameInput
from polar.kit.address import Address, AddressInput
from polar.kit.http import get_safe_return_url
from polar.kit.schemas import (
    ClassName,
    EmptyStrToNoneValidator,
    IDSchema,
    MergeJSONSchema,
    Schema,
    SetSchemaReference,
    TimestampedSchema,
)
from polar.kit.versioning import Omissible
from polar.models import Customer
from polar.models.customer import CustomerType
from polar.payment_method.schemas import (
    PaymentMethodCard,
    PaymentMethodGeneric,
    PaymentMethodKrCard,
)
from polar.tax.tax_id import TaxID


class CustomerPortalOAuthAccount(Schema):
    account_id: str
    account_username: str | None


class CustomerPortalCustomerSummary(IDSchema):
    type: CustomerType
    locale: str | None


class CustomerPortalCustomer(IDSchema, TimestampedSchema):
    email: str | None
    email_verified: bool
    name: str | None
    billing_name: str | None
    billing_address: Address | None
    tax_id: TaxID | None
    oauth_accounts: dict[str, CustomerPortalOAuthAccount]
    default_payment_method_id: UUID4 | None = None
    type: CustomerType | None = None
    locale: str | None = None

    @classmethod
    def for_non_billing_member(cls, customer: Customer) -> Self:
        return cls(
            id=customer.id,
            created_at=customer.created_at,
            modified_at=customer.modified_at,
            type=customer.type,
            locale=customer.locale,
            email=None,
            email_verified=False,
            name=None,
            billing_name=None,
            billing_address=None,
            tax_id=None,
            oauth_accounts={},
        )


class CustomerPortalEmbedPolicy(Schema):
    frame_ancestors: list[str] = Field(
        description="The `frame-ancestors` sources admitting the hosts allowed to embed."
    )
    embed_origin: str | None = Field(description="The requested embed origin.")


class CustomerPortalCustomerUpdate(Schema):
    billing_name: Omissible[CustomerBillingNameInput] = MISSING
    billing_address: Omissible[AddressInput] = MISSING
    tax_id: Annotated[Omissible[str | None], EmptyStrToNoneValidator] = MISSING
    default_payment_method_id: Omissible[UUID4] = MISSING


CustomerPaymentMethod = Annotated[
    PaymentMethodCard | PaymentMethodKrCard | PaymentMethodGeneric,
    SetSchemaReference("CustomerPaymentMethod"),
    MergeJSONSchema({"title": "CustomerPaymentMethod"}),
    ClassName("CustomerPaymentMethod"),
]

CustomerPaymentMethodTypeAdapter: TypeAdapter[CustomerPaymentMethod] = TypeAdapter(
    CustomerPaymentMethod
)


class CustomerPaymentMethodCreate(Schema):
    confirmation_token_id: str
    set_default: bool
    return_url: Annotated[str, AfterValidator(get_safe_return_url)]


class CustomerPaymentMethodCreateSucceededResponse(Schema):
    status: Literal["succeeded"]
    payment_method: CustomerPaymentMethod


class CustomerPaymentMethodCreateRequiresActionResponse(Schema):
    status: Literal["requires_action"]
    client_secret: str


CustomerPaymentMethodCreateResponse = Annotated[
    CustomerPaymentMethodCreateSucceededResponse
    | CustomerPaymentMethodCreateRequiresActionResponse,
    Discriminator("status"),
    SetSchemaReference("CustomerPaymentMethodCreateResponse"),
    MergeJSONSchema({"title": "CustomerPaymentMethodCreateResponse"}),
]


class CustomerPaymentMethodConfirm(Schema):
    setup_intent_id: str
    set_default: bool
