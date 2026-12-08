"""Prefix with `org-` the slug of organizations whose statement descriptor has no letter.

    uv run python -m scripts.prefix_letterless_organization_slugs
    uv run python -m scripts.prefix_letterless_organization_slugs --execute

Defaults to a dry-run that prints each rename.
"""

import dramatiq
import typer
from sqlalchemy import func, select

from polar import tasks  # noqa: F401
from polar.config import settings
from polar.integrations.polar.service import polar_self as polar_self_service
from polar.kit.db.postgres import create_async_sessionmaker
from polar.models import Organization
from polar.organization.repository import OrganizationRepository
from polar.postgres import create_async_engine
from polar.redis import create_redis
from polar.worker import JobQueueManager
from scripts.helper import typer_async

cli = typer.Typer()


@cli.command()
@typer_async
async def prefix_letterless_organization_slugs(
    execute: bool = typer.Option(
        False, "--execute", help="Rename the organizations (default: dry-run)."
    ),
) -> None:
    engine = create_async_engine("script")
    sessionmaker = create_async_sessionmaker(engine)
    broker = dramatiq.get_broker()
    redis = create_redis("app")

    async with sessionmaker() as session:
        async with JobQueueManager.open(broker, redis, session) as job_queue_manager:
            repository = OrganizationRepository.from_session(session)
            organizations = await session.scalars(
                select(Organization).where(
                    Organization.deleted_at.is_(None),
                    Organization.platform_id.is_(None),
                    func.left(
                        Organization.slug, settings.stripe_descriptor_suffix_max_length
                    ).op("!~*")("[a-z]"),
                )
            )
            for organization in organizations.all():
                if not organization.slug:
                    continue
                slug = f"org-{organization.slug[:60]}"
                if await repository.get_by_slug(slug, include_deleted=True):
                    typer.echo(f"SKIP {organization.slug}: {slug} is taken")
                    continue
                typer.echo(f"{organization.slug} -> {slug}")
                if not execute:
                    continue
                await repository.update(organization, update_dict={"slug": slug})
                polar_self_service.enqueue_update_customer_slug(
                    organization_id=organization.id, slug=slug
                )
            await job_queue_manager.flush_to_database(broker, session)
            await session.commit()


if __name__ == "__main__":
    cli()
