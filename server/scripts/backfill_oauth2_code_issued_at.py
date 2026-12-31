import typer
from sqlalchemy import Update, select, update

from polar.models import OAuth2AuthorizationCode
from scripts.helper import (  # lint-skip: dry-run
    configure_script_logging,
    limit_bindparam,
    run_batched_update,
    typer_async,
)

cli = typer.Typer()

configure_script_logging()


def backfill_statement() -> Update:
    return (
        update(OAuth2AuthorizationCode)
        .where(
            OAuth2AuthorizationCode.id.in_(
                select(OAuth2AuthorizationCode.id)
                .where(
                    OAuth2AuthorizationCode.issued_at.is_(None),
                    OAuth2AuthorizationCode.auth_time.is_not(None),
                )
                .order_by(OAuth2AuthorizationCode.id)
                .limit(limit_bindparam())
            ),
            OAuth2AuthorizationCode.issued_at.is_(None),
        )
        .values(
            issued_at=OAuth2AuthorizationCode.auth_time,
            modified_at=OAuth2AuthorizationCode.modified_at,
        )
    )


@cli.command()
@typer_async
async def backfill(
    batch_size: int = typer.Option(5000, min=1),
    sleep_seconds: float = typer.Option(0.1, min=0),
) -> None:
    await run_batched_update(
        backfill_statement(), batch_size=batch_size, sleep_seconds=sleep_seconds
    )


if __name__ == "__main__":
    cli()
