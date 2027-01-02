import uuid
from typing import Any

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import select

from polar.config import settings
from polar.file.tasks import guardduty_scan_result
from polar.kit.utils import utc_now
from polar.models import File, NotificationEvent, Organization
from polar.models.file import FileServiceTypes
from polar.notifications.notification import (
    MaintainerFileFlaggedMaliciousNotificationPayload,
    NotificationType,
)
from polar.postgres import AsyncSession
from tests.fixtures.database import SaveFixture

_guardduty_scan_result = guardduty_scan_result.__wrapped__  # type: ignore[attr-defined]

THREATS = [{"name": "EICAR-Test-File (not a virus)"}]


def build_scan_result(bucket_name: str, object_key: str) -> dict[str, Any]:
    return {
        "schemaVersion": "1.0",
        "scanStatus": "COMPLETED",
        "resourceType": "S3_OBJECT",
        "s3ObjectDetails": {
            "bucketName": bucket_name,
            "objectKey": object_key,
            "eTag": "e0b4e5c5f76b4564d8ee6bbcd6e0e6f2",
            "versionId": None,
        },
        "scanResultDetails": {
            "scanResultStatus": "THREATS_FOUND",
            "threats": THREATS,
        },
    }


async def create_file(
    save_fixture: SaveFixture,
    organization: Organization,
    *,
    name: str = "whitepaper.pdf",
) -> File:
    file_id = uuid.uuid4()
    file = File(
        id=file_id,
        organization=organization,
        name=name,
        path=f"downloadable/{organization.id}/{file_id}/{name}",
        mime_type="application/pdf",
        size=1234,
        service=FileServiceTypes.downloadable,
        is_uploaded=True,
        is_enabled=True,
    )
    await save_fixture(file)
    return file


@pytest.mark.anyio
class TestGuardDutyScanResult:
    async def test_flags_file(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        file = await create_file(save_fixture, organization)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _guardduty_scan_result(
            build_scan_result(settings.S3_FILES_BUCKET_NAME, file.path)
        )

        assert file.flagged_malicious_at is not None
        assert file.flagged_malicious_details == {
            "scanResultStatus": "THREATS_FOUND",
            "threats": THREATS,
        }

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.organization_id == organization.id
        assert event.type == NotificationType.maintainer_file_flagged_malicious
        assert event.dedup_key == str(file.id)
        assert event.payload == MaintainerFileFlaggedMaliciousNotificationPayload(
            file_name=file.name,
            organization_name=organization.name,
            organization_slug=organization.slug,
            threat_names=["EICAR-Test-File (not a virus)"],
        ).model_dump(mode="json")

    async def test_replayed_scan_sends_one_notification(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        file = await create_file(save_fixture, organization)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        for _ in range(2):
            await _guardduty_scan_result(
                build_scan_result(settings.S3_FILES_BUCKET_NAME, file.path)
            )

        event = (await session.scalars(select(NotificationEvent))).one()
        assert event.dedup_key == str(file.id)

    async def test_idempotent(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        file = await create_file(save_fixture, organization)
        flagged_at = utc_now()
        file.flagged_malicious_at = flagged_at
        file.flagged_malicious_details = {"scanResultStatus": "THREATS_FOUND"}
        await save_fixture(file)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _guardduty_scan_result(
            build_scan_result(settings.S3_FILES_BUCKET_NAME, file.path)
        )

        assert file.flagged_malicious_at == flagged_at
        assert file.flagged_malicious_details == {"scanResultStatus": "THREATS_FOUND"}
        assert (await session.scalars(select(NotificationEvent))).all() == []

    async def test_unknown_object_key(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
    ) -> None:
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _guardduty_scan_result(
            build_scan_result(
                settings.S3_FILES_BUCKET_NAME, "e2e-artifacts/unknown.bin"
            )
        )

    async def test_unexpected_bucket(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        file = await create_file(save_fixture, organization)
        mocker.patch(
            "polar.worker._sqlalchemy.SQLAlchemyMiddleware.get",
            return_value=session,
        )

        await _guardduty_scan_result(build_scan_result("some-other-bucket", file.path))

        assert file.flagged_malicious_at is None
        assert file.flagged_malicious_details is None
