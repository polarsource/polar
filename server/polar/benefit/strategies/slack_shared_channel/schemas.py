from typing import Annotated, Literal

from pydantic import MISSING, UUID4, AfterValidator, Field, StringConstraints
from pydantic.json_schema import SkipJsonSchema

from polar.kit.schemas import Schema
from polar.kit.versioning import Omissible, Version, VersionedJsonSchema
from polar.models.benefit import BenefitType
from polar.version import V2026_10, V2027_01

from ..base.schemas import (
    BenefitBase,
    BenefitCreateBase,
    BenefitSubscriberBase,
    BenefitUpdateBase,
)
from .template import validate_template


def _validate_channel_name_template(value: str) -> str:
    validate_template(value)
    return value


ChannelNameTemplate = Annotated[str, StringConstraints(min_length=1, max_length=80)]
ValidatedChannelNameTemplate = Annotated[
    ChannelNameTemplate, AfterValidator(_validate_channel_name_template)
]
WelcomeMessage = Annotated[str | None, StringConstraints(max_length=4000)]


class BenefitSlackSharedChannelProperties(Schema):
    slack_integration_id: UUID4 = Field(
        description="Polar Slack integration linked to this benefit.",
    )
    channel_name_template: Annotated[
        ChannelNameTemplate,
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "The channel name template supports {customer_name}, "
                    "{customer_email_local}, {customer_email_domain} (acme for admin@acme.com), "
                    "and {metadata.<key>} for any value stored in customer user metadata."
                ),
            },
            starting_from=V2027_01,
        ),
        VersionedJsonSchema(
            lambda schema: {
                **schema,
                "description": (
                    "Template for the channel name. Supports placeholders: "
                    "{customer_name}, {customer_email_local}, and {metadata.<key>} "
                    "for any value stored in customer user metadata."
                ),
            },
            up_to=V2026_10,
        ),
    ]
    private: bool = Field(
        default=True,
        description="Create the channel as private (recommended).",
    )
    welcome_message: WelcomeMessage = Field(
        default=None,
        description="Optional message posted to the channel right after creation.",
    )
    archive_on_revoke: bool = Field(
        default=True,
        description="Archive the channel when the benefit is revoked.",
    )
    team_invitees: list[str] = Field(
        default_factory=list,
        description=(
            "Slack user IDs from the merchant workspace to invite to every "
            "channel created for this benefit."
        ),
    )


class BenefitSlackSharedChannelCreateProperties(Schema):
    slack_integration_id: UUID4 = Field(
        description="Polar Slack integration to use for this benefit.",
    )
    channel_name_template: ValidatedChannelNameTemplate
    private: bool = True
    welcome_message: WelcomeMessage = None
    archive_on_revoke: bool = True
    team_invitees: list[str] = Field(default_factory=list)


class BenefitSlackSharedChannelCreate(BenefitCreateBase):
    type: Literal[BenefitType.slack_shared_channel]
    properties: BenefitSlackSharedChannelCreateProperties


class BenefitSlackSharedChannelUpdate(BenefitUpdateBase):
    type: Literal[BenefitType.slack_shared_channel]
    properties: Omissible[BenefitSlackSharedChannelCreateProperties] = MISSING


class BenefitSlackSharedChannel(BenefitBase):
    type: Literal[BenefitType.slack_shared_channel]
    properties: BenefitSlackSharedChannelProperties
    is_tax_applicable: Annotated[SkipJsonSchema[bool], Version(up_to=V2026_10)] = Field(
        deprecated=True
    )


class BenefitSlackSharedChannelSubscriberProperties(Schema):
    pass


class BenefitSlackSharedChannelSubscriber(BenefitSubscriberBase):
    type: Literal[BenefitType.slack_shared_channel]
    properties: BenefitSlackSharedChannelSubscriberProperties
