from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, TypedDict
from urllib.parse import quote

import httpx2
import structlog
from email_validator import validate_email

from polar.config import settings
from polar.enums import EmailSender as EmailSenderType
from polar.exceptions import PolarError
from polar.kit.http import TLS13_CONTEXT
from polar.logging import Logger
from polar.worker import enqueue_job

from .react import serialize_email_props

if TYPE_CHECKING:
    from .schemas import Email

log: Logger = structlog.get_logger()

DEFAULT_FROM_NAME = settings.EMAIL_FROM_NAME
DEFAULT_FROM_EMAIL_ADDRESS = f"{settings.EMAIL_FROM_LOCAL}@{settings.EMAIL_FROM_DOMAIN}"
DEFAULT_REPLY_TO_NAME = settings.EMAIL_DEFAULT_REPLY_TO_NAME
DEFAULT_REPLY_TO_EMAIL_ADDRESS = settings.EMAIL_DEFAULT_REPLY_TO_EMAIL_ADDRESS


def to_ascii_email(email: str) -> str:
    """
    Convert an email address to ASCII format, possibly using punycode for internationalized domains.
    """
    validated_email = validate_email(email, check_deliverability=False)
    return validated_email.ascii_email or email


class EmailSenderError(PolarError): ...


class EmailSenderOperationalError(EmailSenderError):
    """Operational error for email sender (e.g., timeout, network issues)."""


class SendEmailError(EmailSenderError):
    def __init__(self, message: str) -> None:
        super().__init__(message)


class SendEmailRejectedError(SendEmailError):
    """The provider rejected the email as invalid, so retrying won't help."""


REJECTED_STATUS_CODES = {400, 422}


