"""Progress of a bulk import of Stripe's card mapping files, kept in Redis.

The backoffice queues one job per file and polls this state until every file is
done. The file itself waits in Redis until its job reads it."""

import base64
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from polar.redis import Redis

KEY_TTL = timedelta(days=1)


class CardMappingImportStatus(StrEnum):
    queued = "queued"
    running = "running"
    imported = "imported"
    failed = "failed"

    @property
    def finished(self) -> bool:
        return self in {
            CardMappingImportStatus.imported,
            CardMappingImportStatus.failed,
        }


@dataclass(frozen=True)
class CardMappingImportFile:
    filename: str
    migration_id: UUID
    organization_name: str
    request_id: str | None = None
    status: CardMappingImportStatus = CardMappingImportStatus.queued
    message: str | None = None
    not_migrated_customers: int = 0
    unknown_customers: int = 0

    def with_status(
        self,
        status: CardMappingImportStatus,
        message: str | None = None,
        *,
        not_migrated_customers: int = 0,
        unknown_customers: int = 0,
    ) -> "CardMappingImportFile":
        return replace(
            self,
            status=status,
            message=message,
            not_migrated_customers=not_migrated_customers,
            unknown_customers=unknown_customers,
        )

    def dump(self) -> str:
        return json.dumps({**asdict(self), "migration_id": str(self.migration_id)})

    @classmethod
    def load(cls, value: str | bytes) -> "CardMappingImportFile":
        data = json.loads(value)
        return cls(
            **{
                **data,
                "migration_id": UUID(data["migration_id"]),
                "status": CardMappingImportStatus(data["status"]),
            }
        )


def _files_key(import_id: UUID) -> str:
    return f"merchant_migration:card_mapping_import:{import_id}"


def _contents_key(import_id: UUID, index: int) -> str:
    return f"{_files_key(import_id)}:{index}:contents"


def _migration_key(migration_id: UUID) -> str:
    return f"merchant_migration:card_mapping_import:migration:{migration_id}"


async def create(
    redis: Redis, files: Sequence[tuple[CardMappingImportFile, bytes]]
) -> UUID:
    import_id = uuid4()
    async with redis.pipeline(transaction=True) as pipeline:
        for file, _ in files:
            pipeline.set(_migration_key(file.migration_id), str(import_id), ex=KEY_TTL)
        pipeline.hset(
            _files_key(import_id),
            mapping={str(index): file.dump() for index, (file, _) in enumerate(files)},
        )
        pipeline.expire(_files_key(import_id), KEY_TTL)
        for index, (_, contents) in enumerate(files):
            pipeline.set(
                _contents_key(import_id, index),
                base64.b64encode(contents).decode(),
                ex=KEY_TTL,
            )
        await pipeline.execute()
    return import_id


async def get_files(
    redis: Redis, import_id: UUID
) -> list[CardMappingImportFile] | None:
    files = await redis.hgetall(_files_key(import_id))
    if not files:
        return None
    return [
        CardMappingImportFile.load(value)
        for _, value in sorted(files.items(), key=lambda item: int(item[0]))
    ]


async def get_file(
    redis: Redis, import_id: UUID, index: int
) -> CardMappingImportFile | None:
    value = await redis.hget(_files_key(import_id), str(index))
    return CardMappingImportFile.load(value) if value is not None else None


async def save_file(
    redis: Redis, import_id: UUID, index: int, file: CardMappingImportFile
) -> None:
    await redis.hset(_files_key(import_id), str(index), file.dump())


async def get_contents(redis: Redis, import_id: UUID, index: int) -> bytes | None:
    value = await redis.get(_contents_key(import_id, index))
    return base64.b64decode(value) if value is not None else None


async def delete_contents(redis: Redis, import_id: UUID, index: int) -> None:
    await redis.delete(_contents_key(import_id, index))


async def get_running_import(redis: Redis, migration_id: UUID) -> UUID | None:
    """The import still working on this migration's mapping, if any."""
    value = await redis.get(_migration_key(migration_id))
    if value is None:
        return None
    import_id = UUID(value.decode() if isinstance(value, bytes) else value)
    files = await get_files(redis, import_id)
    if files is None or all(
        file.status.finished for file in files if file.migration_id == migration_id
    ):
        return None
    return import_id
