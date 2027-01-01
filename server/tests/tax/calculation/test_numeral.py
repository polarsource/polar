import json
import uuid
from datetime import UTC, datetime
from unittest.mock import Mock

import httpx2
import pytest
from pytest_mock import MockerFixture

from polar.config import Environment, settings
from polar.enums import TaxBehavior
from polar.kit.address import Address, CountryAlpha2
from polar.tax.calculation import TaxCode
from polar.tax.calculation.base import (
    CalculationExpiredError,
    InvalidTaxIDError,
    TaxabilityReason,
    TaxCalculationLogicalError,
    TaxCalculationTechnicalError,
    TaxRecordError,
    UnsupportedCountryError,
)
from polar.tax.calculation.numeral import (
    _numeral_jurisdiction_to_breakdown_item,
    numeral_tax_service,
)
from polar.tax.tax_id import TaxIDFormat


@pytest.fixture
def sample_address() -> Address:
    return Address(
        line1="123 Main St",
        line2=None,
        postal_code="75763",
        city="Frankston",
        state="US-TX",
        country=CountryAlpha2("US"),
    )


@pytest.mark.anyio
class TestNumeralCalculateTax:
    @pytest.mark.parametrize(
        ("note", "customer_exempt", "tax_ids", "expected_reason"),
        [
            (
                "no_collection_exempt_customer",
                False,
                [],
                TaxabilityReason.customer_exempt,
            ),
            (
                "b2b_reverse_charge",
                False,
                [("FR40303265045", TaxIDFormat.eu_vat)],
                TaxabilityReason.reverse_charge,
            ),
            ("b2b reverse charge", False, [], TaxabilityReason.reverse_charge),
            (
                "no_collection",
                False,
                [("911144442", TaxIDFormat.us_ein)],
                TaxabilityReason.not_collecting,
            ),
            ("", True, [], TaxabilityReason.customer_exempt),
            ("", False, [], TaxabilityReason.standard_rated),
        ],
    )
    async def test_taxability_reason(
        self,
        sample_address: Address,
        http_mocks: dict[tuple[str, str], Mock],
        note: str,
        customer_exempt: bool,
        tax_ids: list[tuple[str, TaxIDFormat]],
        expected_reason: TaxabilityReason,
    ) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "taxcalc_123",
                    "object": "tax.calculation",
                    "customer_currency_code": "USD",
                    "tax_included_in_amount": False,
                    "total_tax_amount": 0,
                    "total_amount_excluding_tax": 100_00,
                    "total_amount_including_tax": 100_00,
                    "effective_tax_rate": 0,
                    "line_items": [
                        {
                            "product": {"reference_product_id": "prod_123"},
                            "tax_jurisdictions": [
                                {
                                    "tax_rate": 0,
                                    "rate_type": "VAT",
                                    "fee_amount": 0,
                                    "tax_due_decimal": 0,
                                    "tax_authority_name": "FR",
                                    "tax_authority_type": "Country",
                                    "tax_type": "VAT",
                                    "note": note,
                                }
                            ],
                        }
                    ],
                },
            )
        )

        result = await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="usd",
            amount=100_00,
            tax_behavior=TaxBehavior.exclusive,
            tax_code=TaxCode.general_electronically_supplied_services,
            address=sample_address,
            tax_ids=tax_ids,
            customer_exempt=customer_exempt,
        )

        assert result["tax_breakdown"][0]["taxability_reason"] == expected_reason
        assert result["tax_breakdown"][0]["display_name"] == "VAT"
        assert result["tax_breakdown"][0]["subdivision"] is None
        request = route.call_args.args[0]
        assert request.headers["X-API-Version"] == "2026-11-01"
        payload = json.loads(request.content)
        assert payload["customer"]["tax_ids"] == [
            {"type": format, "value": value} for value, format in tax_ids
        ]
        assert payload["customer"]["type"] == ("BUSINESS" if tax_ids else "CONSUMER")
        assert payload["order_details"]["line_items"][0]["product_category"] == (
            "EXEMPT" if customer_exempt else "SAAS_GENERAL"
        )

    @pytest.mark.parametrize(
        ("environment", "expected"),
        [
            (Environment.sandbox, True),
            (Environment.test, False),
            (Environment.production, False),
        ],
    )
    async def test_skip_tax_id_validation(
        self,
        sample_address: Address,
        http_mocks: dict[tuple[str, str], Mock],
        mocker: MockerFixture,
        environment: Environment,
        expected: bool,
    ) -> None:
        mocker.patch.object(settings, "ENV", environment)
        route = http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "taxcalc_123",
                    "total_tax_amount": 0,
                    "line_items": [{"tax_jurisdictions": []}],
                },
            )
        )

        await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="usd",
            amount=100_00,
            tax_behavior=TaxBehavior.exclusive,
            tax_code=TaxCode.general_electronically_supplied_services,
            address=sample_address,
            tax_ids=[("FR40303265045", TaxIDFormat.eu_vat)],
            customer_exempt=False,
        )

        payload = json.loads(route.call_args.args[0].content)
        assert payload["customer"]["skip_tax_id_validation"] is expected

    @pytest.mark.parametrize(
        "rate_type",
        [
            "general state sales tax",
            "GENERAL STATE SALES TAX",
            "SINGLE_ARTICLE STATE SALES TAX",
        ],
    )
    async def test_inclusive(
        self,
        sample_address: Address,
        http_mocks: dict[tuple[str, str], Mock],
        rate_type: str,
    ) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "taxcalc_123",
                    "object": "tax_calculation",
                    "customer_currency_code": "USD",
                    "tax_included_in_amount": False,
                    "total_tax_amount": 16_67,
                    "total_amount_excluding_tax": 83_33,
                    "total_amount_including_tax": 100_00,
                    "line_items": [
                        {
                            "product": {
                                "reference_product_id": "prod_123",
                            },
                            "tax_jurisdictions": [
                                {
                                    "tax_rate": 0.2,
                                    "rate_type": rate_type,
                                    "fee_amount": 0,
                                    "tax_due_decimal": 16_67,
                                    "tax_authority_name": "Texas",
                                    "tax_authority_type": "",
                                    "tax_type": "SALES",
                                    "note": "",
                                },
                            ],
                        }
                    ],
                },
            )
        )

        result = await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="usd",
            amount=100_00,
            tax_behavior=TaxBehavior.inclusive,
            tax_code=TaxCode.live_online_seminar,
            address=sample_address,
            tax_ids=[],
            customer_exempt=False,
        )

        assert result["amount"] == 16_67
        assert result["tax_breakdown"] == [
            {
                "rate_type": "percentage",
                "rate": 0.2,
                "display_name": "Sales Tax",
                "country": CountryAlpha2("US"),
                "state": "TX",
                "subdivision": None,
                "amount": 16_67,
                "taxability_reason": TaxabilityReason.standard_rated,
            }
        ]
        assert result["processor_id"] == "taxcalc_123"
        assert result["tax_behavior"] == TaxBehavior.inclusive
        payload = json.loads(route.call_args.args[0].content)
        assert (
            payload["order_details"]["line_items"][0]["product_category"]
            == "WEB_BASED_SEMINAR"
        )

    async def test_multiple_breakdown(
        self, sample_address: Address, http_mocks: dict[tuple[str, str], Mock]
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "taxcalc_123",
                    "object": "tax_calculation",
                    "customer_currency_code": "USD",
                    "tax_included_in_amount": False,
                    "total_tax_amount": 813,
                    "total_amount_excluding_tax": 100_00,
                    "total_amount_including_tax": 108_13,
                    "line_items": [
                        {
                            "product": {
                                "reference_product_id": "prod_123",
                            },
                            "tax_jurisdictions": [
                                {
                                    "tax_rate": 0.0625,
                                    "rate_type": "general state sales tax",
                                    "fee_amount": 0,
                                    "tax_due_decimal": 625,
                                    "tax_authority_name": "Texas",
                                    "tax_authority_type": "state",
                                    "tax_type": "SALES",
                                    "note": "",
                                },
                                {
                                    "tax_rate": 0.015,
                                    "rate_type": "general county local sales tax",
                                    "fee_amount": 0,
                                    "tax_due_decimal": 150,
                                    "tax_authority_name": "Anderson",
                                    "tax_authority_type": "county",
                                    "tax_type": "SALES",
                                    "note": "",
                                },
                                {
                                    "tax_rate": 0.00375,
                                    "rate_type": "test sales tax",
                                    "fee_amount": 0,
                                    "tax_due_decimal": 38,
                                    "tax_authority_name": "Foobar",
                                    "tax_authority_type": "other",
                                    "tax_type": "SALES",
                                    "note": "",
                                },
                            ],
                        }
                    ],
                },
            )
        )

        result = await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="usd",
            amount=100_00,
            tax_behavior=TaxBehavior.exclusive,
            tax_code=TaxCode.general_electronically_supplied_services,
            address=sample_address,
            tax_ids=[],
            customer_exempt=False,
        )

        assert result["amount"] == 813
        assert result["tax_breakdown"] == [
            {
                "rate_type": "percentage",
                "rate": 0.0625,
                "display_name": "Sales Tax",
                "country": CountryAlpha2("US"),
                "state": "TX",
                "subdivision": None,
                "amount": 625,
                "taxability_reason": TaxabilityReason.standard_rated,
            },
            {
                "rate_type": "percentage",
                "rate": 0.015,
                "display_name": "Sales Tax",
                "country": CountryAlpha2("US"),
                "state": "TX",
                "subdivision": "Anderson",
                "amount": 150,
                "taxability_reason": TaxabilityReason.standard_rated,
            },
            {
                "rate_type": "percentage",
                "rate": 0.00375,
                "display_name": "Sales Tax",
                "country": CountryAlpha2("US"),
                "state": "TX",
                "subdivision": "Foobar",
                "amount": 38,
                "taxability_reason": TaxabilityReason.standard_rated,
            },
        ]
        assert result["processor_id"] == "taxcalc_123"
        assert result["tax_behavior"] == TaxBehavior.exclusive

    @pytest.mark.parametrize(
        (
            "tax_rate",
            "tax_due_decimal",
            "fee_amount",
            "expected_jurisdiction_amount",
            "expected_total_amount",
        ),
        [
            (0.07, 724.9275, 0, 724.9275, 725),
            (0, 0, 50, 50, 50),
            (0.0275, 4400, 0, 4400, 4400),
        ],
    )
    async def test_jurisdiction_amount(
        self,
        sample_address: Address,
        http_mocks: dict[tuple[str, str], Mock],
        tax_rate: float,
        tax_due_decimal: float,
        fee_amount: float,
        expected_jurisdiction_amount: float,
        expected_total_amount: int,
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "taxcalc_123",
                    "total_tax_amount": expected_total_amount,
                    "line_items": [
                        {
                            "tax_jurisdictions": [
                                {
                                    "tax_rate": tax_rate,
                                    "tax_due_decimal": tax_due_decimal,
                                    "fee_amount": fee_amount,
                                    "rate_type": "Sales Tax",
                                    "tax_authority_name": "State Tax",
                                    "tax_authority_type": "STATE",
                                    "tax_type": "SALES",
                                    "note": "",
                                }
                            ]
                        }
                    ],
                },
            )
        )
        result = await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="usd",
            amount=100_0000,
            tax_behavior=TaxBehavior.exclusive,
            tax_code=TaxCode.general_electronically_supplied_services,
            address=sample_address,
            tax_ids=[],
            customer_exempt=False,
        )
        assert result["amount"] == expected_total_amount
        item = result["tax_breakdown"][0]
        assert item["amount"] == expected_jurisdiction_amount
        assert item["rate"] == (None if fee_amount else tax_rate)
        assert item["rate_type"] == ("fixed" if fee_amount else "percentage")

    @pytest.mark.parametrize(
        ("status", "error_type", "expected_error"),
        [
            (400, "ZIP_STATE_MISMATCH", TaxCalculationLogicalError),
            (400, "MALFORMED_ADDRESS", TaxCalculationLogicalError),
            (400, "INVALID_TAX_ID", InvalidTaxIDError),
            (429, "ERROR", TaxCalculationTechnicalError),
            (500, "ERROR", TaxCalculationTechnicalError),
            (400, "ERROR", httpx2.HTTPStatusError),
        ],
    )
    async def test_error(
        self,
        sample_address: Address,
        http_mocks: dict[tuple[str, str], Mock],
        status: int,
        error_type: str,
        expected_error: type[Exception],
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                status, json={"code": status, "type": error_type, "message": "Error"}
            )
        )
        with pytest.raises(expected_error):
            await numeral_tax_service.calculate(
                identifier=uuid.uuid4(),
                currency="usd",
                amount=100_00,
                tax_behavior=TaxBehavior.exclusive,
                tax_code=TaxCode.general_electronically_supplied_services,
                address=sample_address,
                tax_ids=[],
                customer_exempt=False,
            )

    async def test_unsupported_country(
        self, http_mocks: dict[tuple[str, str], Mock]
    ) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/calculations"] = Mock(
            return_value=httpx2.Response(
                400,
                json={"code": 400, "type": "INVALID_COUNTRY_CODE", "message": "Error"},
            )
        )
        result = await numeral_tax_service.calculate(
            identifier=uuid.uuid4(),
            currency="mur",
            amount=100_00,
            tax_behavior=TaxBehavior.exclusive,
            tax_code=TaxCode.general_electronically_supplied_services,
            address=Address(country=CountryAlpha2("MU")),
            tax_ids=[("28392339", TaxIDFormat.mu_tan)],
            customer_exempt=False,
        )
        payload = json.loads(route.call_args.args[0].content)
        assert payload["customer"]["tax_ids"] == []
        assert payload["customer"]["type"] == "BUSINESS"
        assert result["processor_id"] is None
        assert result["amount"] == 0
        assert (
            result["tax_breakdown"][0]["taxability_reason"]
            == TaxabilityReason.not_supported
        )

    @pytest.mark.parametrize(
        (
            "rate_type",
            "authority_type",
            "tax_type",
            "authority_name",
            "expected_subdivision",
            "expected_display_name",
        ),
        [
            ("STANDARD COUNTRY LOCAL VAT TAX", "", "VAT", "FR", None, "VAT"),
            ("GST", "Country", "GST", "SG", None, "GST"),
            (
                "GENERAL COUNTY LOCAL SALES TAX",
                "",
                "SALES",
                "Erie",
                "Erie",
                "Sales Tax",
            ),
            (
                "GENERAL CITY LOCAL USE TAX",
                "",
                "USE",
                "New York",
                "New York",
                "Use Tax",
            ),
            (
                "GENERAL DISTRICT LOCAL SALES TAX",
                "",
                "SALES",
                "Transportation District",
                "Transportation District",
                "Sales Tax",
            ),
        ],
    )
    def test_label_and_subdivision(
        self,
        rate_type: str,
        authority_type: str,
        tax_type: str,
        authority_name: str,
        expected_subdivision: str | None,
        expected_display_name: str,
    ) -> None:
        item = _numeral_jurisdiction_to_breakdown_item(
            {
                "tax_rate": 0.00375,
                "tax_due_decimal": 0.375,
                "fee_amount": 0,
                "rate_type": rate_type,
                "tax_authority_name": authority_name,
                "tax_authority_type": authority_type,
                "tax_type": tax_type,
                "note": "",
            },
            amount=0.375,
            country="US",
            state="NY",
            customer_exempt=False,
        )

        assert item["display_name"] == expected_display_name
        assert item["subdivision"] == expected_subdivision
        assert item["amount"] == 0.375


