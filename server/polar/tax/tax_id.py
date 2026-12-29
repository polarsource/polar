import re
from collections.abc import Sequence
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Any, Protocol

import stdnum.ca.bn
import stdnum.cl.rut
import stdnum.cn.uscc
import stdnum.co.nit
import stdnum.cr.cpj
import stdnum.ec.ruc
import stdnum.eg.tn
import stdnum.exceptions
import stdnum.hu.anum
import stdnum.il.idnr
import stdnum.in_.gstin
import stdnum.jp.cn
import stdnum.mk.edb
import stdnum.nz.ird
import stdnum.tr.vkn
import stdnum.tw.ubn
import stdnum.uy.rut
import stdnum.vn.mst
from pydantic import Field
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.types import TypeDecorator
from stdnum import get_cc_module

from polar.exceptions import PolarError

if TYPE_CHECKING:
    from stripe.params._customer_create_params import (
        CustomerCreateParamsTaxIdDatum,
    )


class TaxIDFormat(StrEnum):
    """
    List of supported tax ID formats.

    Ref: https://docs.stripe.com/billing/customer/tax-ids#supported-tax-id
    """

    ad_nrt = "ad_nrt"
    ae_trn = "ae_trn"
    ar_cuit = "ar_cuit"
    au_abn = "au_abn"
    au_arn = "au_arn"
    bg_uic = "bg_uic"
    bh_vat = "bh_vat"
    bo_tin = "bo_tin"
    br_cnpj = "br_cnpj"
    br_cpf = "br_cpf"
    ca_bn = "ca_bn"
    ca_gst_hst = "ca_gst_hst"
    ca_pst_bc = "ca_pst_bc"
    ca_pst_mb = "ca_pst_mb"
    ca_pst_sk = "ca_pst_sk"
    ca_qst = "ca_qst"
    ch_uid = "ch_uid"
    ch_vat = "ch_vat"
    cl_tin = "cl_tin"
    cn_tin = "cn_tin"
    co_nit = "co_nit"
    cr_tin = "cr_tin"
    de_stn = "de_stn"
    do_rcn = "do_rcn"
    ec_ruc = "ec_ruc"
    eg_tin = "eg_tin"
    es_cif = "es_cif"
    eu_oss_vat = "eu_oss_vat"
    eu_vat = "eu_vat"
    gb_vat = "gb_vat"
    ge_vat = "ge_vat"
    hk_br = "hk_br"
    hr_oib = "hr_oib"
    hu_tin = "hu_tin"
    id_npwp = "id_npwp"
    il_vat = "il_vat"
    in_gst = "in_gst"
    is_vat = "is_vat"
    jp_cn = "jp_cn"
    jp_rn = "jp_rn"
    jp_trn = "jp_trn"
    ke_pin = "ke_pin"
    kr_brn = "kr_brn"
    kz_bin = "kz_bin"
    li_uid = "li_uid"
    mk_vat = "mk_vat"
    mx_rfc = "mx_rfc"
    my_frp = "my_frp"
    my_itn = "my_itn"
    my_sst = "my_sst"
    ng_tin = "ng_tin"
    no_vat = "no_vat"
    no_voec = "no_voec"
    nz_gst = "nz_gst"
    om_vat = "om_vat"
    pe_ruc = "pe_ruc"
    ph_tin = "ph_tin"
    ro_tin = "ro_tin"
    rs_pib = "rs_pib"
    ru_inn = "ru_inn"
    ru_kpp = "ru_kpp"
    sa_vat = "sa_vat"
    sg_gst = "sg_gst"
    sg_uen = "sg_uen"
    si_tin = "si_tin"
    sv_nit = "sv_nit"
    th_vat = "th_vat"
    tr_tin = "tr_tin"
    tw_vat = "tw_vat"
    ua_vat = "ua_vat"
    us_ein = "us_ein"
    uy_ruc = "uy_ruc"
    ve_rif = "ve_rif"
    vn_tin = "vn_tin"
    za_vat = "za_vat"

    # Additional tax ID formats used for validation purposes only.
    mu_tan = "mu_tan"

    def is_stripe_supported(self) -> bool:
        """
        Check if the tax ID format is supported by Stripe.

        Returns:
            True if the tax ID format is supported by Stripe, False otherwise.
        """
        return self not in {self.mu_tan}

    def is_numeral_supported(self) -> bool:
        return self not in {self.mu_tan}


