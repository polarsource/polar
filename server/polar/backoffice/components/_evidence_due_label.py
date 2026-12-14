from datetime import datetime, timedelta

from tagflow import tag, text

from polar.kit.utils import utc_now
from polar.models.dispute import EVIDENCE_REVIEW_MARGIN, DisputeStatus


def time_left(remaining: timedelta, *, with_hours: bool = False) -> str:
    hours = remaining.seconds // 3600
    if remaining.days >= 1:
        days = f"{remaining.days} day{'s' if remaining.days > 1 else ''}"
        if with_hours and hours:
            return f"{days} {hours} hour{'s' if hours > 1 else ''} left"
        return f"{days} left"
    if hours >= 1:
        return f"{hours} hour{'s' if hours > 1 else ''} left"
    return "Under an hour left"


def evidence_due_label(
    evidence_due_by: datetime | None,
    past_due: bool | None,
    status: DisputeStatus | None,
) -> None:
    """Dispute evidence deadline. The time left and the red "Past due" marker
    only show while a response is still owed: resolved or under-review disputes
    keep their stale ``past_due`` flag and deadline stamped, so status is the
    discriminator. Inside the review margin the time left turns amber: a
    self-service merchant can no longer answer, so the rest is ours."""
    if evidence_due_by is None:
        with tag.span(classes="text-base-content/50"):
            text("—")
        return
    when = evidence_due_by.strftime("%b %-d, %Y %H:%M UTC")
    if status != DisputeStatus.needs_response:
        with tag.span(classes="text-base-content/60"):
            text(when)
        return
    remaining = evidence_due_by - utc_now()
    with tag.div(classes="flex flex-col leading-tight"):
        if past_due or remaining < timedelta(0):
            with tag.span(classes="text-error font-medium"):
                text("Past due")
        elif remaining < EVIDENCE_REVIEW_MARGIN:
            with tag.span(classes="text-warning font-medium"):
                text(time_left(remaining))
        else:
            with tag.span(classes="font-medium"):
                text(time_left(remaining))
        with tag.span(classes="text-xs text-base-content/50"):
            text(when)


__all__ = ["evidence_due_label", "time_left"]