@pytest.mark.anyio
class TestNumeralRecord:
    async def test_record(self, http_mocks: dict[tuple[str, str], Mock]) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(200, json={"id": "tr_123"})
        )
        assert await numeral_tax_service.record("calc_123", "order_123") == "tr_123"
        assert json.loads(route.call_args.args[0].content) == {
            "calculation_id": "calc_123",
            "reference_order_id": "order_123",
        }

    @pytest.mark.parametrize(
        ("error_type", "expected_error"),
        [("CALCULATION_EXPIRED", CalculationExpiredError), ("ERROR", TaxRecordError)],
    )
    async def test_error(
        self,
        http_mocks: dict[tuple[str, str], Mock],
        error_type: str,
        expected_error: type[Exception],
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(
                400, json={"code": 400, "type": error_type, "message": "Error"}
            )
        )
        if error_type == "CALCULATION_EXPIRED":
            http_mocks["GET", "https://api.numeralhq.com/tax/transactions"] = Mock(
                return_value=httpx2.Response(200, json={"transactions": []})
            )
        with pytest.raises(expected_error):
            await numeral_tax_service.record("calc_123", "order_123")

    @pytest.mark.parametrize(
        "error_type",
        [
            "TRANSACTION_ALREADY_EXISTS",
            "REFERENCE_ORDER_ID_ALREADY_EXISTS",
            "CALCULATION_EXPIRED",
        ],
    )
    async def test_retry_recovers_recorded_transaction(
        self,
        http_mocks: dict[tuple[str, str], Mock],
        error_type: str,
    ) -> None:
        recorded_transaction = {"id": "tr_123"}
        record = http_mocks["POST", "https://api.numeralhq.com/tax/transactions"] = (
            Mock(return_value=httpx2.Response(200))
        )
        record.side_effect = [
            httpx2.Response(200, json=recorded_transaction),
            httpx2.Response(400, json={"type": error_type}),
        ]
        lookup = http_mocks["GET", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(
                200, json={"transactions": [recorded_transaction]}
            )
        )

        first = await numeral_tax_service.record("calc_123", "order_123")
        retry = await numeral_tax_service.record(
            "calc_123" if error_type == "TRANSACTION_ALREADY_EXISTS" else "calc_retry",
            "order_123",
        )

        assert first == retry == "tr_123"
        assert record.call_count == 2
        assert lookup.call_count == 1
        assert dict(lookup.call_args.args[0].url.params) == {
            "reference_order_id": "order_123"
        }

    @pytest.mark.parametrize("transaction_count", [0, 2])
    async def test_duplicate_requires_one_existing_transaction(
        self,
        http_mocks: dict[tuple[str, str], Mock],
        transaction_count: int,
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(
                400, json={"type": "TRANSACTION_ALREADY_EXISTS"}
            )
        )
        http_mocks["GET", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(
                200, json={"transactions": [{"id": "tr_123"}] * transaction_count}
            )
        )
        with pytest.raises(TaxRecordError):
            await numeral_tax_service.record("calc_123", "order_123")

    async def test_lookup_failure_does_not_recalculate(
        self, http_mocks: dict[tuple[str, str], Mock]
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(400, json={"type": "CALCULATION_EXPIRED"})
        )
        http_mocks["GET", "https://api.numeralhq.com/tax/transactions"] = Mock(
            return_value=httpx2.Response(503)
        )
        with pytest.raises(TaxRecordError):
            await numeral_tax_service.record("calc_123", "order_123")


