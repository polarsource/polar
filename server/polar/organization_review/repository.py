from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import BigInteger, NotNullable, Numeric, cast, func, select, update
from sqlalchemy.orm import joinedload, selectinload

from polar.kit.repository.base import (
    RepositoryBase,
    RepositorySoftDeletionIDMixin,
    RepositorySoftDeletionMixin,
)
from polar.kit.utils import utc_now
from polar.models.backoffice_user import BackofficeUser
from polar.models.checkout import Checkout
from polar.models.checkout_link import CheckoutLink
from polar.models.checkout_link_product import CheckoutLinkProduct
from polar.models.dispute import Dispute, DisputeStatus
from polar.models.organization import Organization
from polar.models.organization_access_token import OrganizationAccessToken
from polar.models.organization_agent_review import OrganizationAgentReview
from polar.models.organization_review import OrganizationReview
from polar.models.organization_review_feedback import OrganizationReviewFeedback
from polar.models.organization_risk_signal import OrganizationRiskSignal
from polar.models.payment import Payment, PaymentStatus
from polar.models.payout_account import PayoutAccount
from polar.models.product import Product
from polar.models.product_price import ProductPrice, ProductPriceSource
from polar.models.refund import Refund, RefundStatus
from polar.models.transaction import Transaction, TransactionType
from polar.models.user import User
from polar.models.user_organization import UserOrganization
from polar.models.webhook_endpoint import WebhookEndpoint, WebhookFormat
from polar.organization_review.report import AnyAgentReport
from polar.organization_review.schemas import (
    ActorType,
    AUPSection,
    DecisionType,
    ReviewContext,
    ReviewVerdict,
)

FLAGGED_PRODUCT_NAME_TYPES = (
    OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_RENAMED,
    OrganizationRiskSignal.Type.FLAGGED_PRODUCT_NAME_KEPT,
)


