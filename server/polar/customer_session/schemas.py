from datetime import datetime
from typing import Annotated

from pydantic import UUID4, Field, HttpUrl
from pydantic.aliases import AliasChoices

from polar.customer.schemas.customer import CustomerResponse as Customer
from polar.kit.schemas import IDSchema, Schema, TimestampedSchema
from polar.kit.versioning import DescriptionSuffix, MutuallyExclusive
from polar.version import V2027_01


class CustomerSessionCreateBase(Schema):
    member_id: Annotated[
        UUID4 | None,
        DescriptionSuffix(
            "In this version, team customers also fall back to their owner. "
            "Don't pass `member_id` with `external_member_id`.",
            starting_from=V2027_01,
        ),
        Field(
            description=(
                "ID of the member to create a session for. "
                "When not provided and the organization has `member_model_enabled`, "
                "the owner member of the customer will be used for individual customers."
            ),
        ),
    ] = None
    external_member_id: Annotated[
        str | None,
        DescriptionSuffix(
            "Don't pass `external_member_id` with `member_id`. "
            "You can use this field with either `customer_id` or "
            "`external_customer_id`. The member must belong to that customer.",
            starting_from=V2027_01,
        ),
        Field(
            description=(
                "External ID of the member to create a session for. "
                "Alternative to `member_id`."
            ),
        ),
    ] = None
    return_url: Annotated[
        HttpUrl | None,
        Field(
            description=(
                "When set, a back button will be shown in the customer portal "
                "to return to this URL."
            ),
            examples=["https://example.com/account"],
        ),
    ] = None


class CustomerSessionCustomerIDCreate(CustomerSessionCreateBase):
    """
    Schema for creating a customer session using a customer ID.
    """

    customer_id: Annotated[
        UUID4,
        DescriptionSuffix(
            "Can't be combined with `external_customer_id`.",
            starting_from=V2027_01,
        ),
    ] = Field(description="ID of the customer to create a session for.")


class CustomerSessionCustomerExternalIDCreate(CustomerSessionCreateBase):
    """
    Schema for creating a customer session using an external customer ID.
    """

    external_customer_id: Annotated[
        str,
        DescriptionSuffix(
            "Can't be combined with `customer_id`.", starting_from=V2027_01
        ),
    ] = Field(
        description="External ID of the customer to create a session for.",
        validation_alias=AliasChoices("external_customer_id", "customer_external_id"),
    )


CustomerSessionCreate = (
    CustomerSessionCustomerIDCreate | CustomerSessionCustomerExternalIDCreate
)

CustomerSessionCreateV2027_01 = Annotated[
    CustomerSessionCreate,
    MutuallyExclusive(
        ("customer_id",),
        ("external_customer_id", "customer_external_id"),
        starting_from=V2027_01,
    ),
    MutuallyExclusive(("member_id",), ("external_member_id",), starting_from=V2027_01),
]


class CustomerSession(IDSchema, TimestampedSchema):
    """
    A customer session that can be used to authenticate as a customer.
    """

    token: str = Field(validation_alias="raw_token")
    expires_at: datetime
    return_url: str | None
    customer_portal_url: str
    customer_id: UUID4
    customer: Customer
