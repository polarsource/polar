import pytest

from polar.tax.tax_id import (
    InvalidTaxID,
    TaxID,
    TaxIDFormat,
    to_stripe_tax_id,
    validate_tax_id,
)


@pytest.mark.parametrize(
    ("number", "country", "expected"),
    [
        (
            "GB980780684",
            "GB",
            (
                "980780684",
                TaxIDFormat.gb_vat,
            ),
        ),
        ("FR61954506077", "FR", ("FR61954506077", TaxIDFormat.eu_vat)),
        ("GR149592838", "GR", ("EL149592838", TaxIDFormat.eu_vat)),
        ("EL149592838", "GR", ("EL149592838", TaxIDFormat.eu_vat)),
        ("gr 149592838", "GR", ("EL149592838", TaxIDFormat.eu_vat)),
        (
            "91-1144442",
            "US",
            ("911144442", TaxIDFormat.us_ein),
        ),
        ("234567899RT0001", "CA", ("234567899RT0001", TaxIDFormat.ca_gst_hst)),
        ("234567899 RT0001", "CA", ("234567899RT0001", TaxIDFormat.ca_gst_hst)),
        ("234567899", "CA", ("234567899", TaxIDFormat.ca_bn)),
        ("12.531.909-2", "CL", ("125319092", TaxIDFormat.cl_tin)),
        ("12531909-2", "CL", ("125319092", TaxIDFormat.cl_tin)),
        # EC RUC: normal juridical / public numbers (pass stdnum checksum)
        ("1792060346001", "EC", ("1792060346001", TaxIDFormat.ec_ruc)),
        ("1792060346-001", "EC", ("1792060346001", TaxIDFormat.ec_ruc)),
        ("1793221293001", "EC", ("1793221293001", TaxIDFormat.ec_ruc)),
        # EC RUC: valid company numbers the SRI issues without a check digit
        # (stdnum raises InvalidChecksum, relaxed for third digit "9").
        # See https://github.com/arthurdejong/python-stdnum/issues/497
        (
            "1793213150001",
            "EC",
            ("1793213150001", TaxIDFormat.ec_ruc),
        ),  # CARNADA S.A.S.
        (
            "0993370026001",
            "EC",
            ("0993370026001", TaxIDFormat.ec_ruc),
        ),  # PONTEDORA S.A.S.
        ("213.123.432-1", "CO", ("2131234321", TaxIDFormat.co_nit)),
        ("213-123-432-1", "CO", ("2131234321", TaxIDFormat.co_nit)),
        ("213 123 432 1", "CO", ("2131234321", TaxIDFormat.co_nit)),
        ("2131234321", "CO", ("2131234321", TaxIDFormat.co_nit)),
        ("800.197.268-4", "CO", ("8001972684", TaxIDFormat.co_nit)),
        # CN TIN: Unified Social Credit Code
        ("91110000600037341L", "CN", ("91110000600037341L", TaxIDFormat.cn_tin)),
        ("9111 0000 6000 3734 1L", "CN", ("91110000600037341L", TaxIDFormat.cn_tin)),
        ("4540536920", "TR", ("4540536920", TaxIDFormat.tr_tin)),
        ("27AAPFU0939F1ZV", "IN", ("27AAPFU0939F1ZV", TaxIDFormat.in_gst)),
        ("0100233488", "VN", ("0100233488", TaxIDFormat.vn_tin)),
        ("104479084600003", "AE", ("104479084600003", TaxIDFormat.ae_trn)),
        ("104 479 084 600 003", "AE", ("104479084600003", TaxIDFormat.ae_trn)),
        ("104-479-084-600-003", "AE", ("104479084600003", TaxIDFormat.ae_trn)),
        ("516179157", "IL", ("516179157", TaxIDFormat.il_vat)),
        ("000000018", "IL", ("000000018", TaxIDFormat.il_vat)),
        ("039337423", "IL", ("039337423", TaxIDFormat.il_vat)),
        ("3933742-3", "IL", ("039337423", TaxIDFormat.il_vat)),
        ("4030000375897", "MK", ("4030000375897", TaxIDFormat.mk_vat)),
        ("MK4057009501106", "MK", ("4057009501106", TaxIDFormat.mk_vat)),
        ("МК 4020990116747", "MK", ("4020990116747", TaxIDFormat.mk_vat)),
        # MY SST: letter, 2 digits, 4 digits (year and month), 8 digits
        ("W10-1808-32000001", "MY", ("W10-1808-32000001", TaxIDFormat.my_sst)),
        ("W10180832000001", "MY", ("W10-1808-32000001", TaxIDFormat.my_sst)),
        ("123456789", "GE", ("123456789", TaxIDFormat.ge_vat)),
        ("GE123456789", "GE", ("123456789", TaxIDFormat.ge_vat)),
        ("ge123456789", "GE", ("123456789", TaxIDFormat.ge_vat)),
        ("123 456 789", "GE", ("123456789", TaxIDFormat.ge_vat)),
        ("123-456-789", "GE", ("123456789", TaxIDFormat.ge_vat)),
        ("12345678901", "GE", ("12345678901", TaxIDFormat.ge_vat)),
        ("GE12345678901", "GE", ("12345678901", TaxIDFormat.ge_vat)),
        ("28392339", "MU", ("28392339", TaxIDFormat.mu_tan)),
        # TW UBN: original rule, weighted digit sum divisible by 10
        ("22099131", "TW", ("22099131", TaxIDFormat.tw_vat)),
        ("04541302", "TW", ("04541302", TaxIDFormat.tw_vat)),
        ("89398777", "TW", ("89398777", TaxIDFormat.tw_vat)),  # 7th digit "7"
        # TW UBN: since April 2023, divisible by 5 is enough
        ("62140097", "TW", ("62140097", TaxIDFormat.tw_vat)),
        ("6214-0097", "TW", ("62140097", TaxIDFormat.tw_vat)),
        ("90000075", "TW", ("90000075", TaxIDFormat.tw_vat)),  # 7th digit "7"
        # EG TIN: 9-digit Tax Registration Number
        ("100531385", "EG", ("100531385", TaxIDFormat.eg_tin)),
        ("100-531-385", "EG", ("100531385", TaxIDFormat.eg_tin)),
        # CR TIN: cédula jurídica (business)
        ("3-101-356876", "CR", ("3101356876", TaxIDFormat.cr_tin)),
        ("3101356876", "CR", ("3101356876", TaxIDFormat.cr_tin)),
        # UY RUT (Stripe calls it uy_ruc, stdnum module is uy.rut)
        ("211003420017", "UY", ("211003420017", TaxIDFormat.uy_ruc)),
        ("21-100342-001-7", "UY", ("211003420017", TaxIDFormat.uy_ruc)),
        ("UY 21 140634 001 1", "UY", ("211406340011", TaxIDFormat.uy_ruc)),
        # UA VAT: 12-digit individual tax number (IPN)
        ("123456789012", "UA", ("123456789012", TaxIDFormat.ua_vat)),
        ("1234 5678 9012", "UA", ("123456789012", TaxIDFormat.ua_vat)),
        # HK BR: 8-digit Business Registration Number
        ("12345678", "HK", ("12345678", TaxIDFormat.hk_br)),
        ("98765432", "HK", ("98765432", TaxIDFormat.hk_br)),
        ("1234567-8", "HK", ("12345678", TaxIDFormat.hk_br)),
        ("1234567(8)", "HK", ("12345678", TaxIDFormat.hk_br)),
        # NZ GST: IRD number, 8 or 9 digits
        ("49098576", "NZ", ("49098576", TaxIDFormat.nz_gst)),
        ("49-098-576", "NZ", ("49098576", TaxIDFormat.nz_gst)),
        ("136410132", "NZ", ("136410132", TaxIDFormat.nz_gst)),
        # ZA VAT: 10 digits starting with 4
        ("4123456789", "ZA", ("4123456789", TaxIDFormat.za_vat)),
        ("412 345 6789", "ZA", ("4123456789", TaxIDFormat.za_vat)),
        # PH TIN: 9-digit TIN plus 3-digit branch code
        ("123456789012", "PH", ("123456789012", TaxIDFormat.ph_tin)),
        ("123-456-789-012", "PH", ("123456789012", TaxIDFormat.ph_tin)),
        ("123 456 789 012", "PH", ("123456789012", TaxIDFormat.ph_tin)),
        ("123456789", "PH", ("123456789000", TaxIDFormat.ph_tin)),
        ("123-456-789", "PH", ("123456789000", TaxIDFormat.ph_tin)),
        # JP TRN: T followed by the 13-digit corporate number
        ("T9234567890123", "JP", ("T9234567890123", TaxIDFormat.jp_trn)),
        ("t9234567890123", "JP", ("T9234567890123", TaxIDFormat.jp_trn)),
        ("T9-2345-6789-0123", "JP", ("T9234567890123", TaxIDFormat.jp_trn)),
        # SA VAT: 15 digits, starting and ending with 3
        ("310122393500003", "SA", ("310122393500003", TaxIDFormat.sa_vat)),
        ("310-122-393-500-003", "SA", ("310122393500003", TaxIDFormat.sa_vat)),
        # HU: EU VAT number, or the domestic tax number (adószám)
        ("HU12892312", "HU", ("HU12892312", TaxIDFormat.eu_vat)),
        ("12892312-2-42", "HU", ("12892312-2-42", TaxIDFormat.hu_tin)),
        ("12892312242", "HU", ("12892312-2-42", TaxIDFormat.hu_tin)),
    ],
)
def test_validate_tax_id_valid(number: str, country: str, expected: TaxID) -> None:
    validated_tax_id = validate_tax_id(number, country)
    assert validated_tax_id == expected


