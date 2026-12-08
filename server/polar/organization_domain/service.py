import contextlib
import secrets
from collections.abc import Iterable, Sequence
from uuid import UUID

import dns.asyncresolver
import dns.exception
import dns.resolver
import structlog
from sqlalchemy.exc import IntegrityError

from polar.auth.permission import ROLE_PERMISSIONS, OrganizationPermission
from polar.config import settings
from polar.email.schemas import DomainVerificationLostEmail, DomainVerificationLostProps
from polar.email.sender import enqueue_email_template
from polar.exceptions import PolarError
from polar.kit.pagination import PaginationParams, paginate
from polar.kit.utils import utc_now
from polar.logging import Logger
from polar.models import Organization, OrganizationDomain
from polar.models.organization import STATUS_CAPABILITIES, OrganizationStatus
from polar.organization.embed_hosts import (
    WILDCARD_PREFIX,
    is_shared_host,
    parse_host_pattern,
)
from polar.postgres import AsyncReadSession, AsyncSession
from polar.user_organization.service import (
    user_organization as user_organization_service,
)
from polar.worker import enqueue_job

from .repository import OrganizationDomainRepository
from .schemas import OrganizationDomainCreate

log: Logger = structlog.get_logger()


class OrganizationDomainAlreadyExists(PolarError):
    def __init__(self, domain: str) -> None:
        self.domain = domain
        super().__init__(
            f"The domain {domain} is already added to this organization.", 409
        )


class OrganizationDomainVerificationFailed(PolarError):
    def __init__(self, organization_domain: OrganizationDomain) -> None:
        self.domain = organization_domain.domain
        super().__init__(
            f"No TXT record matching the verification token was found at "
            f"{organization_domain.verification_record_name}. "
            "DNS changes can take a few minutes to propagate.",
            400,
        )


class OrganizationDomainVerifiedElsewhere(PolarError):
    def __init__(self, domain: str) -> None:
        self.domain = domain
        super().__init__(
            f"The domain {domain} is already verified by another organization.", 409
        )


class OrganizationDomainRequiredBySSO(PolarError):
    def __init__(self) -> None:
        super().__init__(
            "This organization enforces SSO. Disable SSO enforcement or verify "
            "another domain before removing its last verified domain.",
            409,
        )


async def _lookup_txt(name: str) -> set[str]:
    try:
        answer = await dns.asyncresolver.resolve(name, "TXT", lifetime=5)
    except dns.resolver.NXDOMAIN, dns.resolver.NoAnswer:
        return set()
    return {b"".join(record.strings).decode() for record in answer}


