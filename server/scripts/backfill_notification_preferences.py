"""
Backfill `user_organizations.notification_preferences` from the legacy
`notification_settings`.

Every member without preferences gets the ones `preferences_from_legacy` gives:
they keep the channels they have today. Members whose settings lack a required
key are left alone and counted by the dry-run.

Usage:
    cd server

    # Dry-run (default): count the rows to update
    uv run python -m scripts.backfill_notification_preferences

    # Execute (batched)
    uv run python -m scripts.backfill_notification_preferences --execute
"""

from typing import Any

import typer
from sqlalchemy import (
    ColumnElement,
    Update,
    case,
    false,
    func,
    literal,
    null,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, array

from polar.kit.db.postgres import create_async_sessionmaker
from polar.models import UserOrganization
from polar.models.user_organization import OrganizationNotificationSettings
from polar.notifications.notification import NotificationType
from polar.notifications.service import preferences_from_legacy
from polar.postgres import create_async_engine
from scripts.helper import (
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()

settings = UserOrganization.notification_settings

REQUIRED_SETTINGS = (
    "new_order",
    "new_subscription",
    "chargeback_prevention",
    "subscription_renewal",
)

without_preferences = UserOrganization.notification_preferences.is_(None)
convertible = settings.has_all(array(REQUIRED_SETTINGS))


def _enabled(key: str) -> ColumnElement[bool]:
    return settings[key].as_boolean()


ENABLED: dict[NotificationType, ColumnElement[bool]] = {
    NotificationType.maintainer_new_product_sale: _enabled("new_order"),
    NotificationType.maintainer_new_paid_subscription: _enabled("new_subscription"),
    NotificationType.maintainer_new_trial: case(
        (settings.has_key("new_trial"), func.coalesce(_enabled("new_trial"), false())),
        else_=_enabled("new_subscription"),
    ),
    NotificationType.maintainer_subscription_renewal: _enabled("subscription_renewal"),
    NotificationType.maintainer_subscription_cancellation: func.coalesce(
        _enabled("subscription_cancellation"), false()
    ),
    NotificationType.chargeback_prevention_refund: _enabled("chargeback_prevention"),
}


def _stored_types(enabled: bool) -> dict[str, list[str]]:
    """What `preferences_from_legacy` stores when every setting is `enabled`."""
    legacy: OrganizationNotificationSettings = {
        "new_order": enabled,
        "new_subscription": enabled,
        "new_trial": enabled,
        "chargeback_prevention": enabled,
        "subscription_renewal": enabled,
        "subscription_cancellation": enabled,
    }
    return preferences_from_legacy(legacy)["types"]


def _channels(stored: list[str] | None) -> ColumnElement[Any]:
    return null() if stored is None else literal(stored, JSONB)


def preferences_expression() -> ColumnElement[Any]:
    when_on, when_off = _stored_types(True), _stored_types(False)
    types = func.jsonb_strip_nulls(
        func.jsonb_build_object(
            *(
                argument
                for type, enabled in ENABLED.items()
                for argument in (
                    type.value,
                    case(
                        (enabled, _channels(when_on.get(type))),
                        else_=_channels(when_off.get(type)),
                    ),
                )
            )
        )
    )
    return func.jsonb_build_object(
        "types",
        types,
        "exclude_free_products",
        func.coalesce(_enabled("exclude_free_products"), false()),
    )


def backfill_statement() -> Update:
    batch = (
        select(UserOrganization.user_id, UserOrganization.organization_id)
        .where(without_preferences, convertible)
        .limit(limit_bindparam())
        .with_for_update(of=UserOrganization, skip_locked=True)
        .cte("batch")
    )
    return (
        update(UserOrganization)
        .where(
            UserOrganization.user_id == batch.c.user_id,
            UserOrganization.organization_id == batch.c.organization_id,
        )
        .values(
            notification_preferences=preferences_expression(),
            modified_at=UserOrganization.modified_at,
        )
        .execution_options(synchronize_session=False)
    )


@cli.command()
@typer_async
async def backfill(
    execute: bool = typer.Option(False, help="Actually update (default: dry-run)"),
    batch_size: int = typer.Option(
        1000, min=1, help="Number of rows to process per batch"
    ),
    sleep_seconds: float = typer.Option(0.1, help="Seconds to sleep between batches"),
) -> None:
    if execute:
        await run_batched_update(
            backfill_statement(), batch_size=batch_size, sleep_seconds=sleep_seconds
        )
        return

    engine = create_async_engine("script")
    try:
        async with create_async_sessionmaker(engine)() as session:
            to_update, left_alone = (
                await session.execute(
                    select(
                        func.count().filter(convertible),
                        func.count().filter(~convertible),
                    ).where(without_preferences)
                )
            ).one()
    finally:
        await engine.dispose()
    typer.echo(
        f"{to_update} row(s) to update, {left_alone} left alone because their "
        "settings lack a required key. Use --execute to update them."
    )


if __name__ == "__main__":
    cli()
