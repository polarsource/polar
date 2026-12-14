from pydantic import MISSING, Field

from polar.kit.versioning import Omissible

from . import schemas
from .schemas import EmbedHostsInput, OrganizationDetails, SlugInput


class OrganizationCreate(schemas.OrganizationCreate):
    slug: SlugInput
    details: OrganizationDetails | None = Field(
        None,
        description="Additional, private, business details Polar needs about active organizations for compliance (KYC).",
    )


class OrganizationUpdate(schemas.OrganizationUpdate):
    details: Omissible[OrganizationDetails] = Field(
        MISSING,
        description="Additional, private, business details Polar needs about active organizations for compliance (KYC).",
    )
    embed_hosts: Omissible[EmbedHostsInput] = MISSING