class OrganizationDomainService:
    async def list(
        self,
        session: AsyncReadSession,
        organization: Organization,
        *,
        pagination: PaginationParams,
    ) -> tuple[Sequence[OrganizationDomain], int]:
        repository = OrganizationDomainRepository.from_session(session)
        statement = repository.get_statement_by_organization(organization.id).order_by(
            OrganizationDomain.domain
        )
        return await paginate(session, statement, pagination=pagination)

    async def get(
        self,
        session: AsyncReadSession,
        organization: Organization,
        id: UUID,
    ) -> OrganizationDomain | None:
        repository = OrganizationDomainRepository.from_session(session)
        return await repository.get_by_organization_and_id(organization.id, id)

    async def has_verified(
        self, session: AsyncReadSession, organization: Organization
    ) -> bool:
        repository = OrganizationDomainRepository.from_session(session)
        statement = repository.get_verified_statement_by_organization(organization.id)
        return await repository.count(statement) > 0

    async def create(
        self,
        session: AsyncSession,
        organization: Organization,
        create: OrganizationDomainCreate,
    ) -> OrganizationDomain:
        repository = OrganizationDomainRepository.from_session(session)
        try:
            async with session.begin_nested():
                return await repository.create(
                    OrganizationDomain(
                        organization=organization,
                        domain=create.domain,
                        verification_record_value=secrets.token_urlsafe(32),
                    ),
                    flush=True,
                )
        except IntegrityError as e:
            raise OrganizationDomainAlreadyExists(create.domain) from e

    async def delete(
        self,
        session: AsyncSession,
        organization: Organization,
        organization_domain: OrganizationDomain,
    ) -> None:
        repository = OrganizationDomainRepository.from_session(session)
        if organization_domain.verified_at is not None:
            await session.refresh(organization, with_for_update=True)
            if organization.sso_enforced:
                statement = repository.get_verified_statement_by_organization(
                    organization.id
                ).where(OrganizationDomain.id != organization_domain.id)
                if await repository.count(statement) == 0:
                    raise OrganizationDomainRequiredBySSO()
        await self.unregister_payment_method_domains(session, organization)
        await repository.soft_delete(organization_domain)

    async def verify(
        self,
        session: AsyncSession,
        organization: Organization,
        organization_domain: OrganizationDomain,
    ) -> OrganizationDomain:
        if organization_domain.verified_at is not None:
            return organization_domain

        try:
            records = await _lookup_txt(organization_domain.verification_record_name)
        except dns.exception.DNSException as e:
            raise OrganizationDomainVerificationFailed(organization_domain) from e
        if organization_domain.verification_record_value not in records:
            raise OrganizationDomainVerificationFailed(organization_domain)

        repository = OrganizationDomainRepository.from_session(session)
        try:
            async with session.begin_nested():
                organization_domain = await repository.update(
                    organization_domain,
                    update_dict={
                        "verified_at": utc_now(),
                        "verification_lost_at": None,
                    },
                    flush=True,
                )
        except IntegrityError as e:
            await session.refresh(organization_domain)
            raise OrganizationDomainVerifiedElsewhere(organization_domain.domain) from e

        domain = organization_domain.domain
        hosts = [domain]
        if not is_shared_host(f"{WILDCARD_PREFIX}{domain}"):
            hosts.append(f"{WILDCARD_PREFIX}{domain}")
        await session.refresh(organization, with_for_update=True)
        organization.embed_hosts = [
            *organization.embed_hosts,
            *(host for host in hosts if host not in organization.embed_hosts),
        ]
        await self.register_payment_method_domains(session, organization)
        return organization_domain

    async def get_payment_method_domains(
        self,
        session: AsyncReadSession,
        organization: Organization,
        embed_hosts: Iterable[str] | None = None,
        *,
        approved_only: bool = True,
    ) -> Sequence[str]:
        """Stripe shows Apple Pay and Google Pay only on registered domains, and
        takes no wildcards, so each embed host under a verified domain goes in
        alone. Without `embed_hosts`, takes every embed host. Only approved
        organizations that can take payments register, unless `approved_only`
        is off."""
        if approved_only and not (
            organization.status == OrganizationStatus.ACTIVE
            and organization.can_accept_payments
        ):
            return []
        repository = OrganizationDomainRepository.from_session(session)
        verified_domains = [
            organization_domain.domain
            for organization_domain in await repository.get_all(
                repository.get_verified_statement_by_organization(organization.id)
            )
        ]
        if embed_hosts is None:
            embed_hosts = organization.embed_hosts
        domains: list[str] = []
        for entry in embed_hosts:
            pattern = parse_host_pattern(entry)
            if pattern is None or pattern.wildcard or pattern.scheme is not None:
                continue
            if pattern.host not in domains and any(
                pattern.host == domain or pattern.host.endswith(f".{domain}")
                for domain in verified_domains
            ):
                domains.append(pattern.host)
        return domains

    async def register_payment_method_domains(
        self,
        session: AsyncSession,
        organization: Organization,
        embed_hosts: Iterable[str] | None = None,
    ) -> None:
        domains = await self.get_payment_method_domains(
            session, organization, embed_hosts
        )
        if domains:
            enqueue_job(
                "organization_domain.register_payment_method_domains",
                domains=domains,
            )

    async def unregister_payment_method_domains(
        self,
        session: AsyncSession,
        organization: Organization,
        embed_hosts: Iterable[str] | None = None,
    ) -> None:
        domains = await self.get_payment_method_domains(
            session, organization, embed_hosts, approved_only=False
        )
        if domains:
            enqueue_job(
                "organization_domain.unregister_payment_method_domains",
                domains=domains,
            )

    def on_organization_status_changed(
        self,
        organization_id: UUID,
        previous_status: OrganizationStatus,
        status: OrganizationStatus,
    ) -> None:
        if (
            status == OrganizationStatus.ACTIVE
            and previous_status != OrganizationStatus.ACTIVE
        ):
            enqueue_job(
                "organization_domain.register_organization_payment_method_domains",
                organization_id=organization_id,
            )
        elif (
            STATUS_CAPABILITIES[previous_status]["checkout_payments"]
            and not STATUS_CAPABILITIES[status]["checkout_payments"]
        ):
            enqueue_job(
                "organization_domain.unregister_organization_payment_method_domains",
                organization_id=organization_id,
            )

    def on_organization_checkout_payments_changed(
        self, organization_id: UUID, enabled: bool
    ) -> None:
        enqueue_job(
            "organization_domain.register_organization_payment_method_domains"
            if enabled
            else "organization_domain.unregister_organization_payment_method_domains",
            organization_id=organization_id,
        )

    async def is_payment_method_domain_vouched_for(
        self, session: AsyncReadSession, domain: str
    ) -> bool:
        labels = domain.split(".")
        parents = [".".join(labels[i:]) for i in range(len(labels))]
        repository = OrganizationDomainRepository.from_session(session)
        organization_domains = (
            await repository.get_all_verified_for_paying_organizations(parents)
        )
        for organization_domain in organization_domains:
            if domain in await self.get_payment_method_domains(
                session, organization_domain.organization, approved_only=False
            ):
                return True
        return False

    async def reverify(
        self, session: AsyncSession, organization: Organization
    ) -> Sequence[OrganizationDomain]:
        repository = OrganizationDomainRepository.from_session(session)
        organization_domains = await repository.get_all(
            repository.get_statement_by_organization(organization.id)
        )
        for organization_domain in organization_domains:
            if organization_domain.verification_record_value is None:
                continue
            if organization_domain.verified_at is None:
                with contextlib.suppress(
                    OrganizationDomainVerificationFailed,
                    OrganizationDomainVerifiedElsewhere,
                ):
                    await self.verify(session, organization, organization_domain)
                continue

            try:
                records = await _lookup_txt(
                    organization_domain.verification_record_name
                )
            except dns.exception.DNSException as e:
                log.warning(
                    "organization_domain.reverify.lookup_failed",
                    organization_id=str(organization.id),
                    domain=organization_domain.domain,
                    error=str(e),
                )
                continue

            if organization_domain.verification_record_value not in records:
                log.info(
                    "organization_domain.reverify.lost",
                    organization_id=str(organization.id),
                    domain=organization_domain.domain,
                )
                await self.unregister_payment_method_domains(session, organization)
                await repository.update(
                    organization_domain,
                    update_dict={
                        "verified_at": None,
                        "verification_lost_at": utc_now(),
                    },
                )
                await self._send_lost_email(session, organization, organization_domain)
        return organization_domains

    async def _send_lost_email(
        self,
        session: AsyncSession,
        organization: Organization,
        organization_domain: OrganizationDomain,
    ) -> None:
        assert organization_domain.verification_record_value is not None
        settings_url = settings.generate_frontend_url(
            organization.dashboard_path("/settings#domains")
        )
        members = await user_organization_service.list_by_org(session, organization.id)
        for member in members:
            if (
                OrganizationPermission.organization_manage
                not in ROLE_PERMISSIONS[member.role]
            ):
                continue
            enqueue_email_template(
                DomainVerificationLostEmail(
                    props=DomainVerificationLostProps(
                        email=member.user.email,
                        domain=organization_domain.domain,
                        organization_name=organization.display_name,
                        settings_url=settings_url,
                        record_name=organization_domain.verification_record_name,
                        record_value=organization_domain.verification_record_value,
                    )
                ),
                to_email_addr=member.user.email,
                subject=f"{organization_domain.domain} is no longer verified",
            )


organization_domain = OrganizationDomainService()