@pytest.mark.parametrize(
    ("number", "country"),
    [
        ("123", "FR"),
        ("FR11111111111", "FR"),
        ("GB980780684", "FR"),
        ("GB980780684", "foo"),
        ("10447908460000A", "AE"),
        ("10447908460000", "AE"),
        ("1044790846000000", "AE"),
        ("12345678", "IL"),
        ("1234567890", "IL"),
        ("123456789", "IL"),
        ("516179150", "IL"),
        ("2131234325", "CO"),  # Wrong check digit
        ("91110000600037341M", "CN"),  # Wrong check character
        ("1714307104001", "EC"),  # natural-person RUC (3rd digit 1), bad checksum
        ("1763154690001", "EC"),  # public RUC (3rd digit 6), bad checksum
        ("1793213150002", "EC"),  # 3rd digit 9 but branch establishment (not 001)
        ("179321315001", "EC"),  # too short
        ("2593213150001", "EC"),  # invalid province code (25)
        ("4030000375890", "MK"),  # Wrong check digit
        ("W1018083200000", "MY"),  # SST number too short
        ("12345678", "GE"),  # Too short
        ("1234567890", "GE"),  # Between supported lengths (10)
        ("123456789012", "GE"),  # Too long
        ("12345678A", "GE"),  # Non-digit
        ("88392339", "MU"),  # Wrong leading digit
        ("62140098", "TW"),  # Wrong check digit under both rules
        ("10053138", "EG"),  # Too short
        ("9999999999", "CR"),  # Invalid CR TIN
        ("1-1000-0001", "CR"),  # cédula física (individual), not accepted
        ("210303670014", "UY"),  # Wrong check digit
        ("12345678901", "UA"),  # Too short
        ("1234567", "HK"),  # Too short (7 digits)
        ("49098577", "NZ"),  # Wrong check digit
        ("1234567", "NZ"),  # Too short (7 digits)
        ("3123456789", "ZA"),  # Does not start with 4
        ("4١٢٣٤٥٦٧٨٩", "ZA"),  # Non-ASCII digits
        ("1234567890", "PH"),  # Between supported lengths (10)
        ("T0234567890123", "JP"),  # Wrong check digit
        ("123456789012345", "SA"),  # Does not start and end with 3
        ("12892313-2-42", "HU"),  # Wrong check digit
    ],
)
def test_validate_tax_id_invalid(number: str, country: str) -> None:
    with pytest.raises(InvalidTaxID):
        validate_tax_id(number, country)


@pytest.mark.parametrize(
    ("tax_id", "expected"),
    [
        (("4030000375897", TaxIDFormat.mk_vat), "MK4030000375897"),
        (("MK4030000375897", TaxIDFormat.mk_vat), "MK4030000375897"),
        (("FR61954506077", TaxIDFormat.eu_vat), "FR61954506077"),
    ],
)
def test_to_stripe_tax_id(tax_id: TaxID, expected: str) -> None:
    assert to_stripe_tax_id(tax_id) == {"type": str(tax_id[1]), "value": expected}