COUNTRY_TAX_ID_MAP: dict[str, Sequence[TaxIDFormat]] = {
    "AD": (TaxIDFormat.ad_nrt,),
    "AE": (TaxIDFormat.ae_trn,),
    "AR": (TaxIDFormat.ar_cuit,),
    "AT": (TaxIDFormat.eu_vat,),
    "AU": (TaxIDFormat.au_abn, TaxIDFormat.au_arn),
    "BE": (TaxIDFormat.eu_vat,),
    "BG": (TaxIDFormat.eu_vat,),
    "BH": (TaxIDFormat.bh_vat,),
    "BO": (TaxIDFormat.bo_tin,),
    "BR": (TaxIDFormat.br_cnpj, TaxIDFormat.br_cpf),
    "CA": (
        TaxIDFormat.ca_gst_hst,
        TaxIDFormat.ca_pst_bc,
        TaxIDFormat.ca_pst_mb,
        TaxIDFormat.ca_pst_sk,
        TaxIDFormat.ca_qst,
        TaxIDFormat.ca_bn,
    ),
    "CH": (TaxIDFormat.ch_uid, TaxIDFormat.ch_vat),
    "CL": (TaxIDFormat.cl_tin,),
    "CN": (TaxIDFormat.cn_tin,),
    "CO": (TaxIDFormat.co_nit,),
    "CR": (TaxIDFormat.cr_tin,),
    "CY": (TaxIDFormat.eu_vat,),
    "CZ": (TaxIDFormat.eu_vat,),
    "DE": (TaxIDFormat.eu_vat,),
    "DK": (TaxIDFormat.eu_vat,),
    "DO": (TaxIDFormat.do_rcn,),
    "EC": (TaxIDFormat.ec_ruc,),
    "EE": (TaxIDFormat.eu_vat,),
    "EG": (TaxIDFormat.eg_tin,),
    "ES": (TaxIDFormat.eu_vat,),
    "FI": (TaxIDFormat.eu_vat,),
    "FR": (TaxIDFormat.eu_vat,),
    "GB": (TaxIDFormat.gb_vat,),
    "GE": (TaxIDFormat.ge_vat,),
    "GR": (TaxIDFormat.eu_vat,),
    "HK": (TaxIDFormat.hk_br,),
    "HR": (TaxIDFormat.eu_vat,),
    "HU": (TaxIDFormat.eu_vat, TaxIDFormat.hu_tin),
    "ID": (TaxIDFormat.id_npwp,),
    "IE": (TaxIDFormat.eu_vat,),
    "IL": (TaxIDFormat.il_vat,),
    "IN": (TaxIDFormat.in_gst,),
    "IS": (TaxIDFormat.is_vat,),
    "IT": (TaxIDFormat.eu_vat,),
    "JP": (TaxIDFormat.jp_cn, TaxIDFormat.jp_rn, TaxIDFormat.jp_trn),
    "KE": (TaxIDFormat.ke_pin,),
    "KR": (TaxIDFormat.kr_brn,),
    "KZ": (TaxIDFormat.kz_bin,),
    "LI": (TaxIDFormat.li_uid,),
    "LT": (TaxIDFormat.eu_vat,),
    "LU": (TaxIDFormat.eu_vat,),
    "LV": (TaxIDFormat.eu_vat,),
    "MT": (TaxIDFormat.eu_vat,),
    "MK": (TaxIDFormat.mk_vat,),
    "MU": (TaxIDFormat.mu_tan,),
    "MX": (TaxIDFormat.mx_rfc,),
    "MY": (TaxIDFormat.my_sst,),
    "NG": (TaxIDFormat.ng_tin,),
    "NL": (TaxIDFormat.eu_vat,),
    "NO": (TaxIDFormat.no_vat, TaxIDFormat.no_voec),
    "NZ": (TaxIDFormat.nz_gst,),
    "OM": (TaxIDFormat.om_vat,),
    "PE": (TaxIDFormat.pe_ruc,),
    "PH": (TaxIDFormat.ph_tin,),
    "PL": (TaxIDFormat.eu_vat,),
    "PT": (TaxIDFormat.eu_vat,),
    "RO": (TaxIDFormat.eu_vat,),
    "RS": (TaxIDFormat.rs_pib,),
    "RU": (TaxIDFormat.ru_inn, TaxIDFormat.ru_kpp),
    "SA": (TaxIDFormat.sa_vat,),
    "SE": (TaxIDFormat.eu_vat,),
    "SG": (TaxIDFormat.sg_gst, TaxIDFormat.sg_uen),
    "SI": (TaxIDFormat.eu_vat,),
    "SK": (TaxIDFormat.eu_vat,),
    "SV": (TaxIDFormat.sv_nit,),
    "TH": (TaxIDFormat.th_vat,),
    "TR": (TaxIDFormat.tr_tin,),
    "TW": (TaxIDFormat.tw_vat,),
    "UA": (TaxIDFormat.ua_vat,),
    "US": (TaxIDFormat.us_ein,),
    "UY": (TaxIDFormat.uy_ruc,),
    "VE": (TaxIDFormat.ve_rif,),
    "VN": (TaxIDFormat.vn_tin,),
    "ZA": (TaxIDFormat.za_vat,),
}

