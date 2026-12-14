from tagflow import tag, text

from polar.models import Organization
from polar.models.dispute import DisputeStatus


def waiting_on(
    organization: Organization,
    is_open: bool,
    awaiting_platform: bool,
    dispute_status: DisputeStatus | None,
) -> str | None:
    """Who has to act next on an open case, or None when no one does."""
    if not is_open:
        return None
    if dispute_status is not None:
        if dispute_status == DisputeStatus.under_review:
            return "Card network"
        if dispute_status != DisputeStatus.needs_response:
            return None
        if not organization.feature_settings.get("disputes_enabled", False):
            return "Polar"
    return "Polar" if awaiting_platform else "Merchant"


def waiting_on_label(
    organization: Organization,
    is_open: bool,
    awaiting_platform: bool,
    dispute_status: DisputeStatus | None,
    *,
    prefix: str = "",
) -> None:
    party = waiting_on(organization, is_open, awaiting_platform, dispute_status)
    if party == "Polar":
        with tag.div(classes="badge badge-neutral badge-sm"):
            text(f"{prefix}{party}")
    elif party is not None:
        with tag.div(classes="badge badge-ghost badge-sm"):
            text(f"{prefix}{party}")
    elif not prefix:
        with tag.span(classes="text-base-content/40"):
            text("—")


__all__ = ["waiting_on", "waiting_on_label"]
