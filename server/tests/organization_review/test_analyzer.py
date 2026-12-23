from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx2
import pytest
from pydantic_ai.exceptions import (
    ConcurrencyLimitExceeded,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UserError,
)
from pydantic_ai.models.test import TestModel
from pytest_mock import MockerFixture

from polar.config import settings
from polar.models import OrganizationRiskSignal
from polar.organization_review.analyzer import ReviewAnalyzer, _render_scraped_site
from polar.organization_review.schemas import (
    CheckoutReturnUrlData,
    CheckoutSuccessUrlData,
    DataSnapshot,
    HistoryData,
    IntegrationData,
    OrganizationData,
    PaymentMetrics,
    PayoutAccountData,
    ProductsData,
    ReviewContext,
    RiskSignalData,
    RiskSignalEntry,
    SetupData,
    SupportEmailChange,
    UrlRedirectInfo,
    WebhookEndpointData,
    WebsiteData,
    WebsitePage,
)


def _make_website_data(
    *,
    summary: str | None = None,
    scrape_error: str | None = None,
    pages: list[WebsitePage] | None = None,
    total_pages_succeeded: int = 0,
) -> WebsiteData:
    return WebsiteData(
        base_url="https://example.com/",
        summary=summary,
        scrape_error=scrape_error,
        pages=pages or [],
        total_pages_succeeded=total_pages_succeeded,
    )


class TestRenderScrapedSite:
    def test_renders_source_line(self) -> None:
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(summary="hello", total_pages_succeeded=3),
            empty_message="nothing here",
        )
        assert parts[0] == "Source: https://example.com/ (3 page(s) scraped)"

    def test_wraps_summary_in_untrusted_block(self) -> None:
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(summary="merchant says hi"),
            empty_message="nothing here",
        )
        # Summary lines must be wrapped so the agent treats them as data.
        assert "<untrusted-merchant-content>" in parts
        assert "merchant says hi" in parts
        assert "</untrusted-merchant-content>" in parts
        open_idx = parts.index("<untrusted-merchant-content>")
        close_idx = parts.index("</untrusted-merchant-content>")
        assert open_idx < parts.index("merchant says hi") < close_idx

    def test_renders_scrape_error(self) -> None:
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(scrape_error="timeout after 90s"),
            empty_message="nothing here",
        )
        assert any("Scrape error: timeout after 90s" in p for p in parts)
        # Empty message must NOT appear when we have a scrape error.
        assert "nothing here" not in parts

    def test_empty_message_only_when_no_pages_and_no_error(self) -> None:
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(),
            empty_message="nothing here",
        )
        assert "nothing here" in parts
        assert "<untrusted-merchant-content>" not in parts

    def test_no_empty_message_when_summary_present(self) -> None:
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(summary="merchant says hi"),
            empty_message="nothing here",
        )
        assert "nothing here" not in parts

    def test_no_empty_message_when_pages_present_but_no_summary(self) -> None:
        """Pages without summary shouldn't trigger the empty fallback either."""
        page = WebsitePage(url="https://example.com/", content="some content")
        parts: list[str] = []
        _render_scraped_site(
            parts,
            _make_website_data(pages=[page], total_pages_succeeded=1),
            empty_message="nothing here",
        )
        assert "nothing here" not in parts


def _minimal_snapshot() -> DataSnapshot:
    return DataSnapshot(
        context=ReviewContext.SUBMISSION,
        organization=OrganizationData(name="Test Org", slug="test-org"),
        products=ProductsData(),
        account=PayoutAccountData(),
        metrics=PaymentMetrics(),
        history=HistoryData(),
        collected_at=datetime.now(UTC),
    )


@pytest.fixture
def review_analyzer(mocker: MockerFixture) -> ReviewAnalyzer:
    # Stub the gateway model so the agent builds without real gateway creds.
    mocker.patch.object(
        settings,
        "get_pydantic_gateway_model",
        return_value=(TestModel(), "openai", "gpt-test"),
    )
    return ReviewAnalyzer()


