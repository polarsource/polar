from datetime import datetime
from typing import Any, NamedTuple
from uuid import UUID

from polar.models.event import EventSource


class IngestedEvent(NamedTuple):
    id: UUID
    organization_id: UUID
    event_type_id: UUID
    name: str
    source: EventSource
    timestamp: datetime
    customer_id: UUID | None
    external_customer_id: str | None
    member_id: UUID | None
    external_member_id: str | None
    external_id: str | None
    pending_parent_external_id: str | None
    user_metadata: dict[str, Any]

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> IngestedEvent:
        return cls(
            row["id"],
            row["organization_id"],
            row["event_type_id"],
            row["name"],
            row["source"],
            row["timestamp"],
            row.get("customer_id"),
            row.get("external_customer_id"),
            row.get("member_id"),
            row.get("external_member_id"),
            row["external_id"],
            row["pending_parent_external_id"],
            row["user_metadata"],
        )