@pytest.mark.anyio
class TestNumeralBackfill:
    @pytest.mark.parametrize(
        ("country", "state", "postal_code", "expected_postal_code"),
        [
            ("CA", "ON", None, "A0A0A0"),
            ("CA", "ON", "M5V 3L9", "M5V 3L9"),
            ("US", "TX", None, ""),
        ],
    )
    async def test_postal_code(
        self,
        http_mocks: dict[tuple[str, str], Mock],
        country: str,
        state: str,
        postal_code: str | None,
        expected_postal_code: str,
    ) -> None:
        route = http_mocks[
            "POST", "https://api.numeralhq.com/tax/manual_line_items"
        ] = Mock(return_value=httpx2.Response(200, json={"line_item_id": "order_123"}))
        result = await numeral_tax_service.backfill(
            amount=599,
            tax_amount=78,
            currency="usd",
            address=Address(
                country=CountryAlpha2(country), state=state, postal_code=postal_code
            ),
            tax_code=TaxCode.general_electronically_supplied_services,
            reference="order_123",
            transaction_date=datetime(2026, 10, 30, tzinfo=UTC),
        )

        assert result == "order_123"
        payload = json.loads(route.call_args.args[0].content)
        assert payload["address_postal_code"] == expected_postal_code
        assert payload["address_province"] == state
        assert payload["line_items"][0]["sales"] == 599
        assert payload["line_items"][0]["total_taxes"] == 78

    @pytest.mark.parametrize(
        ("status", "error_type", "message", "expected_error"),
        [
            (
                400,
                "ERROR",
                "Country code must be one of: US, CA",
                UnsupportedCountryError,
            ),
            (
                400,
                "INVALID_COUNTRY_CODE",
                "Country CR is currently not supported.",
                UnsupportedCountryError,
            ),
            (
                400,
                "ERROR",
                "address_postal_code is required for Canadian addresses",
                httpx2.HTTPStatusError,
            ),
            (
                500,
                "ERROR",
                "Country code must be one of: US, CA",
                httpx2.HTTPStatusError,
            ),
        ],
    )
    async def test_error(
        self,
        http_mocks: dict[tuple[str, str], Mock],
        status: int,
        error_type: str,
        message: str,
        expected_error: type[Exception],
    ) -> None:
        http_mocks["POST", "https://api.numeralhq.com/tax/manual_line_items"] = Mock(
            return_value=httpx2.Response(
                status,
                json={"code": status, "type": error_type, "message": message},
            )
        )
        with pytest.raises(expected_error):
            await numeral_tax_service.backfill(
                amount=1000,
                tax_amount=0,
                currency="usd",
                address=Address(country=CountryAlpha2("CR")),
                tax_code=TaxCode.general_electronically_supplied_services,
                reference="order_123",
                transaction_date=datetime(2026, 10, 11, tzinfo=UTC),
            )