class TestInit:
    def test_defaults_to_organization_review_model(self, mocker: MockerFixture) -> None:
        get_model = mocker.patch.object(
            settings,
            "get_pydantic_gateway_model",
            return_value=(TestModel(), "openai", "gpt-6.1-sol"),
        )

        ReviewAnalyzer()

        get_model.assert_called_once_with(
            settings.PYDANTIC_AI_GATEWAY_ORGANIZATION_REVIEW_MODEL
        )

    @pytest.mark.parametrize(
        ("model_name", "expected_settings"),
        [
            ("gpt-6.1-sol", {}),
            ("gpt-5.5", {}),
            ("gpt-4o", {"temperature": 0}),
        ],
    )
    def test_temperature_for_model(
        self,
        mocker: MockerFixture,
        model_name: str,
        expected_settings: dict[str, int],
    ) -> None:
        mocker.patch.object(
            settings,
            "get_pydantic_gateway_model",
            return_value=(TestModel(), "openai", model_name),
        )

        analyzer = ReviewAnalyzer()

        assert analyzer.agent.model_settings == expected_settings


def _stub_analyzer_io(
    mocker: MockerFixture,
    review_analyzer: ReviewAnalyzer,
    run_side_effect: BaseException,
) -> None:
    """Patch the heavy I/O around `analyze` so a test can target just the
    exception-handling path: prompt building, AUP file read, and the LLM
    agent call. The mocked `agent.run` raises `run_side_effect`.
    """
    mocker.patch.object(review_analyzer, "_build_prompt", return_value="test-prompt")
    mocker.patch(
        "polar.organization_review.analyzer.fetch_policy_content",
        new=AsyncMock(return_value="test-policy"),
    )
    mocker.patch.object(
        review_analyzer.agent,
        "run",
        new=AsyncMock(side_effect=run_side_effect),
    )


class TestBuildPromptWebsiteUnavailable:
    @pytest.mark.parametrize(
        "website",
        [
            pytest.param(
                _make_website_data(summary="The site returned HTTP 503."),
                id="no_page_loaded",
            ),
            pytest.param(
                _make_website_data(
                    pages=[WebsitePage(url="https://example.com/", content="")]
                ),
                id="empty_page",
            ),
            pytest.param(
                _make_website_data(scrape_error="Overall timeout after 90s"),
                id="timeout",
            ),
        ],
    )
    def test_marked_as_high_risk(
        self, review_analyzer: ReviewAnalyzer, website: WebsiteData
    ) -> None:
        snapshot = _minimal_snapshot().model_copy(update={"website": website})

        prompt = review_analyzer._build_prompt(snapshot)

        assert "WEBSITE UNAVAILABLE" in prompt
        assert "HIGH risk" in prompt

    @pytest.mark.parametrize(
        ("metrics", "expected"),
        [
            pytest.param(
                PaymentMetrics(total_payments=2, succeeded_payments=1),
                "so the verdict is DENY",
                id="with_sales",
            ),
            pytest.param(
                PaymentMetrics(total_payments=1, succeeded_payments=0),
                "do not deny for this alone",
                id="only_failed_payments",
            ),
            pytest.param(
                PaymentMetrics(), "do not deny for this alone", id="no_payments"
            ),
        ],
    )
    def test_denies_only_with_sales(
        self, review_analyzer: ReviewAnalyzer, metrics: PaymentMetrics, expected: str
    ) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={"website": _make_website_data(), "metrics": metrics}
        )

        assert expected in review_analyzer._build_prompt(snapshot)

    def test_not_marked_when_content_was_read(
        self, review_analyzer: ReviewAnalyzer
    ) -> None:
        website = _make_website_data(summary="Sells fonts", total_pages_succeeded=1)
        snapshot = _minimal_snapshot().model_copy(update={"website": website})

        assert "WEBSITE UNAVAILABLE" not in review_analyzer._build_prompt(snapshot)

    def test_not_marked_when_check_failed_on_our_side(
        self, review_analyzer: ReviewAnalyzer
    ) -> None:
        website = WebsiteData(
            base_url="https://example.com",
            scrape_error="gateway down",
            collector_failed=True,
        )
        snapshot = _minimal_snapshot().model_copy(update={"website": website})

        prompt = review_analyzer._build_prompt(snapshot)

        assert "WEBSITE UNAVAILABLE" not in prompt
        assert "failed on our side" in prompt


