"""Wrap existing backup code digests in Reauth's HMAC format.

Run after all writers issue native verifiers. Preview first, then use --execute
and repeat the preview to confirm no legacy entries remain.
"""

import re
from collections.abc import Set as AbstractSet
from uuid import UUID

import typer

from polar.auth.repository import BackupCodesEnrollmentRepository
from polar.kit.auth_tokens import get_verifier_keys
from polar.kit.db.postgres import AsyncSession, create_async_sessionmaker
from polar.kit.hash_secrets import LEGACY_STAGE
from polar.postgres import create_async_engine
from scripts.helper import typer_async

cli = typer.Typer(pretty_exceptions_show_locals=False)


def as_verifier(stored: str, key_ids: AbstractSet[str]) -> str:
    if "$" not in stored:
        stored = f"hmac-sha256$1$raw-{LEGACY_STAGE}${stored}"
    elif stored.count("$") == 1:
        stored = f"hmac-sha256$1$raw-{stored}"
    match = re.fullmatch(r"hmac-sha256\$1\$([A-Za-z0-9_-]{1,64})\$[0-9a-f]{64}", stored)
    if match is None:
        raise ValueError("Invalid backup code digest")
    if match[1] not in key_ids:
        raise ValueError(f"Missing or undersized backup code key {match[1]}")
    return stored


async def backfill(session: AsyncSession, *, execute: bool, batch_size: int) -> int:
    _, keys = get_verifier_keys("backup_codes")
    key_ids = keys.keys()
    repository = BackupCodesEnrollmentRepository.from_session(session)
    after: UUID | None = None
    changed = 0
    while batch := await repository.get_batch(after, batch_size, for_update=execute):
        for enrollment in batch:
            codes = enrollment.codes_hashes
            used = enrollment.used_codes_hashes
            if not set(used).issubset(codes):
                raise ValueError("Used backup code missing from enrollment")
            converted = [as_verifier(code, key_ids) for code in codes]
            if converted == codes:
                continue
            changed += 1
            if execute:
                enrollment.codes_hashes = converted
                enrollment.used_codes_hashes = [
                    as_verifier(code, key_ids) for code in used
                ]
        after = batch[-1].id
        if execute:
            await session.commit()
    return changed


@cli.command()
@typer_async
async def main(
    execute: bool = typer.Option(False, help="Write converted verifiers"),
    batch_size: int = typer.Option(500, min=1),
) -> None:
    engine = create_async_engine("script")
    try:
        async with create_async_sessionmaker(engine)() as session:
            count = await backfill(session, execute=execute, batch_size=batch_size)
            action = "Updated" if execute else "Would update"
            typer.echo(f"{action} {count} backup code enrollments")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    cli()