TaxID = Annotated[
    tuple[str, TaxIDFormat],
    Field(examples=[("911144442", "us_ein"), ("FR61954506077", "eu_vat")]),
]


class TaxIDError(PolarError): ...


class UnsupportedTaxIDFormat(TaxIDError):
    def __init__(self, tax_id_type: TaxIDFormat) -> None:
        self.tax_id_type = tax_id_type
        super().__init__(f"Tax ID format {tax_id_type} is not supported.")


class IncompatibleTaxIDFormat(TaxIDError):
    def __init__(self, tax_id_type: TaxIDFormat) -> None:
        self.tax_id_type = tax_id_type
        super().__init__(
            f"Tax ID format {tax_id_type} is not compatible with this tax provider."
        )


class InvalidTaxID(TaxIDError):
    def __init__(self, tax_id: str, country: str) -> None:
        self.tax_id = tax_id
        self.country = country
        super().__init__("Invalid tax ID.")


class ValidatorProtocol(Protocol):
    def validate(self, number: str, country: str) -> str: ...


class StdNumValidator(ValidatorProtocol):
    def __init__(self, tax_id_type: TaxIDFormat):
        tax_id_country, tax_id_format = tax_id_type.split("_", 1)
        module = get_cc_module(tax_id_country, tax_id_format)
        if module is None:
            raise UnsupportedTaxIDFormat(tax_id_type)
        self.module = module

    def validate(self, number: str, country: str) -> str:
        try:
            return self.module.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


def _normalize_eu_vat(number: str) -> str:
    if number.startswith("GR"):
        return f"EL{number[2:]}"
    return number


class EUVATValidator(StdNumValidator):
    def __init__(self) -> None:
        super().__init__(TaxIDFormat.eu_vat)

    def validate(self, number: str, country: str) -> str:
        return _normalize_eu_vat(super().validate(number, country))


class CAGSTHSTValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.ca.bn.compact(number)
        if len(number) != 15:
            raise InvalidTaxID(number, country)
        try:
            return stdnum.ca.bn.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class CLTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.cl.rut.compact(number)
        try:
            return stdnum.cl.rut.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class CNTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.cn.uscc.compact(number)
        try:
            return stdnum.cn.uscc.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class CONITValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.co.nit.compact(number)
        try:
            return stdnum.co.nit.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class CRTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.cr.cpj.compact(number)
        try:
            return stdnum.cr.cpj.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