class TestBuildPromptRiskSignals:
    def test_no_section_without_signals(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(_minimal_snapshot())
        assert "## Risk Signals" not in prompt

    def test_renders_signals(self, review_analyzer: ReviewAnalyzer) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={
                "risk_signals": RiskSignalData(
                    entries=[
                        RiskSignalEntry(
                            source=OrganizationRiskSignal.Source.STRIPE,
                            type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
                            risk_level=OrganizationRiskSignal.RiskLevel.ELEVATED,
                            description="Indicators: suspicious_content",
                            created_at=datetime(2026, 7, 1, tzinfo=UTC),
                        ),
                        RiskSignalEntry(
                            source=OrganizationRiskSignal.Source.STRIPE,
                            type=OrganizationRiskSignal.Type.FRAUDULENT_MERCHANT,
                            risk_level=OrganizationRiskSignal.RiskLevel.HIGHEST,
                            created_at=datetime(2026, 6, 15, tzinfo=UTC),
                        ),
                    ]
                )
            }
        )

        prompt = review_analyzer._build_prompt(snapshot)

        assert "## Risk Signals" in prompt
        assert (
            "- [2026-07-01] stripe: fraudulent_website (risk level: elevated)" in prompt
        )
        assert "  Details: Indicators: suspicious_content" in prompt
        assert (
            "- [2026-06-15] stripe: fraudulent_merchant (risk level: highest)" in prompt
        )
        # Highest severity sorts first so a cap never drops the worst signals.
        assert prompt.index("fraudulent_merchant") < prompt.index(
            "fraudulent_website (risk level: elevated)"
        )
        assert "omitted" not in prompt

    def test_sorts_by_severity(self, review_analyzer: ReviewAnalyzer) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={
                "risk_signals": RiskSignalData(
                    entries=[
                        RiskSignalEntry(
                            source=OrganizationRiskSignal.Source.POLAR,
                            type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
                            risk_level=OrganizationRiskSignal.RiskLevel.NORMAL,
                            created_at=datetime(2026, 7, 2, tzinfo=UTC),
                        ),
                        RiskSignalEntry(
                            source=OrganizationRiskSignal.Source.STRIPE,
                            type=OrganizationRiskSignal.Type.FRAUDULENT_MERCHANT,
                            risk_level=OrganizationRiskSignal.RiskLevel.ELEVATED,
                            created_at=datetime(2026, 7, 1, tzinfo=UTC),
                        ),
                    ]
                )
            }
        )

        prompt = review_analyzer._build_prompt(snapshot)

        assert prompt.index("stripe: fraudulent_merchant") < prompt.index(
            "polar: fraudulent_website"
        )

    def test_caps_signals_and_notes_omission(
        self, review_analyzer: ReviewAnalyzer
    ) -> None:
        entries = [
            RiskSignalEntry(
                source=OrganizationRiskSignal.Source.STRIPE,
                type=OrganizationRiskSignal.Type.FRAUDULENT_WEBSITE,
                risk_level=OrganizationRiskSignal.RiskLevel.ELEVATED,
                created_at=datetime(2026, 7, 1, tzinfo=UTC),
            )
            for _ in range(24)
        ]
        entries.append(
            RiskSignalEntry(
                source=OrganizationRiskSignal.Source.STRIPE,
                type=OrganizationRiskSignal.Type.FRAUDULENT_MERCHANT,
                risk_level=OrganizationRiskSignal.RiskLevel.HIGHEST,
                created_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        )
        snapshot = _minimal_snapshot().model_copy(
            update={"risk_signals": RiskSignalData(entries=entries)}
        )

        prompt = review_analyzer._build_prompt(snapshot)

        # The old 'highest' signal survives the cap because severity sorts first.
        assert "fraudulent_merchant (risk level: highest)" in prompt
        assert "(5 more signal(s) omitted)" in prompt


class TestBuildPromptVerifiedDomains:
    def _snapshot(self, verified_domains: list[str]) -> DataSnapshot:
        return _minimal_snapshot().model_copy(
            update={
                "organization": OrganizationData(
                    name="Test Org", slug="test-org", website="https://www.acme.com"
                ),
                "setup": SetupData(
                    integration=IntegrationData(
                        webhook_endpoints=[
                            WebhookEndpointData(url="https://api.acme.com/hook"),
                            WebhookEndpointData(url="https://panel.example.net/hook"),
                        ],
                        webhook_domains=["api.acme.com", "panel.example.net"],
                    )
                ),
                "verified_domains": verified_domains,
            }
        )

    def test_not_verified(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(self._snapshot([]))

        assert "verified via DNS" not in prompt

    def test_verified(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(self._snapshot(["acme.com"]))

        assert (
            "Website: https://www.acme.com "
            "(domain verified via DNS by this organization)"
        ) in prompt
        assert (
            "Webhook Domains: api.acme.com "
            "(domain verified via DNS by this organization), panel.example.net\n"
        ) in prompt

    def test_verified_subdomain_does_not_cover_parent(
        self, review_analyzer: ReviewAnalyzer
    ) -> None:
        prompt = review_analyzer._build_prompt(self._snapshot(["api.acme.com"]))

        assert "Website: https://www.acme.com\n" in prompt
        assert (
            "Webhook Domains: api.acme.com "
            "(domain verified via DNS by this organization), panel.example.net\n"
        ) in prompt

    def test_verified_host_with_port(self, review_analyzer: ReviewAnalyzer) -> None:
        snapshot = self._snapshot(["acme.com"])
        snapshot.setup.integration.webhook_domains = ["api.acme.com:8443"]

        prompt = review_analyzer._build_prompt(snapshot)

        assert (
            "Webhook Domains: api.acme.com:8443 "
            "(domain verified via DNS by this organization)\n"
        ) in prompt


class TestBuildPromptRedirects:
    def test_renders_intermediate_hops(self, review_analyzer: ReviewAnalyzer) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={
                "setup": SetupData(
                    checkout_success_urls=CheckoutSuccessUrlData(
                        unique_urls=["https://api.shop.com/success"],
                        domains=["api.shop.com"],
                        redirect_results=[
                            UrlRedirectInfo(
                                original_url="https://api.shop.com/success",
                                final_url="https://shop.com/",
                                final_domain="shop.com",
                                hops=["https://bad-site.com/"],
                                redirected=True,
                            )
                        ],
                    )
                )
            }
        )

        prompt = review_analyzer._build_prompt(snapshot)

        assert "SUCCESS URL REDIRECT DETECTED" in prompt
        assert (
            "  - https://api.shop.com/success → https://bad-site.com/ → "
            "REDIRECTS TO: https://shop.com/ (domain: shop.com)"
        ) in prompt


class TestBuildPromptCheckoutUrlDomains:
    def test_annotates_known_service_domains(
        self, review_analyzer: ReviewAnalyzer
    ) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={
                "setup": SetupData(
                    checkout_success_urls=CheckoutSuccessUrlData(
                        unique_urls=[
                            "https://gptuncensored.ai/",
                            "https://script.google.com/success",
                        ],
                        domains=["gptuncensored.ai", "script.google.com"],
                    ),
                    checkout_return_urls=CheckoutReturnUrlData(
                        unique_urls=["https://discord.com/return"],
                        domains=["discord.com"],
                    ),
                )
            }
        )

        prompt = review_analyzer._build_prompt(snapshot)

        assert (
            "Success URL Domains: gptuncensored.ai, script.google.com (known service)"
        ) in prompt
        assert "Return URL Domains: discord.com (known service)" in prompt


class TestBuildPromptCheckoutUrlHosts:
    def test_no_section_without_hosts(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(_minimal_snapshot())
        assert "## Checkout URL Host Content" not in prompt

    def test_renders_each_host(self, review_analyzer: ReviewAnalyzer) -> None:
        snapshot = _minimal_snapshot().model_copy(
            update={
                "setup": SetupData(
                    checkout_url_hosts=[
                        _make_website_data(summary="sells streaming subscriptions"),
                        WebsiteData(
                            base_url="https://other.com/", scrape_error="timeout"
                        ),
                    ]
                )
            }
        )

        prompt = review_analyzer._build_prompt(snapshot)

        assert "## Checkout URL Host Content" in prompt
        assert "sells streaming subscriptions" in prompt
        assert "Source: https://other.com/ (0 page(s) scraped)" in prompt
        assert "Scrape error: timeout" in prompt


@pytest.mark.anyio
class TestAnalyzeReraisesOnError:
    """ReviewAnalyzer re-raises every non-timeout failure so the Dramatiq
    actor retries it and Sentry captures the final failure. Persisting a
    synthetic DENY here would silently block merchants either on transient
    gateway outages or on deterministic bugs (config/programming errors).
    """

    @pytest.mark.parametrize(
        "exc",
        [
            # Transient classes
            ModelHTTPError(
                status_code=429,
                model_name="gpt-5.5",
                body={"message": "rate limited"},
            ),
            ModelHTTPError(
                status_code=503,
                model_name="gpt-5.5",
                body={"message": "service unavailable"},
            ),
            httpx2.ConnectError("connection refused"),
            httpx2.ReadTimeout("upstream slow"),
            UnexpectedModelBehavior("output schema violation"),
            ConcurrencyLimitExceeded("backpressure"),
            # Per-run timeout (asyncio.wait_for raises TimeoutError)
            TimeoutError("analysis exceeded 60s"),
            # Deterministic classes (config / programming bugs)
            UserError("invalid tool registration"),
            AttributeError("'NoneType' object has no attribute 'output'"),
            ValueError("bad usage shape"),
        ],
        ids=[
            "model_http_error_429",
            "model_http_error_503",
            "httpx_connect_error",
            "httpx_read_timeout",
            "unexpected_model_behavior",
            "concurrency_limit_exceeded",
            "timeout_error",
            "user_error",
            "attribute_error",
            "value_error",
        ],
    )
    async def test_reraises(
        self,
        mocker: MockerFixture,
        review_analyzer: ReviewAnalyzer,
        exc: BaseException,
    ) -> None:
        _stub_analyzer_io(mocker, review_analyzer, exc)

        with pytest.raises(type(exc)):
            await review_analyzer.analyze(
                _minimal_snapshot(), context=ReviewContext.SUBMISSION
            )


class TestBuildPromptSupportEmail:
    def _snapshot(
        self,
        *,
        email_verified: bool = False,
        previous_emails: list[SupportEmailChange] | None = None,
    ) -> DataSnapshot:
        return _minimal_snapshot().model_copy(
            update={
                "organization": OrganizationData(
                    name="Test Org",
                    slug="test-org",
                    email="support@acme.com",
                    email_verified=email_verified,
                    previous_emails=previous_emails or [],
                )
            }
        )

    def test_not_verified(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(self._snapshot())

        assert "Org Support Email Domain: acme.com (not verified)" in prompt
        assert "Previous Support Email Domains" not in prompt

    def test_verified_with_history(self, review_analyzer: ReviewAnalyzer) -> None:
        prompt = review_analyzer._build_prompt(
            self._snapshot(
                email_verified=True,
                previous_emails=[
                    SupportEmailChange(
                        domain="gmail.com",
                        replaced_at=datetime(2026, 11, 1, tzinfo=UTC),
                    )
                ],
            )
        )

        assert "Org Support Email Domain: acme.com (verified by code)" in prompt
        assert (
            "Previous Support Email Domains: gmail.com (replaced 2026-11-01)" in prompt
        )
