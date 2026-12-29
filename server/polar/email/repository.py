from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import delete, func, select

from polar.enums import EmailSender
from polar.kit.repository import RepositoryBase, RepositoryIDMixin
from polar.logging import Logger
from polar.models.email_log import (
    EmailLog,
    EmailLogStatus,
)

log: Logger = structlog.get_logger()


def extract_organization_id(
    email_props: dict[str, Any],
) -> UUID | None:
    organization_id = email_props.get("organization_id")
    if organization_id is not None:
        return UUID(organization_id)
    org = email_props.get("organization")
    if org is None:
        return None
    if isinstance(org, dict) and "id" in org:
        return UUID(org["id"])
    log.warning(
        "email_log.organization_id_extraction_failed",
        organization_value=org,
    )
    return None


class EmailLogRepository(RepositoryBase[EmailLog], RepositoryIDMixin[EmailLog, UUID]):
    model = EmailLog

    async def get_by_processor_id(self, processor_id: str) -> EmailLog | None:
        statement = self.get_base_statement().where(
            EmailLog.processor_id == processor_id
        )
        return await self.get_one_or_none(statement)

    async def get_latest_by_to_email_addr(self, to_email_addr: str) -> EmailLog | None:
        statement = (
            self.get_base_statement()
            .where(EmailLog.to_email_addr == to_email_addr)
            .order_by(EmailLog.created_at.desc())
            .limit(1)
        )
        return await self.get_one_or_none(statement)

    async def count_bounces_since(self, to_email_addr: str, since: datetime) -> int:
        statement = (
            select(func.count())
            .select_from(EmailLog)
            .where(
                EmailLog.to_email_addr == to_email_addr,
                EmailLog.status == EmailLogStatus.failed,
                EmailLog.error.startswith("email.bounced"),
                EmailLog.created_at >= since,
            )
        )
        return (await self.session.execute(statement)).scalar_one()

    async def delete_before(self, before: datetime) -> None:
        statement = delete(EmailLog).where(EmailLog.created_at < before)
        await self.session.execute(statement)

    async def mark_failed(self, email_log: EmailLog, error: str) -> EmailLog:
        return await self.update(
            email_log,
            update_dict={
                "status": EmailLogStatus.failed,
                "error": error,
            },
        )

    async def create_log(
        self,
        *,
        status: EmailLogStatus,
        processor: EmailSender,
        to_email_addr: str,
        from_email_addr: str,
        from_name: str,
        subject: str,
        email_template: str | None = None,
        email_props: dict[str, Any] | None = None,
        processor_id: str | None = None,
        error: str | None = None,
        deduplication_key: str | None = None,
    ) -> EmailLog:
        props = email_props or {}
        return await self.create(
            EmailLog(
                status=status,
                processor=processor,
                to_email_addr=to_email_addr,
                from_email_addr=from_email_addr,
                from_name=from_name,
                subject=subject,
                email_template=email_template,
                email_props=props,
                processor_id=processor_id,
                error=error,
                deduplication_key=deduplication_key,
                organization_id=extract_organization_id(props),
            )
        )