def _get_resend_error_name(response: httpx2.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    name = body.get("name") if isinstance(body, dict) else None
    return name if isinstance(name, str) else None


class Attachment(TypedDict):
    remote_url: str
    filename: str


class EmailSender(ABC):
    @abstractmethod
    async def send(
        self,
        *,
        to_email_addr: str,
        subject: str,
        html_content: str,
        from_name: str = DEFAULT_FROM_NAME,
        from_email_addr: str = DEFAULT_FROM_EMAIL_ADDRESS,
        email_headers: dict[str, str] | None = None,
        reply_to_name: str | None = DEFAULT_REPLY_TO_NAME,
        reply_to_email_addr: str | None = DEFAULT_REPLY_TO_EMAIL_ADDRESS,
        attachments: Iterable[Attachment] | None = None,
        tags: dict[str, str] | None = None,
    ) -> str | None:
        pass

    @abstractmethod
    async def remove_suppression(self, email: str) -> bool:
        pass


class LoggingEmailSender(EmailSender):
    async def remove_suppression(self, email: str) -> bool:
        log.info("Removing email suppression")
        return True

    async def send(
        self,
        *,
        to_email_addr: str,
        subject: str,
        html_content: str,
        from_name: str = DEFAULT_FROM_NAME,
        from_email_addr: str = DEFAULT_FROM_EMAIL_ADDRESS,
        email_headers: dict[str, str] | None = None,
        reply_to_name: str | None = DEFAULT_REPLY_TO_NAME,
        reply_to_email_addr: str | None = DEFAULT_REPLY_TO_EMAIL_ADDRESS,
        attachments: Iterable[Attachment] | None = None,
        tags: dict[str, str] | None = None,
    ) -> str | None:
        log.info(
            "Sending an email",
            to_email_addr=to_ascii_email(to_email_addr),
            from_name=from_name,
            from_email_addr=to_ascii_email(from_email_addr),
            tags=tags,
        )
        return None


class ResendEmailSender(EmailSender):
    def __init__(self) -> None:
        self.client = httpx2.AsyncClient(
            verify=TLS13_CONTEXT,
            base_url=settings.RESEND_API_BASE_URL,
            headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
        )

    async def send(
        self,
        *,
        to_email_addr: str,
        subject: str,
        html_content: str,
        from_name: str = DEFAULT_FROM_NAME,
        from_email_addr: str = DEFAULT_FROM_EMAIL_ADDRESS,
        email_headers: dict[str, str] | None = None,
        reply_to_name: str | None = DEFAULT_REPLY_TO_NAME,
        reply_to_email_addr: str | None = DEFAULT_REPLY_TO_EMAIL_ADDRESS,
        attachments: Iterable[Attachment] | None = None,
        tags: dict[str, str] | None = None,
    ) -> str | None:
        to_email_addr_ascii = to_ascii_email(to_email_addr)
        payload: dict[str, Any] = {
            "from": f"{from_name} <{to_ascii_email(from_email_addr)}>",
            "to": [to_email_addr_ascii],
            "subject": subject,
            "html": html_content,
            "headers": email_headers or {},
            "attachments": [
                {
                    "path": attachment["remote_url"],
                    "filename": attachment["filename"],
                }
                for attachment in attachments
            ]
            if attachments
            else [],
            "tags": [{"name": name, "value": value} for name, value in tags.items()]
            if tags
            else [],
        }
        if reply_to_name and reply_to_email_addr:
            payload["reply_to"] = (
                f"{reply_to_name} <{to_ascii_email(reply_to_email_addr)}>"
            )

        try:
            response = await self.client.post("/emails", json=payload)
            response.raise_for_status()
            email = response.json()
        except httpx2.RequestError as e:
            log.warning(
                "resend.send_network_error",
                template=tags.get("category") if tags else None,
                organization_id=tags.get("tenant_id") if tags else None,
                attachment_count=len(payload["attachments"]),
                error_type=type(e).__name__,
            )
            raise EmailSenderOperationalError(str(e)) from e
        except httpx2.HTTPError as e:
            status_code: int | None = None
            error_name: str | None = None
            if isinstance(e, httpx2.HTTPStatusError):
                status_code = e.response.status_code
                error_name = _get_resend_error_name(e.response)
            log.warning(
                "resend.send_error",
                template=tags.get("category") if tags else None,
                organization_id=tags.get("tenant_id") if tags else None,
                attachment_count=len(payload["attachments"]),
                error_type=type(e).__name__,
                status_code=status_code,
                error_name=error_name,
            )
            if isinstance(e, httpx2.HTTPStatusError) and (
                status_code in REJECTED_STATUS_CODES
            ):
                raise SendEmailRejectedError(
                    f"Resend rejected the email with {status_code}: {e.response.text}"
                ) from e
            raise SendEmailError(str(e)) from e

        log.info(
            "resend.send",
            template=tags.get("category") if tags else None,
            organization_id=tags.get("tenant_id") if tags else None,
            attachment_count=len(payload["attachments"]),
            email_id=email["id"],
        )

        return email["id"]

    async def remove_suppression(self, email: str) -> bool:
        path = f"/suppressions/{quote(to_ascii_email(email), safe='')}"
        try:
            response = await self.client.delete(path)
        except httpx2.RequestError as e:
            raise EmailSenderOperationalError(str(e)) from e

        # 404 means the address isn't suppressed
        if response.status_code != 404 and not response.is_success:
            raise EmailSenderError(
                f"Resend suppression removal failed with status {response.status_code}"
            )

        log.info("resend.remove_suppression", removed=response.is_success)
        return response.is_success


class EmailFromReply(TypedDict):
    from_name: str
    from_email_addr: str
    reply_to_name: str
    reply_to_email_addr: str


def enqueue_email_template(
    email: "Email",
    *,
    to_email_addr: str,
    subject: str,
    from_name: str = DEFAULT_FROM_NAME,
    from_email_addr: str = DEFAULT_FROM_EMAIL_ADDRESS,
    email_headers: dict[str, str] | None = None,
    reply_to_name: str | None = DEFAULT_REPLY_TO_NAME,
    reply_to_email_addr: str | None = DEFAULT_REPLY_TO_EMAIL_ADDRESS,
    attachments: Iterable[Attachment] | None = None,
    deduplication_key: str | None = None,
    unsuppress: bool = False,
) -> None:
    enqueue_job(
        "email.send",
        to_email_addr=to_email_addr,
        subject=subject,
        html_content=None,
        template=email.template,
        props_json=serialize_email_props(email),
        from_name=from_name,
        from_email_addr=from_email_addr,
        email_headers=email_headers,
        reply_to_name=reply_to_name,
        reply_to_email_addr=reply_to_email_addr,
        attachments=attachments,
        deduplication_key=deduplication_key,
        unsuppress=unsuppress,
    )


email_sender: EmailSender
if settings.EMAIL_SENDER == EmailSenderType.resend:
    email_sender = ResendEmailSender()
else:
    # Logging in development
    email_sender = LoggingEmailSender()