# Structural fallback for company RUCs the SRI issues without a usable módulo-11
# check digit (see ECRUCValidator for the full breakdown). Self-contained so the
# recovery path validates the structure itself rather than trusting stdnum,
# whose checksum we already know to be unreliable for these numbers.
# Upstream: https://github.com/arthurdejong/python-stdnum/issues/497
_EC_RUC_NO_CHECKSUM = re.compile(r"(0[1-9]|1[0-9]|2[0-4]|30)9[0-d]{7}001")


class ECRUCValidator(ValidatorProtocol):
    """Validate Ecuadorian RUC.

    Some valid juridical RUCs (third digit "9") carry no recomputable check
    digit: the SRI issues them without applying the módulo-11 algorithm, so
    stdnum rejects them with InvalidChecksum even though they are active,
    registered companies (e.g. 1793213150001 -> CARNADA S.A.S.).

    When stdnum reports a bad checksum we fall back to validating the structure
    ourselves against _EC_RUC_NO_CHECKSUM, which matches, in order:

    - ``(0[1-9]|1[0-9]|2[0-4]|30)`` -- province code: 01-24 (the 24 provinces)
      or 30 (registered abroad); 25-29 are reserved,
    - ``9`` -- third digit: company/juridical taxpayer,
    - ``[0-d]{7}`` -- 7-digit identifier (the sequential plus the unused check
      digit slot),
    - ``001`` -- establishment: the head office (matriz).

    The pattern only matches companies, so the checksum is forgiven solely for
    them: a natural-person (third digit 0-5, i.e. sole proprietor) or public (6)
    RUC that reaches this fallback fails to match and is rejected.
    """

    def validate(self, number: str, country: str) -> str:
        number = stdnum.ec.ruc.compact(number)
        try:
            return stdnum.ec.ruc.validate(number)
        except stdnum.exceptions.InvalidChecksum as e:
            if _EC_RUC_NO_CHECKSUM.fullmatch(number):
                return number
            raise InvalidTaxID(number, country) from e
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class EGTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.eg.tn.compact(number)
        try:
            return stdnum.eg.tn.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class TRTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.tr.vkn.compact(number)
        try:
            return stdnum.tr.vkn.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class TWVATValidator(ValidatorProtocol):
    # Since April 2023, Taiwan also issues UBN whose weighted digit sum is
    # divisible by 5; stdnum only implements the original divisible-by-10 rule.
    # The seventh digit "7" alternative applies to both rules.
    def validate(self, number: str, country: str) -> str:
        number = stdnum.tw.ubn.compact(number)
        try:
            return stdnum.tw.ubn.validate(number)
        except stdnum.exceptions.InvalidChecksum as e:
            checksum = stdnum.tw.ubn.calc_checksum(number)
            if checksum % 5 == 0 or (number[6] == "7" and (checksum + 1) % 5 == 0):
                return number
            raise InvalidTaxID(number, country) from e
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class UYRUCValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.uy.rut.compact(number)
        try:
            return stdnum.uy.rut.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class INGSTValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.in_.gstin.compact(number)
        try:
            return stdnum.in_.gstin.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class VNTINValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.vn.mst.compact(number)
        try:
            return stdnum.vn.mst.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class AETRNValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        # Remove spaces, dashes, and other common separators
        number = number.replace(" ", "").replace("-", "").replace(".", "").strip()
        # Validate: must be exactly 15 digits
        if len(number) != 15 or not number.isdigit():
            raise InvalidTaxID(number, country)
        return number


class UAVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = re.sub(r"[\s.-]", "", number)
        if re.fullmatch(r"[0-9]{12}", number) is None:
            raise InvalidTaxID(number, country)
        return number


class ILVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.il.idnr.compact(number)
        try:
            return stdnum.il.idnr.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class MKVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.mk.edb.compact(number)
        try:
            return stdnum.mk.edb.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