class OrganizationReviewRepository(
    RepositorySoftDeletionIDMixin[OrganizationReview, UUID],
    RepositorySoftDeletionMixin[OrganizationReview],
    RepositoryBase[OrganizationReview],
):
    model = OrganizationReview

    async def save_agent_review(
        self,
        organization_id: UUID,
        report: AnyAgentReport,
        reviewed_at: datetime,
    ) -> OrganizationAgentReview:
        """Create a new agent review record for the organization.

        Accepts a fully typed ``AnyAgentReport`` — the ``review_type``,
        ``model_used`` and ``version`` are all embedded in the report schema.
        """
        agent_review = OrganizationAgentReview(
            organization_id=organization_id,
            report=report.model_dump(mode="json"),
            model_used=report.model_used,
            reviewed_at=reviewed_at,
        )
        self.session.add(agent_review)
        await self.session.flush()
        return agent_review

    async def get_latest_agent_review(
        self, organization_id: UUID
    ) -> OrganizationAgentReview | None:
        """Get the most recent agent review for an organization."""
        statement = (
            select(OrganizationAgentReview)
            .where(
                OrganizationAgentReview.organization_id == organization_id,
                ~OrganizationAgentReview.is_deleted,
            )
            .order_by(OrganizationAgentReview.reviewed_at.desc())
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def paginate_agent_reviews(
        self, organization_id: UUID, *, limit: int, page: int
    ) -> tuple[list[OrganizationAgentReview], int]:
        """Get a page of agent reviews for an organization, newest first.

        Each report embeds a full data snapshot, so loading an organization's
        whole history at once can exhaust the process memory.

        Eagerly loads associated review_feedbacks (and their reviewers)
        so they can be displayed together.
        """
        filters = (
            OrganizationAgentReview.organization_id == organization_id,
            ~OrganizationAgentReview.is_deleted,
        )
        count_result = await self.session.execute(
            select(func.count(OrganizationAgentReview.id)).where(*filters)
        )
        statement = (
            select(OrganizationAgentReview)
            .where(*filters)
            .options(
                selectinload(OrganizationAgentReview.review_feedbacks).joinedload(
                    OrganizationReviewFeedback.backoffice_reviewer
                ),
            )
            .order_by(
                OrganizationAgentReview.reviewed_at.desc(),
                OrganizationAgentReview.id,
            )
            .limit(limit)
            .offset((page - 1) * limit)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().unique().all()), count_result.scalar_one()

    async def get_payout_account_with_admin(
        self, organization_id: UUID
    ) -> PayoutAccount | None:
        statement = (
            select(PayoutAccount)
            .join(
                Organization,
                onclause=Organization.payout_account_id == PayoutAccount.id,
            )
            .where(Organization.id == organization_id, ~PayoutAccount.is_deleted)
            .options(joinedload(PayoutAccount.admin))
        )
        result = await self.session.execute(statement)
        return result.unique().scalar_one_or_none()

    async def get_products_with_prices(self, organization_id: UUID) -> list[Product]:
        statement = (
            select(Product)
            .where(
                Product.organization_id == organization_id,
                ~Product.is_archived,
                ~Product.is_deleted,
            )
            .options(selectinload(Product.prices))
        )
        result = await self.session.execute(statement)
        return list(result.scalars().unique().all())

    async def get_adhoc_price_count(self, organization_id: UUID) -> int:
        """Count prices created on-demand at checkout (overriding the catalog price)."""
        statement = (
            select(func.count(ProductPrice.id))
            .join(Product, Product.id == ProductPrice.product_id)
            .where(
                Product.organization_id == organization_id,
                ProductPrice.source == ProductPriceSource.ad_hoc,
                ~ProductPrice.is_archived,
            )
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def get_payment_stats(self, organization_id: UUID) -> tuple[int, int, int]:
        """Returns (total_payments, succeeded_payments, total_amount_cents)."""
        statement = (
            select(
                func.count(Payment.id),
                func.count(Payment.id).filter(
                    Payment.status == PaymentStatus.succeeded
                ),
                func.coalesce(
                    func.sum(Transaction.amount).filter(
                        Payment.status == PaymentStatus.succeeded
                    ),
                    0,
                ),
            )
            .outerjoin(
                Transaction,
                onclause=(Transaction.charge_id == Payment.processor_id)
                & (Transaction.type == TransactionType.payment),
            )
            .where(
                Payment.organization_id == organization_id,
                ~Payment.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        row = result.one()
        return row[0], row[1], row[2]

    async def get_risk_score_percentiles(
        self, organization_id: UUID
    ) -> tuple[int | None, int | None]:
        """Returns (p50_risk_score, p90_risk_score) computed in the database."""
        statement = select(
            func.percentile_cont(0.5).within_group(Payment.risk_score),
            func.percentile_cont(0.9).within_group(Payment.risk_score),
        ).where(
            Payment.organization_id == organization_id,
            Payment.status == PaymentStatus.succeeded,
            Payment.risk_score.is_not(None),
            ~Payment.is_deleted,
        )
        result = await self.session.execute(statement)
        row = result.one()
        p50 = int(row[0]) if row[0] is not None else None
        p90 = int(row[1]) if row[1] is not None else None
        return p50, p90

    async def get_refund_stats(self, organization_id: UUID) -> tuple[int, int]:
        """Returns (refunded_orders_count, refund_amount_cents)."""
        statement = (
            select(
                func.count(func.distinct(Refund.order_id)),
                func.coalesce(-func.sum(Transaction.amount), 0),
            )
            .outerjoin(
                Transaction,
                onclause=(Transaction.refund_id == Refund.id)
                & (Transaction.type == TransactionType.refund),
            )
            .where(
                Refund.organization_id == organization_id,
                Refund.status == RefundStatus.succeeded,
            )
        )
        result = await self.session.execute(statement)
        row = result.one()
        return row[0], row[1]

    async def get_dispute_stats(self, organization_id: UUID) -> tuple[int, int]:
        """Returns (dispute_count, dispute_amount_cents).

        Only counts actual disputes. ChargebackStop alerts (``prevented`` and
        ``early_warning``) are reported separately by `get_chargeback_stop_stats`.
        """
        return await self._get_dispute_stats(
            organization_id, DisputeStatus.actual_statuses()
        )

    async def get_chargeback_stop_stats(self, organization_id: UUID) -> tuple[int, int]:
        """Returns (chargeback_stop_count, chargeback_stop_amount_cents).

        Disputes that never became real: prevented by ChargebackStop or still
        an early warning.
        """
        return await self._get_dispute_stats(
            organization_id, DisputeStatus.chargeback_stop_statuses()
        )

    async def _get_dispute_stats(
        self, organization_id: UUID, statuses: set[DisputeStatus]
    ) -> tuple[int, int]:
        statement = (
            select(
                func.count(Dispute.id),
                cast(
                    func.round(
                        func.coalesce(
                            func.sum(
                                Dispute.amount
                                * cast(Transaction.amount, Numeric)
                                / func.nullif(Transaction.presentment_amount, 0)
                            ),
                            0,
                        )
                    ),
                    BigInteger,
                ),
            )
            .join(Payment, Payment.id == Dispute.payment_id)
            .outerjoin(
                Transaction,
                onclause=(Transaction.charge_id == Payment.processor_id)
                & (Transaction.type == TransactionType.payment),
            )
            .where(
                Payment.organization_id == organization_id,
                ~Payment.is_deleted,
                Dispute.status.in_(statuses),
                ~Dispute.is_deleted,
            )
        )
        result = await self.session.execute(statement)
        row = result.one()
        return row[0], row[1]

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        statement = select(User).where(User.id == user_id)
        result = await self.session.execute(statement)
        return result.unique().scalar_one_or_none()

    async def get_other_organizations_for_user(
        self, user_id: UUID, exclude_organization_id: UUID
    ) -> list[Organization]:
        statement = (
            select(Organization)
            .join(
                UserOrganization,
                UserOrganization.organization_id == Organization.id,
            )
            .where(
                UserOrganization.user_id == user_id,
                Organization.id != exclude_organization_id,
                ~Organization.is_deleted,
            )
            .options(joinedload(Organization.review))
        )
        result = await self.session.execute(statement)
        return list(result.scalars().unique().all())

    async def save_review_decision(
        self,
        *,
        organization_id: UUID,
        actor_type: ActorType,
        decision: DecisionType,
        review_context: ReviewContext,
        agent_review_id: UUID | None = None,
        backoffice_reviewer: BackofficeUser | None = None,
        verdict: ReviewVerdict | None = None,
        risk_score: float | None = None,
        reason: str | None = None,
        violated_aup_section: AUPSection | None = None,
        is_current: bool = True,
    ) -> OrganizationReviewFeedback:
        """Record a review decision (agent or human)."""
        feedback = OrganizationReviewFeedback(
            backoffice_reviewer=backoffice_reviewer,
            organization_id=organization_id,
            actor_type=actor_type,
            decision=decision,
            review_context=review_context,
            verdict=verdict,
            risk_score=risk_score,
            reason=reason,
            violated_aup_section=violated_aup_section,
            is_current=is_current,
            agent_review_id=agent_review_id,
        )
        self.session.add(feedback)
        return feedback

    async def record_human_decision(
        self,
        *,
        organization_id: UUID,
        backoffice_reviewer: BackofficeUser,
        decision: DecisionType,
        review_context: ReviewContext | None = None,
        reason: str | None = None,
        violated_aup_section: AUPSection | None = None,
    ) -> OrganizationReviewFeedback:
        """Record a human review decision with full context from the latest agent review.

        Looks up the latest agent review for the organization, derives the
        review_context from the agent review's review_type (falling back to
        "manual"), deactivates any previous current decision, and saves the
        new one as current.

        If review_context is explicitly provided it takes precedence (e.g. "appeal").
        """
        agent_review = await self.get_latest_agent_review(organization_id)

        verdict: ReviewVerdict | None = None
        risk_score: float | None = None
        agent_review_id: UUID | None = None
        derived_context = review_context or ReviewContext.MANUAL

        if agent_review is not None:
            agent_review_id = agent_review.id
            parsed = agent_review.parsed_report
            verdict = parsed.report.verdict
            risk_score = parsed.report.overall_risk_score

            if review_context is None:
                try:
                    derived_context = ReviewContext(parsed.review_type)
                except ValueError, KeyError:
                    derived_context = ReviewContext.MANUAL

        await self.deactivate_current_decisions(organization_id)
        return await self.save_review_decision(
            organization_id=organization_id,
            actor_type=ActorType.HUMAN,
            backoffice_reviewer=backoffice_reviewer,
            decision=decision,
            review_context=derived_context,
            agent_review_id=agent_review_id,
            verdict=verdict,
            risk_score=risk_score,
            reason=reason,
            violated_aup_section=violated_aup_section,
        )

    async def record_agent_decision(
        self,
        *,
        organization_id: UUID,
        agent_review_id: UUID,
        decision: DecisionType,
        review_context: ReviewContext,
        verdict: ReviewVerdict,
        risk_score: float | None = None,
    ) -> OrganizationReviewFeedback:
        """Record an automated agent decision.

        Deactivates any previous current decision and saves the new one as current.
        """
        await self.deactivate_current_decisions(organization_id)
        return await self.save_review_decision(
            organization_id=organization_id,
            actor_type=ActorType.AGENT,
            decision=decision,
            review_context=review_context,
            agent_review_id=agent_review_id,
            verdict=verdict,
            risk_score=risk_score,
        )

    async def get_current_decision(
        self, organization_id: UUID
    ) -> OrganizationReviewFeedback | None:
        """Get the current (most recent active) decision for an organization."""
        statement = select(OrganizationReviewFeedback).where(
            OrganizationReviewFeedback.organization_id == organization_id,
            OrganizationReviewFeedback.is_current.is_(True),
            OrganizationReviewFeedback.deleted_at.is_(None),
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def deactivate_current_decisions(self, organization_id: UUID) -> None:
        """Set is_current=false for all current decisions of an organization."""
        statement = (
            update(OrganizationReviewFeedback)
            .where(
                OrganizationReviewFeedback.organization_id == organization_id,
                OrganizationReviewFeedback.is_current.is_(True),
                OrganizationReviewFeedback.deleted_at.is_(None),
            )
            .values(is_current=False)
        )
        await self.session.execute(statement)

    async def get_latest_human_feedback(
        self, agent_review_id: UUID
    ) -> OrganizationReviewFeedback | None:
        statement = (
            select(OrganizationReviewFeedback)
            .where(
                OrganizationReviewFeedback.agent_review_id == agent_review_id,
                OrganizationReviewFeedback.actor_type == ActorType.HUMAN,
                OrganizationReviewFeedback.deleted_at.is_(None),
            )
            .order_by(OrganizationReviewFeedback.created_at.desc())
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def get_feedback_history(
        self, organization_id: UUID
    ) -> list[OrganizationReviewFeedback]:
        """Get all feedback records for an organization, with linked agent reviews.

        Returns entries ordered by creation time (oldest first) so the prompt
        shows the chronological review trail.
        """
        statement = (
            select(OrganizationReviewFeedback)
            .where(
                OrganizationReviewFeedback.organization_id == organization_id,
                OrganizationReviewFeedback.deleted_at.is_(None),
            )
            .options(
                joinedload(OrganizationReviewFeedback.agent_review),
                joinedload(OrganizationReviewFeedback.backoffice_reviewer),
            )
            .order_by(OrganizationReviewFeedback.created_at.asc())
        )
        result = await self.session.execute(statement)
        return list(result.scalars().unique().all())

    async def get_checkout_return_urls(
        self, organization_id: UUID, *, months: int = 3
    ) -> list[str]:
        """Get distinct non-null return URLs from recent checkouts.

        Uses SELECT DISTINCT on just the return_url column to avoid loading
        full checkout rows from this large table. The organization_id index
        keeps this efficient. Only looks at checkouts from the last *months*
        months to bound the scan on high-volume organizations.
        """
        cutoff = utc_now() - timedelta(days=months * 30)
        statement = (
            select(NotNullable(Checkout.return_url))
            .where(
                Checkout.organization_id == organization_id,
                Checkout.return_url.is_not(None),
                ~Checkout.is_deleted,
                Checkout.created_at >= cutoff,
            )
            .distinct()
        )
        result = await self.session.execute(statement)
        return [row[0] for row in result.all()]

    async def get_checkout_success_urls(
        self, organization_id: UUID, *, months: int = 3
    ) -> list[str]:
        """Get distinct non-null success URLs from recent checkouts.

        Mirrors get_checkout_return_urls but for the success_url column.
        Captures success URLs set on API-created checkouts, which are not
        covered by CheckoutLink success URLs.
        """
        cutoff = utc_now() - timedelta(days=months * 30)
        statement = (
            select(NotNullable(Checkout._success_url))
            .where(
                Checkout.organization_id == organization_id,
                Checkout._success_url.is_not(None),
                ~Checkout.is_deleted,
                Checkout.created_at >= cutoff,
            )
            .distinct()
        )
        result = await self.session.execute(statement)
        return [row[0] for row in result.all()]

    async def get_checkout_links_with_benefits(
        self, organization_id: UUID
    ) -> list[CheckoutLink]:
        """Get checkout links with eagerly loaded products and their benefits."""
        statement = (
            select(CheckoutLink)
            .where(
                CheckoutLink.organization_id == organization_id,
                ~CheckoutLink.is_deleted,
            )
            .options(
                selectinload(CheckoutLink.checkout_link_products)
                .joinedload(CheckoutLinkProduct.product)
                .selectinload(Product.product_benefits)
            )
        )
        result = await self.session.execute(statement)
        return list(result.scalars().unique().all())

    async def get_api_key_count(self, organization_id: UUID) -> int:
        """Count organization access tokens."""
        statement = select(func.count(OrganizationAccessToken.id)).where(
            OrganizationAccessToken.organization_id == organization_id,
            ~OrganizationAccessToken.is_deleted,
        )
        result = await self.session.execute(statement)
        return result.scalar() or 0

    async def get_webhook_endpoints(
        self, organization_id: UUID
    ) -> list[WebhookEndpoint]:
        """Get webhook endpoints for the organization."""
        statement = select(WebhookEndpoint).where(
            WebhookEndpoint.organization_id == organization_id,
            WebhookEndpoint.format != WebhookFormat.mcp,
            ~WebhookEndpoint.is_deleted,
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())


class OrganizationRiskSignalRepository(
    RepositorySoftDeletionIDMixin[OrganizationRiskSignal, UUID],
    RepositorySoftDeletionMixin[OrganizationRiskSignal],
    RepositoryBase[OrganizationRiskSignal],
):
    model = OrganizationRiskSignal

    async def list_by_organization(
        self, organization_id: UUID, *, limit: int = 100
    ) -> list[OrganizationRiskSignal]:
        """Signals for an organization, most recent first, capped at `limit`."""
        statement = (
            self.get_base_statement()
            .where(
                OrganizationRiskSignal.organization_id == organization_id,
                OrganizationRiskSignal.risk_level
                != OrganizationRiskSignal.RiskLevel.UNKNOWN,
            )
            .order_by(OrganizationRiskSignal.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def has_flagged_product_name(
        self, organization_id: UUID, product_id: UUID
    ) -> bool:
        statement = (
            self.get_base_statement()
            .where(
                OrganizationRiskSignal.organization_id == organization_id,
                OrganizationRiskSignal.type.in_(FLAGGED_PRODUCT_NAME_TYPES),
                OrganizationRiskSignal.payload["product_id"].astext == str(product_id),
            )
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalars().first() is not None

    async def list_flagged_product_names(
        self, organization_id: UUID, *, limit: int = 100
    ) -> list[OrganizationRiskSignal]:
        """Name check findings for an organization, most recent first."""
        statement = (
            self.get_base_statement()
            .where(
                OrganizationRiskSignal.organization_id == organization_id,
                OrganizationRiskSignal.type.in_(FLAGGED_PRODUCT_NAME_TYPES),
            )
            .order_by(OrganizationRiskSignal.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def get_by_account_evaluation(
        self, evaluation_id: str
    ) -> OrganizationRiskSignal | None:
        statement = self.get_base_statement().where(
            OrganizationRiskSignal.account_evaluation_id == evaluation_id,
        )
        return await self.get_one_or_none(statement)
