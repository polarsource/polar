from datetime import datetime
from uuid import UUID

from pydantic import AliasPath, Field

from polar.kit.schemas import IDSchema, Schema, TimestampedSchema
from polar.models.user_organization import OrganizationRole


class OrganizationInvitationPreview(Schema):
    organization_id: UUID
    organization_name: str = Field(
        validation_alias=AliasPath("organization", "display_name")
    )
    organization_slug: str = Field(validation_alias=AliasPath("organization", "slug"))
    email: str
    role: OrganizationRole
    inviter_email: str
    expires_at: datetime


class OrganizationInvitationAccept(Schema):
    token: str


class OrganizationInvitation(IDSchema, TimestampedSchema):
    email: str
    role: OrganizationRole
    inviter_email: str
    expires_at: datetime
