from datetime import datetime

from pydantic import Field, computed_field

from polar.config import settings
from polar.kit.schemas import IDSchema, Schema, TimestampedSchema
from polar.kit.versioning import QuerySchema
from polar.organization.schemas import OrganizationID

TRACES_PATH = "/v1/integrations/vercel/drains/{id}/traces"


class VercelDrainParams(QuerySchema):
    organization_id: OrganizationID


class VercelDrainCreate(Schema):
    organization_id: OrganizationID


class VercelDrain(IDSchema, TimestampedSchema):
    organization_id: OrganizationID
    last_delivery_at: datetime | None = Field(
        description="When Vercel last delivered traces to this drain."
    )

    @computed_field(  # type: ignore[prop-decorator]
        description="The endpoint URL to set on the trace drain in Vercel."
    )
    @property
    def url(self) -> str:
        return settings.generate_external_url(TRACES_PATH.format(id=self.id))


class VercelDrainWithSecret(VercelDrain):
    secret: str = Field(
        description=(
            "The signature secret to set on the trace drain in Vercel. "
            "It is only returned when the drain is created."
        )
    )