@pytest.mark.anyio
class TestNumeralRevert:
    async def test_reinstate(self, http_mocks: dict[tuple[str, str], Mock]) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/refund_reversals"] = (
            Mock(return_value=httpx2.Response(200, json={"id": "ref_reversal"}))
        )
        assert await numeral_tax_service.reinstate("ref_123")
        assert json.loads(route.call_args.args[0].content) == {"refund_id": "ref_123"}

    async def test_full(self, http_mocks: dict[tuple[str, str], Mock]) -> None:
        route = http_mocks["POST", "https://api.numeralhq.com/tax/refunds"] = Mock(
            return_value=httpx2.Response(200, json={"id": "ref_123"})
        )
        assert await numeral_tax_service.revert("tr_123", "refund_123") == "ref_123"
        assert json.loads(route.call_args.args[0].content) == {
            "transaction_id": "tr_123",
            "type": "full",
        }

    async def test_partial(self, http_mocks: dict[tuple[str, str], Mock]) -> None:
        http_mocks["GET", "https://api.numeralhq.com/tax/transactions/tr_123"] = Mock(
            return_value=httpx2.Response(
                200,
                json={
                    "id": "tr_123",
                    "line_items": [{"product": {"reference_product_id": "prod_123"}}],
                },
            )
        )
        route = http_mocks["POST", "https://api.numeralhq.com/tax/refunds"] = Mock(
            return_value=httpx2.Response(200, json={"id": "ref_123"})
        )
        assert (
            await numeral_tax_service.revert("tr_123", "refund_123", 1200, 200)
            == "ref_123"
        )
        assert json.loads(route.call_args.args[0].content) == {
            "transaction_id": "tr_123",
            "type": "partial",
            "line_items": [
                {
                    "reference_product_id": "prod_123",
                    "quantity": 1,
                    "sales_amount_refunded": -1000,
                    "tax_amount_refunded": -200,
                }
            ],
        }