# NZ GST numbers are IRD numbers. stdnum registers the module under the "vat"
# alias only, so the generic StdNumValidator lookup on ("nz", "gst") finds nothing.
class NZGSTValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.nz.ird.compact(number)
        try:
            return stdnum.nz.ird.validate(number)
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class GEVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = number.replace(" ", "").replace("-", "").replace(".", "").strip()
        if number.upper().startswith("GE"):
            number = number[2:]
        if len(number) not in (9, 11) or not number.isdigit():
            raise InvalidTaxID(number, country)
        return number


class HKBRValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        # Business Registration Number: 8 digits (the trailing check digit is
        # sometimes written in parentheses, e.g. 1234567(8)).
        number = re.sub(r"[\s.()-]", "", number)
        if len(number) != 8 or not number.isdigit():
            raise InvalidTaxID(number, country)
        return number


class MUTANValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        # Remove spaces, dashes, and other common separators
        number = number.replace(" ", "").replace("-", "").replace(".", "").strip()
        # Validate: must be exactly 8 digits
        if len(number) != 8 or not number.isdigit():
            raise InvalidTaxID(number, country)
        # First digit must be 2 or 3
        if number[0] not in ("2", "3"):
            raise InvalidTaxID(number, country)
        return number


class MYSSTValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = re.sub(r"[\s.-]", "", number).upper()
        match = re.fullmatch(r"([A-Z][0-9]{2})([0-9]{4})([0-9]{8})", number)
        if match is None:
            raise InvalidTaxID(number, country)
        return "-".join(match.groups())


class HUTINValidator(ValidatorProtocol):
    # Adószám: 8-digit taxpayer ID, 1-digit VAT code and 2-digit county code.
    def validate(self, number: str, country: str) -> str:
        number = re.sub(r"[\s.-]", "", number)
        match = re.fullmatch(r"([0-9]{8})([1-5])([0-9]{2})", number)
        if match is None or not stdnum.hu.anum.is_valid(match.group(1)):
            raise InvalidTaxID(number, country)
        return "-".join(match.groups())


class ZAVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = number.replace(" ", "").replace("-", "").replace(".", "").strip()
        if re.fullmatch(r"4[0-9]{9}", number) is None:
            raise InvalidTaxID(number, country)
        return number


class PHTINValidator(ValidatorProtocol):
    # BIR TIN: 9 digits followed by a 3-digit branch code. A bare 9-digit TIN
    # refers to the head office, whose branch code is 000.
    def validate(self, number: str, country: str) -> str:
        number = re.sub(r"[\s.-]", "", number)
        if re.fullmatch(r"[0-9]{9}", number) is not None:
            return f"{number}000"
        if re.fullmatch(r"[0-9]{12}", number) is None:
            raise InvalidTaxID(number, country)
        return number


class JPTRNValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = stdnum.jp.cn.compact(number)
        if number[:1] in ("T", "t"):
            number = number[1:]
        try:
            return f"T{stdnum.jp.cn.validate(number)}"
        except stdnum.exceptions.ValidationError as e:
            raise InvalidTaxID(number, country) from e


class SAVATValidator(ValidatorProtocol):
    def validate(self, number: str, country: str) -> str:
        number = re.sub(r"[\s.-]", "", number)
        if re.fullmatch(r"3[0-9]{13}3", number) is None:
            raise InvalidTaxID(number, country)
        return number


def _get_validator(tax_id_type: TaxIDFormat) -> ValidatorProtocol:
    match tax_id_type:
        case TaxIDFormat.ae_trn:
            return AETRNValidator()
        case TaxIDFormat.ca_gst_hst:
            return CAGSTHSTValidator()
        case TaxIDFormat.cl_tin:
            return CLTINValidator()
        case TaxIDFormat.co_nit:
            return CONITValidator()
        case TaxIDFormat.cn_tin:
            return CNTINValidator()
        case TaxIDFormat.cr_tin:
            return CRTINValidator()
        case TaxIDFormat.ec_ruc:
            return ECRUCValidator()
        case TaxIDFormat.eg_tin:
            return EGTINValidator()
        case TaxIDFormat.ge_vat:
            return GEVATValidator()
        case TaxIDFormat.hk_br:
            return HKBRValidator()
        case TaxIDFormat.il_vat:
            return ILVATValidator()
        case TaxIDFormat.mk_vat:
            return MKVATValidator()
        case TaxIDFormat.nz_gst:
            return NZGSTValidator()
        case TaxIDFormat.ph_tin:
            return PHTINValidator()
        case TaxIDFormat.ua_vat:
            return UAVATValidator()
        case TaxIDFormat.tr_tin:
            return TRTINValidator()
        case TaxIDFormat.tw_vat:
            return TWVATValidator()
        case TaxIDFormat.uy_ruc:
            return UYRUCValidator()
        case TaxIDFormat.in_gst:
            return INGSTValidator()
        case TaxIDFormat.vn_tin:
            return VNTINValidator()
        case TaxIDFormat.hu_tin:
            return HUTINValidator()
        case TaxIDFormat.za_vat:
            return ZAVATValidator()
        case TaxIDFormat.my_sst:
            return MYSSTValidator()
        case TaxIDFormat.mu_tan:
            return MUTANValidator()
        case TaxIDFormat.jp_trn:
            return JPTRNValidator()
        case TaxIDFormat.sa_vat:
            return SAVATValidator()
        case TaxIDFormat.eu_vat:
            return EUVATValidator()
        case _:
            return StdNumValidator(tax_id_type)


def validate_tax_id(number: str, country: str) -> TaxID:
    """
    Validate a tax ID for a given country.

    Args:
        number: The tax ID to validate.
        country: The country of the tax ID.

    Returns:
        The validated tax ID and the tax ID format as tuple

    Raises:
        InvalidTaxID: The tax ID is invalid or unsupported.
    """
    try:
        tax_id_types = COUNTRY_TAX_ID_MAP[country]
    except KeyError as e:
        raise InvalidTaxID(number, country) from e
    else:
        for tax_id_type in tax_id_types:
            try:
                validator = _get_validator(tax_id_type)
                return validator.validate(number, country), tax_id_type
            except UnsupportedTaxIDFormat, InvalidTaxID:
                continue
    raise InvalidTaxID(number, country)


def to_stripe_tax_id(value: TaxID) -> CustomerCreateParamsTaxIdDatum:
    """
    Convert a tax ID to the format expected by Stripe.

    Args:
        value: A tuple containing the tax ID and the tax ID type.

    Returns:
        A dictionary containing the tax ID in the format expected by Stripe.

    Raises:
        IncompatibleTaxIDFormat: The tax ID format is not compatible with Stripe.
    """
    tax_id, tax_id_type = value

    if not tax_id_type.is_stripe_supported():
        raise IncompatibleTaxIDFormat(tax_id_type)

    if tax_id_type == TaxIDFormat.mk_vat and not tax_id.startswith("MK"):
        tax_id = f"MK{tax_id}"

    return {
        "type": str(tax_id_type),
        "value": tax_id,
    }


def from_stripe_tax_id(tax_id_type: str, value: str | None) -> TaxID | None:
    if not value:
        return None
    try:
        parsed_type = TaxIDFormat(tax_id_type)
    except ValueError:
        return None
    return (value, parsed_type)


class TaxIDType(TypeDecorator[Any]):
    impl = JSONB(none_as_null=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is not None:
            if not isinstance(value, tuple | list) or len(value) != 2:
                raise TypeError("Invalid tax ID value.")
            return list(value)
        return value

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        if value is not None:
            tax_id, tax_id_type = value
            return (tax_id, TaxIDFormat(tax_id_type))
        return value


__all__ = [
    "InvalidTaxID",
    "TaxID",
    "TaxIDFormat",
    "TaxIDType",
    "UnsupportedTaxIDFormat",
    "from_stripe_tax_id",
    "to_stripe_tax_id",
    "validate_tax_id",
]
