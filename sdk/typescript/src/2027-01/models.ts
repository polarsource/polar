import type { CustomFieldData, NoConfig, CatalogReference, References } from "../references";

/**
 * AggregationFunction
 */
export type AggregationFunction = "count" | "sum" | "max" | "min" | "avg" | "unique";
/**
 * The API version that'll be used in event payloads.
 */
export type ApiVersion = "2026-04" | "2026-10" | "2027-01";
/**
 * BenefitGrantSortProperty
 */
export type BenefitGrantSortProperty =
  | "created_at"
  | "-created_at"
  | "granted_at"
  | "-granted_at"
  | "revoked_at"
  | "-revoked_at";
/**
 * BenefitSortProperty
 */
export type BenefitSortProperty =
  | "created_at"
  | "-created_at"
  | "description"
  | "-description"
  | "type"
  | "-type"
  | "user_order"
  | "-user_order";
/**
 * BenefitType
 */
export type BenefitType =
  | "custom"
  | "discord"
  | "github_repository"
  | "downloadables"
  | "license_keys"
  | "meter_credit"
  | "feature_flag"
  | "slack_shared_channel";
/**
 * BenefitVisibility
 */
export type BenefitVisibility = "draft" | "private" | "public";
/**
 * BillingAddressFieldMode
 */
export type BillingAddressFieldMode = "required" | "optional" | "disabled";
/**
 * CatalogStatus
 */
export type CatalogStatus = "draft" | "live" | "archived";
/**
 * CheckoutLinkSortProperty
 */
export type CheckoutLinkSortProperty =
  | "created_at"
  | "-created_at"
  | "label"
  | "-label"
  | "success_url"
  | "-success_url"
  | "allow_discount_codes"
  | "-allow_discount_codes";
/**
 * CheckoutSortProperty
 */
export type CheckoutSortProperty =
  | "created_at"
  | "-created_at"
  | "expires_at"
  | "-expires_at"
  | "status"
  | "-status";
/**
 * CheckoutStatus
 */
export type CheckoutStatus = "open" | "expired" | "confirmed" | "succeeded" | "failed";
/**
 * CountryAlpha2
 */
export type CountryAlpha2 =
  | "AD"
  | "AE"
  | "AF"
  | "AG"
  | "AI"
  | "AL"
  | "AM"
  | "AO"
  | "AQ"
  | "AR"
  | "AS"
  | "AT"
  | "AU"
  | "AW"
  | "AX"
  | "AZ"
  | "BA"
  | "BB"
  | "BD"
  | "BE"
  | "BF"
  | "BG"
  | "BH"
  | "BI"
  | "BJ"
  | "BL"
  | "BM"
  | "BN"
  | "BO"
  | "BQ"
  | "BR"
  | "BS"
  | "BT"
  | "BV"
  | "BW"
  | "BY"
  | "BZ"
  | "CA"
  | "CC"
  | "CD"
  | "CF"
  | "CG"
  | "CH"
  | "CI"
  | "CK"
  | "CL"
  | "CM"
  | "CN"
  | "CO"
  | "CR"
  | "CU"
  | "CV"
  | "CW"
  | "CX"
  | "CY"
  | "CZ"
  | "DE"
  | "DJ"
  | "DK"
  | "DM"
  | "DO"
  | "DZ"
  | "EC"
  | "EE"
  | "EG"
  | "EH"
  | "ER"
  | "ES"
  | "ET"
  | "FI"
  | "FJ"
  | "FK"
  | "FM"
  | "FO"
  | "FR"
  | "GA"
  | "GB"
  | "GD"
  | "GE"
  | "GF"
  | "GG"
  | "GH"
  | "GI"
  | "GL"
  | "GM"
  | "GN"
  | "GP"
  | "GQ"
  | "GR"
  | "GS"
  | "GT"
  | "GU"
  | "GW"
  | "GY"
  | "HK"
  | "HM"
  | "HN"
  | "HR"
  | "HT"
  | "HU"
  | "ID"
  | "IE"
  | "IL"
  | "IM"
  | "IN"
  | "IO"
  | "IQ"
  | "IR"
  | "IS"
  | "IT"
  | "JE"
  | "JM"
  | "JO"
  | "JP"
  | "KE"
  | "KG"
  | "KH"
  | "KI"
  | "KM"
  | "KN"
  | "KP"
  | "KR"
  | "KW"
  | "KY"
  | "KZ"
  | "LA"
  | "LB"
  | "LC"
  | "LI"
  | "LK"
  | "LR"
  | "LS"
  | "LT"
  | "LU"
  | "LV"
  | "LY"
  | "MA"
  | "MC"
  | "MD"
  | "ME"
  | "MF"
  | "MG"
  | "MH"
  | "MK"
  | "ML"
  | "MM"
  | "MN"
  | "MO"
  | "MP"
  | "MQ"
  | "MR"
  | "MS"
  | "MT"
  | "MU"
  | "MV"
  | "MW"
  | "MX"
  | "MY"
  | "MZ"
  | "NA"
  | "NC"
  | "NE"
  | "NF"
  | "NG"
  | "NI"
  | "NL"
  | "NO"
  | "NP"
  | "NR"
  | "NU"
  | "NZ"
  | "OM"
  | "PA"
  | "PE"
  | "PF"
  | "PG"
  | "PH"
  | "PK"
  | "PL"
  | "PM"
  | "PN"
  | "PR"
  | "PS"
  | "PT"
  | "PW"
  | "PY"
  | "QA"
  | "RE"
  | "RO"
  | "RS"
  | "RU"
  | "RW"
  | "SA"
  | "SB"
  | "SC"
  | "SD"
  | "SE"
  | "SG"
  | "SH"
  | "SI"
  | "SJ"
  | "SK"
  | "SL"
  | "SM"
  | "SN"
  | "SO"
  | "SR"
  | "SS"
  | "ST"
  | "SV"
  | "SX"
  | "SY"
  | "SZ"
  | "TC"
  | "TD"
  | "TF"
  | "TG"
  | "TH"
  | "TJ"
  | "TK"
  | "TL"
  | "TM"
  | "TN"
  | "TO"
  | "TR"
  | "TT"
  | "TV"
  | "TW"
  | "TZ"
  | "UA"
  | "UG"
  | "UM"
  | "US"
  | "UY"
  | "UZ"
  | "VA"
  | "VC"
  | "VE"
  | "VG"
  | "VI"
  | "VN"
  | "VU"
  | "WF"
  | "WS"
  | "YE"
  | "YT"
  | "ZA"
  | "ZM"
  | "ZW";
/**
 * CountryAlpha2Input
 */
export type CountryAlpha2Input =
  | "AD"
  | "AE"
  | "AF"
  | "AG"
  | "AI"
  | "AL"
  | "AM"
  | "AO"
  | "AQ"
  | "AR"
  | "AS"
  | "AT"
  | "AU"
  | "AW"
  | "AX"
  | "AZ"
  | "BA"
  | "BB"
  | "BD"
  | "BE"
  | "BF"
  | "BG"
  | "BH"
  | "BI"
  | "BJ"
  | "BL"
  | "BM"
  | "BN"
  | "BO"
  | "BQ"
  | "BR"
  | "BS"
  | "BT"
  | "BV"
  | "BW"
  | "BY"
  | "BZ"
  | "CA"
  | "CC"
  | "CD"
  | "CF"
  | "CG"
  | "CH"
  | "CI"
  | "CK"
  | "CL"
  | "CM"
  | "CN"
  | "CO"
  | "CR"
  | "CV"
  | "CW"
  | "CX"
  | "CY"
  | "CZ"
  | "DE"
  | "DJ"
  | "DK"
  | "DM"
  | "DO"
  | "DZ"
  | "EC"
  | "EE"
  | "EG"
  | "EH"
  | "ER"
  | "ES"
  | "ET"
  | "FI"
  | "FJ"
  | "FK"
  | "FM"
  | "FO"
  | "FR"
  | "GA"
  | "GB"
  | "GD"
  | "GE"
  | "GF"
  | "GG"
  | "GH"
  | "GI"
  | "GL"
  | "GM"
  | "GN"
  | "GP"
  | "GQ"
  | "GR"
  | "GS"
  | "GT"
  | "GU"
  | "GW"
  | "GY"
  | "HK"
  | "HM"
  | "HN"
  | "HR"
  | "HT"
  | "HU"
  | "ID"
  | "IE"
  | "IL"
  | "IM"
  | "IN"
  | "IO"
  | "IQ"
  | "IS"
  | "IT"
  | "JE"
  | "JM"
  | "JO"
  | "JP"
  | "KE"
  | "KG"
  | "KH"
  | "KI"
  | "KM"
  | "KN"
  | "KR"
  | "KW"
  | "KY"
  | "KZ"
  | "LA"
  | "LB"
  | "LC"
  | "LI"
  | "LK"
  | "LR"
  | "LS"
  | "LT"
  | "LU"
  | "LV"
  | "LY"
  | "MA"
  | "MC"
  | "MD"
  | "ME"
  | "MF"
  | "MG"
  | "MH"
  | "MK"
  | "ML"
  | "MM"
  | "MN"
  | "MO"
  | "MP"
  | "MQ"
  | "MR"
  | "MS"
  | "MT"
  | "MU"
  | "MV"
  | "MW"
  | "MX"
  | "MY"
  | "MZ"
  | "NA"
  | "NC"
  | "NE"
  | "NF"
  | "NG"
  | "NI"
  | "NL"
  | "NO"
  | "NP"
  | "NR"
  | "NU"
  | "NZ"
  | "OM"
  | "PA"
  | "PE"
  | "PF"
  | "PG"
  | "PH"
  | "PK"
  | "PL"
  | "PM"
  | "PN"
  | "PR"
  | "PS"
  | "PT"
  | "PW"
  | "PY"
  | "QA"
  | "RE"
  | "RO"
  | "RS"
  | "RW"
  | "SA"
  | "SB"
  | "SC"
  | "SD"
  | "SE"
  | "SG"
  | "SH"
  | "SI"
  | "SJ"
  | "SK"
  | "SL"
  | "SM"
  | "SN"
  | "SO"
  | "SR"
  | "SS"
  | "ST"
  | "SV"
  | "SX"
  | "SZ"
  | "TC"
  | "TD"
  | "TF"
  | "TG"
  | "TH"
  | "TJ"
  | "TK"
  | "TL"
  | "TM"
  | "TN"
  | "TO"
  | "TR"
  | "TT"
  | "TV"
  | "TW"
  | "TZ"
  | "UA"
  | "UG"
  | "UM"
  | "US"
  | "UY"
  | "UZ"
  | "VA"
  | "VC"
  | "VE"
  | "VG"
  | "VI"
  | "VN"
  | "VU"
  | "WF"
  | "WS"
  | "YE"
  | "YT"
  | "ZA"
  | "ZM"
  | "ZW";
/**
 * CustomFieldSortProperty
 */
export type CustomFieldSortProperty =
  | "created_at"
  | "-created_at"
  | "slug"
  | "-slug"
  | "name"
  | "-name"
  | "type"
  | "-type";
/**
 * CustomFieldType
 */
export type CustomFieldType = "text" | "number" | "date" | "checkbox" | "select";
/**
 * CustomerBenefitGrantSortProperty
 */
export type CustomerBenefitGrantSortProperty =
  | "granted_at"
  | "-granted_at"
  | "type"
  | "-type"
  | "organization"
  | "-organization"
  | "product_benefit"
  | "-product_benefit";
/**
 * CustomerCancellationReason
 */
export type CustomerCancellationReason =
  | "customer_service"
  | "low_quality"
  | "missing_features"
  | "switched_service"
  | "too_complex"
  | "too_expensive"
  | "unused"
  | "other";
/**
 * CustomerCustomerMeterSortProperty
 */
export type CustomerCustomerMeterSortProperty =
  | "created_at"
  | "-created_at"
  | "modified_at"
  | "-modified_at"
  | "meter_id"
  | "-meter_id"
  | "meter_name"
  | "-meter_name"
  | "consumed_units"
  | "-consumed_units"
  | "credited_units"
  | "-credited_units"
  | "balance"
  | "-balance";
/**
 * CustomerMeterSortProperty
 */
export type CustomerMeterSortProperty =
  | "created_at"
  | "-created_at"
  | "modified_at"
  | "-modified_at"
  | "customer_id"
  | "-customer_id"
  | "customer_name"
  | "-customer_name"
  | "meter_id"
  | "-meter_id"
  | "meter_name"
  | "-meter_name"
  | "consumed_units"
  | "-consumed_units"
  | "credited_units"
  | "-credited_units"
  | "balance"
  | "-balance";
/**
 * CustomerOrderSortProperty
 */
export type CustomerOrderSortProperty =
  | "created_at"
  | "-created_at"
  | "amount"
  | "-amount"
  | "net_amount"
  | "-net_amount"
  | "product"
  | "-product"
  | "subscription"
  | "-subscription";
/**
 * CustomerSortProperty
 */
export type CustomerSortProperty =
  | "created_at"
  | "-created_at"
  | "email"
  | "-email"
  | "name"
  | "-name";
/**
 * CustomerSubscriptionSortProperty
 */
export type CustomerSubscriptionSortProperty =
  | "started_at"
  | "-started_at"
  | "amount"
  | "-amount"
  | "status"
  | "-status"
  | "organization"
  | "-organization"
  | "product"
  | "-product";
/**
 * CustomerType
 */
export type CustomerType = "individual" | "team";
/**
 * DiscountDuration
 */
export type DiscountDuration = "once" | "forever" | "repeating";
/**
 * DiscountSortProperty
 */
export type DiscountSortProperty =
  | "created_at"
  | "-created_at"
  | "name"
  | "-name"
  | "code"
  | "-code"
  | "redemptions_count"
  | "-redemptions_count"
  | "ends_at"
  | "-ends_at";
/**
 * DiscountType
 */
export type DiscountType = "fixed" | "percentage";
/**
 * DisputeEvidenceField
 */
export type DisputeEvidenceField =
  | "access_activity_log"
  | "cancellation_policy"
  | "cancellation_policy_disclosure"
  | "cancellation_rebuttal"
  | "customer_communication"
  | "customer_email_address"
  | "customer_name"
  | "customer_purchase_ip"
  | "duplicate_charge_documentation"
  | "duplicate_charge_explanation"
  | "product_description"
  | "refund_policy"
  | "refund_policy_disclosure"
  | "refund_refusal_explanation"
  | "uncategorized_file"
  | "uncategorized_text";
/**
 * DisputeEvidenceKind
 */
export type DisputeEvidenceKind = "text" | "file";
/**
 * DisputeEvidenceSource
 */
export type DisputeEvidenceSource = "merchant" | "platform";
/**
 * DisputeSortProperty
 */
export type DisputeSortProperty = "created_at" | "-created_at" | "amount" | "-amount";
/**
 * DisputeStatus
 */
export type DisputeStatus =
  | "prevented"
  | "early_warning"
  | "needs_response"
  | "under_review"
  | "lost"
  | "won";
/**
 * Environment
 */
export type Environment = "testmode" | "livemode";
/**
 * EventNamesSortProperty
 */
export type EventNamesSortProperty =
  | "name"
  | "-name"
  | "occurrences"
  | "-occurrences"
  | "first_seen"
  | "-first_seen"
  | "last_seen"
  | "-last_seen";
/**
 * EventSortProperty
 */
export type EventSortProperty = "timestamp" | "-timestamp";
/**
 * EventSource
 */
export type EventSource = "system" | "user";
/**
 * EventTypesSortProperty
 */
export type EventTypesSortProperty =
  | "name"
  | "-name"
  | "label"
  | "-label"
  | "occurrences"
  | "-occurrences"
  | "first_seen"
  | "-first_seen"
  | "last_seen"
  | "-last_seen";
/**
 * FileServiceTypes
 */
export type FileServiceTypes =
  | "downloadable"
  | "product_media"
  | "organization_avatar"
  | "support_case_attachment";
/**
 * FilterConjunction
 */
export type FilterConjunction = "and" | "or";
/**
 * FilterOperator
 */
export type FilterOperator = "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "like" | "not_like";
/**
 * The format of the webhook payload.
 */
export type Format = "raw" | "discord" | "slack";
/**
 * Func
 */
export type Func = "sum" | "max" | "min" | "avg";
/**
 * Signing algorithm for ID tokens. Defaults to RS256.
 */
export type IdTokenSignedResponseAlg = "RS256" | "ES256";
/**
 * LicenseKeyStatus
 */
export type LicenseKeyStatus = "granted" | "revoked" | "disabled";
/**
 * MemberRole
 */
export type MemberRole = "owner" | "billing_manager" | "member";
/**
 * MemberSortProperty
 */
export type MemberSortProperty = "created_at" | "-created_at";
/**
 * MeterSortProperty
 */
export type MeterSortProperty = "created_at" | "-created_at" | "name" | "-name";
/**
 * MeterUnit
 */
export type MeterUnit = "scalar" | "token" | "custom";
/**
 * MetricType
 */
export type MetricType = "scalar" | "currency" | "currency_sub_cent" | "percentage";
/**
 * OrderBillingReason
 */
export type OrderBillingReason =
  | "purchase"
  | "subscription_create"
  | "subscription_cycle"
  | "subscription_update"
  | "subscription_meter_cycle";
/**
 * OrderExportColumn
 */
export type OrderExportColumn =
  | "email"
  | "created_at"
  | "product"
  | "net_amount"
  | "currency"
  | "status"
  | "invoice_number"
  | "customer_name"
  | "billing_name"
  | "billing_country"
  | "subtotal_amount"
  | "discount_amount"
  | "tax_amount"
  | "total_amount"
  | "refunded_amount"
  | "billing_reason";
/**
 * OrderSortProperty
 */
export type OrderSortProperty =
  | "created_at"
  | "-created_at"
  | "status"
  | "-status"
  | "invoice_number"
  | "-invoice_number"
  | "amount"
  | "-amount"
  | "net_amount"
  | "-net_amount"
  | "customer"
  | "-customer"
  | "product"
  | "-product"
  | "discount"
  | "-discount"
  | "subscription"
  | "-subscription";
/**
 * OrderStatus
 */
export type OrderStatus = "draft" | "pending" | "paid" | "refunded" | "partially_refunded" | "void";
/**
 * OrganizationPaymentUnavailableReason
 */
export type OrganizationPaymentUnavailableReason = "test_mode" | "denied" | "unavailable";
/**
 * OrganizationSortProperty
 */
export type OrganizationSortProperty =
  | "created_at"
  | "-created_at"
  | "slug"
  | "-slug"
  | "name"
  | "-name"
  | "next_review_threshold"
  | "-next_review_threshold"
  | "days_in_status"
  | "-days_in_status";
/**
 * OrganizationStatus
 */
export type OrganizationStatus =
  | "created"
  | "review"
  | "snoozed"
  | "denied"
  | "active"
  | "blocked"
  | "offboarding"
  | "offboarded";
/**
 * PaymentProcessor
 */
export type PaymentProcessor = "stripe";
/**
 * PaymentSortProperty
 */
export type PaymentSortProperty =
  | "created_at"
  | "-created_at"
  | "status"
  | "-status"
  | "amount"
  | "-amount"
  | "method"
  | "-method";
/**
 * PaymentStatus
 */
export type PaymentStatus = "pending" | "succeeded" | "failed";
/**
 * PaymentTrigger
 */
export type PaymentTrigger =
  | "purchase"
  | "subscription_cycle"
  | "retry_dunning"
  | "retry_customer"
  | "retry_payment_method_update"
  | "retry_admin"
  | "retry_payment_alert";
/**
 * The permission level to grant. Read more about roles and their permissions on [GitHub documentation](https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization#permissions-for-each-role).
 */
export type Permission = "pull" | "triage" | "push" | "maintain" | "admin";
/**
 * PresentmentCurrency
 */
export type PresentmentCurrency =
  | "aed"
  | "all"
  | "amd"
  | "aoa"
  | "ars"
  | "aud"
  | "awg"
  | "azn"
  | "bam"
  | "bbd"
  | "bdt"
  | "bif"
  | "bmd"
  | "bnd"
  | "bob"
  | "brl"
  | "bsd"
  | "bwp"
  | "bzd"
  | "cad"
  | "cdf"
  | "chf"
  | "clp"
  | "cny"
  | "cop"
  | "crc"
  | "cve"
  | "czk"
  | "djf"
  | "dkk"
  | "dop"
  | "dzd"
  | "egp"
  | "etb"
  | "eur"
  | "fjd"
  | "fkp"
  | "gbp"
  | "gel"
  | "gip"
  | "gmd"
  | "gnf"
  | "gtq"
  | "gyd"
  | "hkd"
  | "hnl"
  | "htg"
  | "huf"
  | "idr"
  | "ils"
  | "inr"
  | "isk"
  | "jmd"
  | "jpy"
  | "kes"
  | "kgs"
  | "khr"
  | "kmf"
  | "krw"
  | "kyd"
  | "kzt"
  | "lak"
  | "lkr"
  | "lrd"
  | "lsl"
  | "mad"
  | "mdl"
  | "mga"
  | "mkd"
  | "mnt"
  | "mop"
  | "mur"
  | "mvr"
  | "mwk"
  | "mxn"
  | "myr"
  | "mzn"
  | "nad"
  | "ngn"
  | "nio"
  | "nok"
  | "npr"
  | "nzd"
  | "pab"
  | "pen"
  | "pgk"
  | "php"
  | "pkr"
  | "pln"
  | "pyg"
  | "qar"
  | "ron"
  | "rsd"
  | "rwf"
  | "sar"
  | "sbd"
  | "scr"
  | "sek"
  | "sgd"
  | "shp"
  | "sos"
  | "srd"
  | "szl"
  | "thb"
  | "tjs"
  | "top"
  | "try"
  | "ttd"
  | "twd"
  | "tzs"
  | "uah"
  | "ugx"
  | "usd"
  | "uyu"
  | "uzs"
  | "vnd"
  | "vuv"
  | "wst"
  | "xaf"
  | "xcd"
  | "xcg"
  | "xof"
  | "xpf"
  | "yer"
  | "zar"
  | "zmw";
/**
 * ProductBillingType
 */
export type ProductBillingType = "one_time" | "recurring";
/**
 * ProductPriceSource
 */
export type ProductPriceSource = "catalog" | "ad_hoc";
/**
 * ProductSortProperty
 */
export type ProductSortProperty =
  | "created_at"
  | "-created_at"
  | "name"
  | "-name"
  | "price_amount_type"
  | "-price_amount_type"
  | "price_amount"
  | "-price_amount";
/**
 * ProductVisibility
 */
export type ProductVisibility = "draft" | "private" | "public";
/**
 * PublicSubscriptionProrationBehavior
 */
export type PublicSubscriptionProrationBehavior = "invoice" | "prorate" | "next_period";
/**
 * Reason for the refund.
 */
export type Reason =
  | "duplicate"
  | "fraudulent"
  | "customer_request"
  | "service_disruption"
  | "satisfaction_guarantee"
  | "other";
/**
 * RecurringInterval
 */
export type RecurringInterval = "day" | "week" | "month" | "year";
/**
 * RefundReason
 */
export type RefundReason =
  | "duplicate"
  | "fraudulent"
  | "customer_request"
  | "service_disruption"
  | "satisfaction_guarantee"
  | "dispute_prevention"
  | "tax_refund"
  | "vat_reverse_charge_correction"
  | "other";
/**
 * RefundSortProperty
 */
export type RefundSortProperty = "created_at" | "-created_at" | "amount" | "-amount";
/**
 * RefundStatus
 */
export type RefundStatus = "pending" | "succeeded" | "failed" | "canceled";
/**
 * The role of the member within the customer. To assign or transfer ownership, use the member update endpoint.
 */
export type Role = "member" | "billing_manager";
/**
 * Scope
 */
export type Scope =
  | "openid"
  | "profile"
  | "email"
  | "user:read"
  | "user:write"
  | "identity_tokens:write"
  | "organizations:read"
  | "organizations:write"
  | "custom_fields:read"
  | "custom_fields:write"
  | "discounts:read"
  | "discounts:write"
  | "checkout_links:read"
  | "checkout_links:write"
  | "checkouts:read"
  | "checkouts:write"
  | "transactions:read"
  | "transactions:write"
  | "payouts:read"
  | "payouts:write"
  | "products:read"
  | "products:write"
  | "benefits:read"
  | "benefits:write"
  | "catalogs:read"
  | "catalogs:write"
  | "events:read"
  | "events:write"
  | "meters:read"
  | "meters:write"
  | "files:read"
  | "files:write"
  | "subscriptions:read"
  | "subscriptions:write"
  | "customers:read"
  | "customers:write"
  | "members:read"
  | "members:write"
  | "wallets:read"
  | "wallets:write"
  | "disputes:read"
  | "disputes:write"
  | "customer_meters:read"
  | "customer_sessions:write"
  | "member_sessions:write"
  | "customer_seats:read"
  | "customer_seats:write"
  | "orders:read"
  | "orders:write"
  | "refunds:read"
  | "refunds:write"
  | "payments:read"
  | "metrics:read"
  | "metrics:write"
  | "webhooks:read"
  | "webhooks:write"
  | "license_keys:read"
  | "license_keys:write"
  | "customer_portal:read"
  | "customer_portal:write"
  | "notifications:read"
  | "notifications:write"
  | "notification_recipients:read"
  | "notification_recipients:write"
  | "organization_access_tokens:read"
  | "organization_access_tokens:write";
/**
 * SeatStatus
 */
export type SeatStatus = "pending" | "claimed" | "revoked";
/**
 * Status
 */
export type Status = "granted" | "disabled";
/**
 * SubType
 */
export type SubType = "user" | "organization";
/**
 * SubscriptionProrationBehavior
 */
export type SubscriptionProrationBehavior = "invoice" | "prorate" | "next_period" | "reset";
/**
 * SubscriptionSortProperty
 */
export type SubscriptionSortProperty =
  | "customer"
  | "-customer"
  | "status"
  | "-status"
  | "started_at"
  | "-started_at"
  | "current_period_end"
  | "-current_period_end"
  | "ended_at"
  | "-ended_at"
  | "ends_at"
  | "-ends_at"
  | "amount"
  | "-amount"
  | "product"
  | "-product"
  | "discount"
  | "-discount";
/**
 * SubscriptionStatus
 */
export type SubscriptionStatus =
  | "incomplete"
  | "incomplete_expired"
  | "trialing"
  | "active"
  | "past_due"
  | "canceled"
  | "unpaid"
  | "paused"
  | "trial_ended";
/**
 * TaxBehavior
 */
export type TaxBehavior = "inclusive" | "exclusive";
/**
 * TaxBehaviorOption
 */
export type TaxBehaviorOption = "location" | "inclusive" | "exclusive";
/**
 * TierType
 */
export type TierType = "volume" | "graduated";
/**
 * TimeInterval
 */
export type TimeInterval = "year" | "month" | "week" | "day" | "hour";
/**
 * Timeframe
 */
export type Timeframe = "year" | "month" | "day";
/**
 * Timezone to use for the timestamps. Default is UTC.
 */
export type Timezone =
  | "Africa/Abidjan"
  | "Africa/Accra"
  | "Africa/Addis_Ababa"
  | "Africa/Algiers"
  | "Africa/Asmara"
  | "Africa/Asmera"
  | "Africa/Bamako"
  | "Africa/Bangui"
  | "Africa/Banjul"
  | "Africa/Bissau"
  | "Africa/Blantyre"
  | "Africa/Brazzaville"
  | "Africa/Bujumbura"
  | "Africa/Cairo"
  | "Africa/Casablanca"
  | "Africa/Ceuta"
  | "Africa/Conakry"
  | "Africa/Dakar"
  | "Africa/Dar_es_Salaam"
  | "Africa/Djibouti"
  | "Africa/Douala"
  | "Africa/El_Aaiun"
  | "Africa/Freetown"
  | "Africa/Gaborone"
  | "Africa/Harare"
  | "Africa/Johannesburg"
  | "Africa/Juba"
  | "Africa/Kampala"
  | "Africa/Khartoum"
  | "Africa/Kigali"
  | "Africa/Kinshasa"
  | "Africa/Lagos"
  | "Africa/Libreville"
  | "Africa/Lome"
  | "Africa/Luanda"
  | "Africa/Lubumbashi"
  | "Africa/Lusaka"
  | "Africa/Malabo"
  | "Africa/Maputo"
  | "Africa/Maseru"
  | "Africa/Mbabane"
  | "Africa/Mogadishu"
  | "Africa/Monrovia"
  | "Africa/Nairobi"
  | "Africa/Ndjamena"
  | "Africa/Niamey"
  | "Africa/Nouakchott"
  | "Africa/Ouagadougou"
  | "Africa/Porto-Novo"
  | "Africa/Sao_Tome"
  | "Africa/Timbuktu"
  | "Africa/Tripoli"
  | "Africa/Tunis"
  | "Africa/Windhoek"
  | "America/Adak"
  | "America/Anchorage"
  | "America/Anguilla"
  | "America/Antigua"
  | "America/Araguaina"
  | "America/Argentina/Buenos_Aires"
  | "America/Argentina/Catamarca"
  | "America/Argentina/ComodRivadavia"
  | "America/Argentina/Cordoba"
  | "America/Argentina/Jujuy"
  | "America/Argentina/La_Rioja"
  | "America/Argentina/Mendoza"
  | "America/Argentina/Rio_Gallegos"
  | "America/Argentina/Salta"
  | "America/Argentina/San_Juan"
  | "America/Argentina/San_Luis"
  | "America/Argentina/Tucuman"
  | "America/Argentina/Ushuaia"
  | "America/Aruba"
  | "America/Asuncion"
  | "America/Atikokan"
  | "America/Atka"
  | "America/Bahia"
  | "America/Bahia_Banderas"
  | "America/Barbados"
  | "America/Belem"
  | "America/Belize"
  | "America/Blanc-Sablon"
  | "America/Boa_Vista"
  | "America/Bogota"
  | "America/Boise"
  | "America/Buenos_Aires"
  | "America/Cambridge_Bay"
  | "America/Campo_Grande"
  | "America/Cancun"
  | "America/Caracas"
  | "America/Catamarca"
  | "America/Cayenne"
  | "America/Cayman"
  | "America/Chicago"
  | "America/Chihuahua"
  | "America/Ciudad_Juarez"
  | "America/Coral_Harbour"
  | "America/Cordoba"
  | "America/Costa_Rica"
  | "America/Coyhaique"
  | "America/Creston"
  | "America/Cuiaba"
  | "America/Curacao"
  | "America/Danmarkshavn"
  | "America/Dawson"
  | "America/Dawson_Creek"
  | "America/Denver"
  | "America/Detroit"
  | "America/Dominica"
  | "America/Edmonton"
  | "America/Eirunepe"
  | "America/El_Salvador"
  | "America/Ensenada"
  | "America/Fort_Nelson"
  | "America/Fort_Wayne"
  | "America/Fortaleza"
  | "America/Glace_Bay"
  | "America/Godthab"
  | "America/Goose_Bay"
  | "America/Grand_Turk"
  | "America/Grenada"
  | "America/Guadeloupe"
  | "America/Guatemala"
  | "America/Guayaquil"
  | "America/Guyana"
  | "America/Halifax"
  | "America/Havana"
  | "America/Hermosillo"
  | "America/Indiana/Indianapolis"
  | "America/Indiana/Knox"
  | "America/Indiana/Marengo"
  | "America/Indiana/Petersburg"
  | "America/Indiana/Tell_City"
  | "America/Indiana/Vevay"
  | "America/Indiana/Vincennes"
  | "America/Indiana/Winamac"
  | "America/Indianapolis"
  | "America/Inuvik"
  | "America/Iqaluit"
  | "America/Jamaica"
  | "America/Jujuy"
  | "America/Juneau"
  | "America/Kentucky/Louisville"
  | "America/Kentucky/Monticello"
  | "America/Knox_IN"
  | "America/Kralendijk"
  | "America/La_Paz"
  | "America/Lima"
  | "America/Los_Angeles"
  | "America/Louisville"
  | "America/Lower_Princes"
  | "America/Maceio"
  | "America/Managua"
  | "America/Manaus"
  | "America/Marigot"
  | "America/Martinique"
  | "America/Matamoros"
  | "America/Mazatlan"
  | "America/Mendoza"
  | "America/Menominee"
  | "America/Merida"
  | "America/Metlakatla"
  | "America/Mexico_City"
  | "America/Miquelon"
  | "America/Moncton"
  | "America/Monterrey"
  | "America/Montevideo"
  | "America/Montreal"
  | "America/Montserrat"
  | "America/Nassau"
  | "America/New_York"
  | "America/Nipigon"
  | "America/Nome"
  | "America/Noronha"
  | "America/North_Dakota/Beulah"
  | "America/North_Dakota/Center"
  | "America/North_Dakota/New_Salem"
  | "America/Nuuk"
  | "America/Ojinaga"
  | "America/Panama"
  | "America/Pangnirtung"
  | "America/Paramaribo"
  | "America/Phoenix"
  | "America/Port-au-Prince"
  | "America/Port_of_Spain"
  | "America/Porto_Acre"
  | "America/Porto_Velho"
  | "America/Puerto_Rico"
  | "America/Punta_Arenas"
  | "America/Rainy_River"
  | "America/Rankin_Inlet"
  | "America/Recife"
  | "America/Regina"
  | "America/Resolute"
  | "America/Rio_Branco"
  | "America/Rosario"
  | "America/Santa_Isabel"
  | "America/Santarem"
  | "America/Santiago"
  | "America/Santo_Domingo"
  | "America/Sao_Paulo"
  | "America/Scoresbysund"
  | "America/Shiprock"
  | "America/Sitka"
  | "America/St_Barthelemy"
  | "America/St_Johns"
  | "America/St_Kitts"
  | "America/St_Lucia"
  | "America/St_Thomas"
  | "America/St_Vincent"
  | "America/Swift_Current"
  | "America/Tegucigalpa"
  | "America/Thule"
  | "America/Thunder_Bay"
  | "America/Tijuana"
  | "America/Toronto"
  | "America/Tortola"
  | "America/Vancouver"
  | "America/Virgin"
  | "America/Whitehorse"
  | "America/Winnipeg"
  | "America/Yakutat"
  | "America/Yellowknife"
  | "Antarctica/Casey"
  | "Antarctica/Davis"
  | "Antarctica/DumontDUrville"
  | "Antarctica/Macquarie"
  | "Antarctica/Mawson"
  | "Antarctica/McMurdo"
  | "Antarctica/Palmer"
  | "Antarctica/Rothera"
  | "Antarctica/South_Pole"
  | "Antarctica/Syowa"
  | "Antarctica/Troll"
  | "Antarctica/Vostok"
  | "Arctic/Longyearbyen"
  | "Asia/Aden"
  | "Asia/Almaty"
  | "Asia/Amman"
  | "Asia/Anadyr"
  | "Asia/Aqtau"
  | "Asia/Aqtobe"
  | "Asia/Ashgabat"
  | "Asia/Ashkhabad"
  | "Asia/Atyrau"
  | "Asia/Baghdad"
  | "Asia/Bahrain"
  | "Asia/Baku"
  | "Asia/Bangkok"
  | "Asia/Barnaul"
  | "Asia/Beirut"
  | "Asia/Bishkek"
  | "Asia/Brunei"
  | "Asia/Calcutta"
  | "Asia/Chita"
  | "Asia/Choibalsan"
  | "Asia/Chongqing"
  | "Asia/Chungking"
  | "Asia/Colombo"
  | "Asia/Dacca"
  | "Asia/Damascus"
  | "Asia/Dhaka"
  | "Asia/Dili"
  | "Asia/Dubai"
  | "Asia/Dushanbe"
  | "Asia/Famagusta"
  | "Asia/Gaza"
  | "Asia/Harbin"
  | "Asia/Hebron"
  | "Asia/Ho_Chi_Minh"
  | "Asia/Hong_Kong"
  | "Asia/Hovd"
  | "Asia/Irkutsk"
  | "Asia/Istanbul"
  | "Asia/Jakarta"
  | "Asia/Jayapura"
  | "Asia/Jerusalem"
  | "Asia/Kabul"
  | "Asia/Kamchatka"
  | "Asia/Karachi"
  | "Asia/Kashgar"
  | "Asia/Kathmandu"
  | "Asia/Katmandu"
  | "Asia/Khandyga"
  | "Asia/Kolkata"
  | "Asia/Krasnoyarsk"
  | "Asia/Kuala_Lumpur"
  | "Asia/Kuching"
  | "Asia/Kuwait"
  | "Asia/Macao"
  | "Asia/Macau"
  | "Asia/Magadan"
  | "Asia/Makassar"
  | "Asia/Manila"
  | "Asia/Muscat"
  | "Asia/Nicosia"
  | "Asia/Novokuznetsk"
  | "Asia/Novosibirsk"
  | "Asia/Omsk"
  | "Asia/Oral"
  | "Asia/Phnom_Penh"
  | "Asia/Pontianak"
  | "Asia/Pyongyang"
  | "Asia/Qatar"
  | "Asia/Qostanay"
  | "Asia/Qyzylorda"
  | "Asia/Rangoon"
  | "Asia/Riyadh"
  | "Asia/Saigon"
  | "Asia/Sakhalin"
  | "Asia/Samarkand"
  | "Asia/Seoul"
  | "Asia/Shanghai"
  | "Asia/Singapore"
  | "Asia/Srednekolymsk"
  | "Asia/Taipei"
  | "Asia/Tashkent"
  | "Asia/Tbilisi"
  | "Asia/Tehran"
  | "Asia/Tel_Aviv"
  | "Asia/Thimbu"
  | "Asia/Thimphu"
  | "Asia/Tokyo"
  | "Asia/Tomsk"
  | "Asia/Ujung_Pandang"
  | "Asia/Ulaanbaatar"
  | "Asia/Ulan_Bator"
  | "Asia/Urumqi"
  | "Asia/Ust-Nera"
  | "Asia/Vientiane"
  | "Asia/Vladivostok"
  | "Asia/Yakutsk"
  | "Asia/Yangon"
  | "Asia/Yekaterinburg"
  | "Asia/Yerevan"
  | "Atlantic/Azores"
  | "Atlantic/Bermuda"
  | "Atlantic/Canary"
  | "Atlantic/Cape_Verde"
  | "Atlantic/Faeroe"
  | "Atlantic/Faroe"
  | "Atlantic/Jan_Mayen"
  | "Atlantic/Madeira"
  | "Atlantic/Reykjavik"
  | "Atlantic/South_Georgia"
  | "Atlantic/St_Helena"
  | "Atlantic/Stanley"
  | "Australia/ACT"
  | "Australia/Adelaide"
  | "Australia/Brisbane"
  | "Australia/Broken_Hill"
  | "Australia/Canberra"
  | "Australia/Currie"
  | "Australia/Darwin"
  | "Australia/Eucla"
  | "Australia/Hobart"
  | "Australia/LHI"
  | "Australia/Lindeman"
  | "Australia/Lord_Howe"
  | "Australia/Melbourne"
  | "Australia/NSW"
  | "Australia/North"
  | "Australia/Perth"
  | "Australia/Queensland"
  | "Australia/South"
  | "Australia/Sydney"
  | "Australia/Tasmania"
  | "Australia/Victoria"
  | "Australia/West"
  | "Australia/Yancowinna"
  | "Brazil/Acre"
  | "Brazil/DeNoronha"
  | "Brazil/East"
  | "Brazil/West"
  | "CET"
  | "CST6CDT"
  | "Canada/Atlantic"
  | "Canada/Central"
  | "Canada/Eastern"
  | "Canada/Mountain"
  | "Canada/Newfoundland"
  | "Canada/Pacific"
  | "Canada/Saskatchewan"
  | "Canada/Yukon"
  | "Chile/Continental"
  | "Chile/EasterIsland"
  | "Cuba"
  | "EET"
  | "EST"
  | "EST5EDT"
  | "Egypt"
  | "Eire"
  | "Etc/GMT"
  | "Etc/GMT+0"
  | "Etc/GMT+1"
  | "Etc/GMT+10"
  | "Etc/GMT+11"
  | "Etc/GMT+12"
  | "Etc/GMT+2"
  | "Etc/GMT+3"
  | "Etc/GMT+4"
  | "Etc/GMT+5"
  | "Etc/GMT+6"
  | "Etc/GMT+7"
  | "Etc/GMT+8"
  | "Etc/GMT+9"
  | "Etc/GMT-0"
  | "Etc/GMT-1"
  | "Etc/GMT-10"
  | "Etc/GMT-11"
  | "Etc/GMT-12"
  | "Etc/GMT-13"
  | "Etc/GMT-14"
  | "Etc/GMT-2"
  | "Etc/GMT-3"
  | "Etc/GMT-4"
  | "Etc/GMT-5"
  | "Etc/GMT-6"
  | "Etc/GMT-7"
  | "Etc/GMT-8"
  | "Etc/GMT-9"
  | "Etc/GMT0"
  | "Etc/Greenwich"
  | "Etc/UCT"
  | "Etc/UTC"
  | "Etc/Universal"
  | "Etc/Zulu"
  | "Europe/Amsterdam"
  | "Europe/Andorra"
  | "Europe/Astrakhan"
  | "Europe/Athens"
  | "Europe/Belfast"
  | "Europe/Belgrade"
  | "Europe/Berlin"
  | "Europe/Bratislava"
  | "Europe/Brussels"
  | "Europe/Bucharest"
  | "Europe/Budapest"
  | "Europe/Busingen"
  | "Europe/Chisinau"
  | "Europe/Copenhagen"
  | "Europe/Dublin"
  | "Europe/Gibraltar"
  | "Europe/Guernsey"
  | "Europe/Helsinki"
  | "Europe/Isle_of_Man"
  | "Europe/Istanbul"
  | "Europe/Jersey"
  | "Europe/Kaliningrad"
  | "Europe/Kiev"
  | "Europe/Kirov"
  | "Europe/Kyiv"
  | "Europe/Lisbon"
  | "Europe/Ljubljana"
  | "Europe/London"
  | "Europe/Luxembourg"
  | "Europe/Madrid"
  | "Europe/Malta"
  | "Europe/Mariehamn"
  | "Europe/Minsk"
  | "Europe/Monaco"
  | "Europe/Moscow"
  | "Europe/Nicosia"
  | "Europe/Oslo"
  | "Europe/Paris"
  | "Europe/Podgorica"
  | "Europe/Prague"
  | "Europe/Riga"
  | "Europe/Rome"
  | "Europe/Samara"
  | "Europe/San_Marino"
  | "Europe/Sarajevo"
  | "Europe/Saratov"
  | "Europe/Simferopol"
  | "Europe/Skopje"
  | "Europe/Sofia"
  | "Europe/Stockholm"
  | "Europe/Tallinn"
  | "Europe/Tirane"
  | "Europe/Tiraspol"
  | "Europe/Ulyanovsk"
  | "Europe/Uzhgorod"
  | "Europe/Vaduz"
  | "Europe/Vatican"
  | "Europe/Vienna"
  | "Europe/Vilnius"
  | "Europe/Volgograd"
  | "Europe/Warsaw"
  | "Europe/Zagreb"
  | "Europe/Zaporozhye"
  | "Europe/Zurich"
  | "Factory"
  | "GB"
  | "GB-Eire"
  | "GMT"
  | "GMT+0"
  | "GMT-0"
  | "GMT0"
  | "Greenwich"
  | "HST"
  | "Hongkong"
  | "Iceland"
  | "Indian/Antananarivo"
  | "Indian/Chagos"
  | "Indian/Christmas"
  | "Indian/Cocos"
  | "Indian/Comoro"
  | "Indian/Kerguelen"
  | "Indian/Mahe"
  | "Indian/Maldives"
  | "Indian/Mauritius"
  | "Indian/Mayotte"
  | "Indian/Reunion"
  | "Iran"
  | "Israel"
  | "Jamaica"
  | "Japan"
  | "Kwajalein"
  | "Libya"
  | "MET"
  | "MST"
  | "MST7MDT"
  | "Mexico/BajaNorte"
  | "Mexico/BajaSur"
  | "Mexico/General"
  | "NZ"
  | "NZ-CHAT"
  | "Navajo"
  | "PRC"
  | "PST8PDT"
  | "Pacific/Apia"
  | "Pacific/Auckland"
  | "Pacific/Bougainville"
  | "Pacific/Chatham"
  | "Pacific/Chuuk"
  | "Pacific/Easter"
  | "Pacific/Efate"
  | "Pacific/Enderbury"
  | "Pacific/Fakaofo"
  | "Pacific/Fiji"
  | "Pacific/Funafuti"
  | "Pacific/Galapagos"
  | "Pacific/Gambier"
  | "Pacific/Guadalcanal"
  | "Pacific/Guam"
  | "Pacific/Honolulu"
  | "Pacific/Johnston"
  | "Pacific/Kanton"
  | "Pacific/Kiritimati"
  | "Pacific/Kosrae"
  | "Pacific/Kwajalein"
  | "Pacific/Majuro"
  | "Pacific/Marquesas"
  | "Pacific/Midway"
  | "Pacific/Nauru"
  | "Pacific/Niue"
  | "Pacific/Norfolk"
  | "Pacific/Noumea"
  | "Pacific/Pago_Pago"
  | "Pacific/Palau"
  | "Pacific/Pitcairn"
  | "Pacific/Pohnpei"
  | "Pacific/Ponape"
  | "Pacific/Port_Moresby"
  | "Pacific/Rarotonga"
  | "Pacific/Saipan"
  | "Pacific/Samoa"
  | "Pacific/Tahiti"
  | "Pacific/Tarawa"
  | "Pacific/Tongatapu"
  | "Pacific/Truk"
  | "Pacific/Wake"
  | "Pacific/Wallis"
  | "Pacific/Yap"
  | "Poland"
  | "Portugal"
  | "ROC"
  | "ROK"
  | "Singapore"
  | "Turkey"
  | "UCT"
  | "US/Alaska"
  | "US/Aleutian"
  | "US/Arizona"
  | "US/Central"
  | "US/East-Indiana"
  | "US/Eastern"
  | "US/Hawaii"
  | "US/Indiana-Starke"
  | "US/Michigan"
  | "US/Mountain"
  | "US/Pacific"
  | "US/Samoa"
  | "UTC"
  | "Universal"
  | "W-SU"
  | "WET"
  | "Zulu";
/**
 * TokenEndpointAuthMethod
 */
export type TokenEndpointAuthMethod = "client_secret_basic" | "client_secret_post" | "none";
/**
 * TokenType
 */
export type TokenType = "access_token" | "refresh_token";
/**
 * TrialInterval
 */
export type TrialInterval = "day" | "week" | "month" | "year";
/**
 * WebhookEventType
 */
export type WebhookEventType =
  | "checkout.created"
  | "checkout.updated"
  | "checkout.expired"
  | "customer.created"
  | "customer.updated"
  | "customer.deleted"
  | "customer.state_changed"
  | "customer_seat.assigned"
  | "customer_seat.claimed"
  | "customer_seat.revoked"
  | "member.created"
  | "member.updated"
  | "member.deleted"
  | "order.created"
  | "order.updated"
  | "order.paid"
  | "order.refunded"
  | "subscription.created"
  | "subscription.updated"
  | "subscription.active"
  | "subscription.canceled"
  | "subscription.uncanceled"
  | "subscription.cycled"
  | "subscription.revoked"
  | "subscription.past_due"
  | "subscription.paused"
  | "subscription.resumed"
  | "subscription.migrated"
  | "refund.created"
  | "refund.updated"
  | "dispute.created"
  | "dispute.updated"
  | "product.created"
  | "product.updated"
  | "discount.created"
  | "discount.updated"
  | "discount.deleted"
  | "benefit.created"
  | "benefit.updated"
  | "benefit_grant.created"
  | "benefit_grant.cycled"
  | "benefit_grant.updated"
  | "benefit_grant.revoked"
  | "organization.updated";
/**
 * WebhookFormat
 */
export type WebhookFormat = "raw" | "discord" | "slack" | "mcp";

/**
 * Address
 */
export interface Address {
  /**
   * line1
   */
  line1?: string | null;
  /**
   * line2
   */
  line2?: string | null;
  /**
   * postal_code
   */
  postal_code?: string | null;
  /**
   * city
   */
  city?: string | null;
  /**
   * state
   */
  state?: string | null;
  /**
   * country
   */
  country: CountryAlpha2;
}

/**
 * AddressDict
 */
export interface AddressDict {
  /**
   * line1
   */
  line1?: string;
  /**
   * line2
   */
  line2?: string;
  /**
   * postal_code
   */
  postal_code?: string;
  /**
   * city
   */
  city?: string;
  /**
   * state
   */
  state?: string;
  /**
   * country
   */
  country: string;
}

/**
 * AddressInput
 */
export interface AddressInput {
  /**
   * line1
   */
  line1?: string | null;
  /**
   * line2
   */
  line2?: string | null;
  /**
   * postal_code
   */
  postal_code?: string | null;
  /**
   * city
   */
  city?: string | null;
  /**
   * state
   */
  state?: string | null;
  /**
   * country
   */
  country: CountryAlpha2Input;
}

/**
 * AlreadyActiveSubscription
 */
export interface AlreadyActiveSubscription {
  /**
   * error
   */
  error: "AlreadyActiveSubscription";
  /**
   * detail
   */
  detail: string;
}

/**
 * AlreadyActiveSubscriptionError
 */
export interface AlreadyActiveSubscriptionError {
  /**
   * error
   */
  error: "AlreadyActiveSubscriptionError";
  /**
   * detail
   */
  detail: string;
}

/**
 * AlreadyCanceledSubscription
 */
export interface AlreadyCanceledSubscription {
  /**
   * error
   */
  error: "AlreadyCanceledSubscription";
  /**
   * detail
   */
  detail: string;
}

/**
 * AmbiguousExternalBenefitID
 */
export interface AmbiguousExternalBenefitID {
  /**
   * error
   */
  error: "AmbiguousExternalBenefitID";
  /**
   * detail
   */
  detail: string;
}

/**
 * AmbiguousExternalCustomerID
 */
export interface AmbiguousExternalCustomerID {
  /**
   * error
   */
  error: "AmbiguousExternalCustomerID";
  /**
   * detail
   */
  detail: string;
}

/**
 * AmbiguousExternalMeterID
 */
export interface AmbiguousExternalMeterID {
  /**
   * error
   */
  error: "AmbiguousExternalMeterID";
  /**
   * detail
   */
  detail: string;
}

/**
 * AmbiguousExternalOrganizationID
 */
export interface AmbiguousExternalOrganizationID {
  /**
   * error
   */
  error: "AmbiguousExternalOrganizationID";
  /**
   * detail
   */
  detail: string;
}

/**
 * AmbiguousExternalProductID
 */
export interface AmbiguousExternalProductID {
  /**
   * error
   */
  error: "AmbiguousExternalProductID";
  /**
   * detail
   */
  detail: string;
}

/**
 * Schema of a custom field attached to a resource.
 */
export interface AttachedCustomField {
  /**
   * ID of the custom field.
   */
  custom_field_id: string;
  /**
   * custom_field
   */
  custom_field: CustomField;
  /**
   * Order of the custom field in the resource.
   */
  order: number;
  /**
   * Whether the value is required for this custom field.
   */
  required: boolean;
}

/**
 * Schema to attach a custom field to a resource.
 */
export interface AttachedCustomFieldCreate {
  /**
   * ID of the custom field to attach.
   */
  custom_field_id: string;
  /**
   * Whether the value is required for this custom field.
   */
  required: boolean;
}

/**
 * AuthorizeOrganization
 */
export interface AuthorizeOrganization {
  /**
   * Organization name for display, falling back to the slug and then the ID.
   */
  display_name: string;
  /**
   * id
   */
  id: string;
  /**
   * slug
   */
  slug: string | null;
  /**
   * name
   */
  name: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * AuthorizeResponseOrganization
 */
export interface AuthorizeResponseOrganization {
  /**
   * client
   */
  client: OAuth2ClientPublic;
  /**
   * sub_type
   */
  sub_type: "organization";
  /**
   * sub
   */
  sub: AuthorizeOrganization | null;
  /**
   * scopes
   */
  scopes: Scope[];
  /**
   * organizations
   */
  organizations: AuthorizeOrganization[];
  /**
   * requires_single_organization
   */
  requires_single_organization?: boolean;
  /**
   * scope_display_names
   */
  scope_display_names?: Record<string, string>;
}

/**
 * AuthorizeResponseUser
 */
export interface AuthorizeResponseUser {
  /**
   * client
   */
  client: OAuth2ClientPublic;
  /**
   * sub_type
   */
  sub_type: "user";
  /**
   * sub
   */
  sub: AuthorizeUser | null;
  /**
   * scopes
   */
  scopes: Scope[];
  /**
   * organizations
   */
  organizations: AuthorizeOrganization[];
  /**
   * requires_single_organization
   */
  requires_single_organization?: boolean;
  /**
   * scope_display_names
   */
  scope_display_names?: Record<string, string>;
}

/**
 * AuthorizeUser
 */
export interface AuthorizeUser {
  /**
   * id
   */
  id: string;
  /**
   * email
   */
  email: string;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * BadRequest
 */
export interface BadRequest {
  /**
   * error
   */
  error: "BadRequest";
  /**
   * detail
   */
  detail: string;
}

/**
 * An event created by Polar when an order is paid via customer balance.
 */
export interface BalanceCreditOrderEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.credit_order";
  /**
   * metadata
   */
  metadata: BalanceCreditOrderMetadata;
}

/**
 * BalanceCreditOrderMetadata
 */
export interface BalanceCreditOrderMetadata {
  /**
   * order_id
   */
  order_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * tax_amount
   */
  tax_amount: number;
  /**
   * tax_state
   */
  tax_state?: string | null;
  /**
   * tax_country
   */
  tax_country?: string | null;
  /**
   * fee
   */
  fee: number;
  /**
   * exchange_rate
   */
  exchange_rate?: number;
}

/**
 * An event created by Polar when an order is disputed.
 */
export interface BalanceDisputeEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.dispute";
  /**
   * metadata
   */
  metadata: BalanceDisputeMetadata;
}

/**
 * BalanceDisputeMetadata
 */
export interface BalanceDisputeMetadata {
  /**
   * transaction_id
   */
  transaction_id: string;
  /**
   * dispute_id
   */
  dispute_id: string;
  /**
   * order_id
   */
  order_id?: string;
  /**
   * order_created_at
   */
  order_created_at?: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * presentment_amount
   */
  presentment_amount: number;
  /**
   * presentment_currency
   */
  presentment_currency: string;
  /**
   * tax_amount
   */
  tax_amount: number;
  /**
   * tax_state
   */
  tax_state?: string | null;
  /**
   * tax_country
   */
  tax_country?: string | null;
  /**
   * fee
   */
  fee: number;
  /**
   * exchange_rate
   */
  exchange_rate?: number;
}

/**
 * An event created by Polar when a dispute is won and funds are reinstated.
 */
export interface BalanceDisputeReversalEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.dispute_reversal";
  /**
   * metadata
   */
  metadata: BalanceDisputeMetadata;
}

/**
 * An event created by Polar when an order is paid.
 */
export interface BalanceOrderEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.order";
  /**
   * metadata
   */
  metadata: BalanceOrderMetadata;
}

/**
 * BalanceOrderMetadata
 */
export interface BalanceOrderMetadata {
  /**
   * transaction_id
   */
  transaction_id: string;
  /**
   * order_id
   */
  order_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * net_amount
   */
  net_amount?: number;
  /**
   * currency
   */
  currency: string;
  /**
   * presentment_amount
   */
  presentment_amount: number;
  /**
   * presentment_currency
   */
  presentment_currency: string;
  /**
   * tax_amount
   */
  tax_amount: number;
  /**
   * tax_state
   */
  tax_state?: string | null;
  /**
   * tax_country
   */
  tax_country?: string | null;
  /**
   * fee
   */
  fee: number;
  /**
   * exchange_rate
   */
  exchange_rate?: number;
}

/**
 * An event created by Polar when an order is refunded.
 */
export interface BalanceRefundEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.refund";
  /**
   * metadata
   */
  metadata: BalanceRefundMetadata;
}

/**
 * BalanceRefundMetadata
 */
export interface BalanceRefundMetadata {
  /**
   * transaction_id
   */
  transaction_id: string;
  /**
   * refund_id
   */
  refund_id: string;
  /**
   * order_id
   */
  order_id?: string;
  /**
   * order_created_at
   */
  order_created_at?: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * presentment_amount
   */
  presentment_amount: number;
  /**
   * presentment_currency
   */
  presentment_currency: string;
  /**
   * refundable_amount
   */
  refundable_amount?: number;
  /**
   * tax_amount
   */
  tax_amount: number;
  /**
   * tax_state
   */
  tax_state?: string | null;
  /**
   * tax_country
   */
  tax_country?: string | null;
  /**
   * fee
   */
  fee: number;
  /**
   * exchange_rate
   */
  exchange_rate?: number;
}

/**
 * An event created by Polar when a refund is reverted.
 */
export interface BalanceRefundReversalEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "balance.refund_reversal";
  /**
   * metadata
   */
  metadata: BalanceRefundMetadata;
}

/**
 * A benefit of type `custom`.

Use it to grant any kind of benefit that doesn't fit in the other types.
 */
export interface BenefitCustom {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "custom";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitCustomProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * Schema to create a benefit of type `custom`.
 */
export interface BenefitCustomCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "custom";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitCustomCreateProperties;
}

/**
 * Properties for creating a benefit of type `custom`.
 */
export interface BenefitCustomCreateProperties {
  /**
   * note
   */
  note?: (string | null) | null;
}

/**
 * Properties for a benefit of type `custom`.
 */
export interface BenefitCustomProperties {
  /**
   * note
   */
  note: (string | null) | null;
}

/**
 * BenefitCustomPublic
 */
export interface BenefitCustomPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "custom";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitCustomSubscriber
 */
export interface BenefitCustomSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "custom";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitCustomSubscriberProperties;
}

/**
 * Properties available to subscribers for a benefit of type `custom`.
 */
export interface BenefitCustomSubscriberProperties {
  /**
   * note
   */
  note: (string | null) | null;
}

/**
 * BenefitCustomUpdate
 */
export interface BenefitCustomUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * type
   */
  type: "custom";
  /**
   * properties
   */
  properties?: BenefitCustomProperties;
}

/**
 * An event created by Polar when a benefit is cycled.
 */
export interface BenefitCycledEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.cycled";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * A benefit of type `discord`.

Use it to automatically invite your backers to a Discord server.
 */
export interface BenefitDiscord {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "discord";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitDiscordProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * BenefitDiscordCreate
 */
export interface BenefitDiscordCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "discord";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitDiscordCreateProperties;
}

/**
 * Properties to create a benefit of type `discord`.
 */
export interface BenefitDiscordCreateProperties {
  /**
   * The ID of the Discord server.
   */
  guild_id: string;
  /**
   * The ID of the Discord role to grant.
   */
  role_id: string;
  /**
   * Whether to kick the member from the Discord server on revocation.
   */
  kick_member: boolean;
}

/**
 * Properties for a benefit of type `discord`.
 */
export interface BenefitDiscordProperties {
  /**
   * The ID of the Discord server.
   */
  guild_id: string;
  /**
   * The ID of the Discord role to grant.
   */
  role_id: string;
  /**
   * Whether to kick the member from the Discord server on revocation.
   */
  kick_member: boolean;
}

/**
 * BenefitDiscordPublic
 */
export interface BenefitDiscordPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "discord";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitDiscordSubscriber
 */
export interface BenefitDiscordSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "discord";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitDiscordSubscriberProperties;
}

/**
 * Properties available to subscribers for a benefit of type `discord`.
 */
export interface BenefitDiscordSubscriberProperties {
  /**
   * The ID of the Discord server.
   */
  guild_id: string;
}

/**
 * BenefitDiscordUpdate
 */
export interface BenefitDiscordUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * type
   */
  type: "discord";
  /**
   * properties
   */
  properties?: BenefitDiscordCreateProperties;
}

/**
 * BenefitDownloadableFile
 */
export interface BenefitDownloadableFile {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * version
   */
  version: string | null;
  /**
   * service
   */
  service: "downloadable";
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * created_at
   */
  created_at: string;
  /**
   * flagged_malicious_at
   */
  flagged_malicious_at: string | null;
  /**
   * Number of distinct customers or members who downloaded the file.
   */
  downloaders: number;
  /**
   * Total number of downloads for the file.
   */
  downloads: number;
  /**
   * size_readable
   */
  size_readable: string;
}

/**
 * BenefitDownloadables
 */
export interface BenefitDownloadables {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "downloadables";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitDownloadablesProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * BenefitDownloadablesCreate
 */
export interface BenefitDownloadablesCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "downloadables";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitDownloadablesCreateProperties;
}

/**
 * BenefitDownloadablesCreateProperties
 */
export interface BenefitDownloadablesCreateProperties {
  /**
   * archived
   */
  archived?: Record<string, boolean>;
  /**
   * files
   */
  files: string[];
}

/**
 * BenefitDownloadablesProperties
 */
export interface BenefitDownloadablesProperties {
  /**
   * archived
   */
  archived: Record<string, boolean>;
  /**
   * files
   */
  files: string[];
}

/**
 * BenefitDownloadablesPublic
 */
export interface BenefitDownloadablesPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "downloadables";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitDownloadablesSubscriber
 */
export interface BenefitDownloadablesSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "downloadables";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitDownloadablesSubscriberProperties;
}

/**
 * BenefitDownloadablesSubscriberProperties
 */
export interface BenefitDownloadablesSubscriberProperties {
  /**
   * active_files
   */
  active_files: string[];
}

/**
 * BenefitDownloadablesUpdate
 */
export interface BenefitDownloadablesUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * type
   */
  type: "downloadables";
  /**
   * properties
   */
  properties?: BenefitDownloadablesCreateProperties;
}

/**
 * A benefit of type `feature_flag`.

Use it to grant feature flags with key-value metadata
that can be queried via the API and webhooks.
 */
export interface BenefitFeatureFlag {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "feature_flag";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitFeatureFlagProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * Schema to create a benefit of type `feature_flag`.
 */
export interface BenefitFeatureFlagCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "feature_flag";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitFeatureFlagCreateProperties;
}

/**
 * Properties for creating a benefit of type `feature_flag`.
 */
export interface BenefitFeatureFlagCreateProperties extends Record<string, never> {}

/**
 * Properties for a benefit of type `feature_flag`.
 */
export interface BenefitFeatureFlagProperties extends Record<string, never> {}

/**
 * BenefitFeatureFlagPublic
 */
export interface BenefitFeatureFlagPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "feature_flag";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitFeatureFlagSubscriber
 */
export interface BenefitFeatureFlagSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "feature_flag";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitFeatureFlagSubscriberProperties;
}

/**
 * Properties available to subscribers for a benefit of type `feature_flag`.
 */
export interface BenefitFeatureFlagSubscriberProperties extends Record<string, never> {}

/**
 * BenefitFeatureFlagUpdate
 */
export interface BenefitFeatureFlagUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * type
   */
  type: "feature_flag";
  /**
   * properties
   */
  properties?: BenefitFeatureFlagProperties;
}

/**
 * A benefit of type `github_repository`.

Use it to automatically invite your backers to a private GitHub repository.
 */
export interface BenefitGitHubRepository {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "github_repository";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitGitHubRepositoryProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * BenefitGitHubRepositoryCreate
 */
export interface BenefitGitHubRepositoryCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "github_repository";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitGitHubRepositoryCreateProperties;
}

/**
 * Properties to create a benefit of type `github_repository`.
 */
export interface BenefitGitHubRepositoryCreateProperties {
  /**
   * The owner of the repository.
   */
  repository_owner: string;
  /**
   * The name of the repository.
   */
  repository_name: string;
  /**
   * The permission level to grant. Read more about roles and their permissions on [GitHub documentation](https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization#permissions-for-each-role).
   */
  permission: Permission;
}

/**
 * Properties for a benefit of type `github_repository`.
 */
export interface BenefitGitHubRepositoryProperties {
  /**
   * The owner of the repository.
   */
  repository_owner: string;
  /**
   * The name of the repository.
   */
  repository_name: string;
  /**
   * The permission level to grant. Read more about roles and their permissions on [GitHub documentation](https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-repository-roles/repository-roles-for-an-organization#permissions-for-each-role).
   */
  permission: Permission;
}

/**
 * BenefitGitHubRepositoryPublic
 */
export interface BenefitGitHubRepositoryPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "github_repository";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitGitHubRepositorySubscriber
 */
export interface BenefitGitHubRepositorySubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "github_repository";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitGitHubRepositorySubscriberProperties;
}

/**
 * Properties available to subscribers for a benefit of type `github_repository`.
 */
export interface BenefitGitHubRepositorySubscriberProperties {
  /**
   * The owner of the repository.
   */
  repository_owner: string;
  /**
   * The name of the repository.
   */
  repository_name: string;
}

/**
 * BenefitGitHubRepositoryUpdate
 */
export interface BenefitGitHubRepositoryUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * type
   */
  type: "github_repository";
  /**
   * properties
   */
  properties?: BenefitGitHubRepositoryCreateProperties;
}

/**
 * BenefitGrant
 */
export interface BenefitGrant {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: Benefit;
  /**
   * properties
   */
  properties:
    | BenefitGrantDiscordProperties
    | BenefitGrantGitHubRepositoryProperties
    | BenefitGrantDownloadablesProperties
    | BenefitGrantLicenseKeysProperties
    | BenefitGrantCustomProperties
    | BenefitGrantFeatureFlagProperties
    | BenefitGrantSlackSharedChannelProperties;
}

/**
 * BenefitGrantAlreadyExists
 */
export interface BenefitGrantAlreadyExists {
  /**
   * error
   */
  error: "BenefitGrantAlreadyExists";
  /**
   * detail
   */
  detail: string;
}

/**
 * Manually grant a benefit using Polar IDs.
 */
export interface BenefitGrantCreate {
  /**
   * The ID of the customer.
   */
  customer_id: string;
  /**
   * The ID of the benefit.
   */
  benefit_id: string;
  /**
   * The ID of the member receiving the benefit. If not provided, the benefit is granted to the customer's owner.
   */
  member_id?: string | null;
}

/**
 * Manually grant a benefit using external IDs.
 */
export interface BenefitGrantCreateExternal<R extends References = NoConfig> {
  /**
   * The ID of the customer in your system.
   */
  external_customer_id: string;
  /**
   * The ID of the benefit in your system. Resolves to the current version of the benefit.
   */
  external_benefit_id: CatalogReference<R, "benefits">;
  /**
   * The ID of the member in your system, scoped to the customer. If not provided, the benefit is granted to the customer's owner.
   */
  external_member_id?: string | null;
  /**
   * The ID of the organization owning the customer and benefit. **Required unless your credential identifies one organization.** Omit this field when using an organization token.
   */
  organization_id?: string | null;
}

/**
 * BenefitGrantCustomProperties
 */
export interface BenefitGrantCustomProperties extends Record<string, never> {}

/**
 * BenefitGrantCustomWebhook
 */
export interface BenefitGrantCustomWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitCustom;
  /**
   * properties
   */
  properties: BenefitGrantCustomProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantCustomProperties | null;
}

/**
 * BenefitGrantDiscordProperties
 */
export interface BenefitGrantDiscordProperties {
  /**
   * account_id
   */
  account_id?: string | null;
  /**
   * guild_id
   */
  guild_id?: string;
  /**
   * role_id
   */
  role_id?: string;
  /**
   * granted_account_id
   */
  granted_account_id?: string;
}

/**
 * BenefitGrantDiscordWebhook
 */
export interface BenefitGrantDiscordWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitDiscord;
  /**
   * properties
   */
  properties: BenefitGrantDiscordProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantDiscordProperties | null;
}

/**
 * BenefitGrantDownloadablesProperties
 */
export interface BenefitGrantDownloadablesProperties {
  /**
   * files
   */
  files?: string[];
}

/**
 * BenefitGrantDownloadablesWebhook
 */
export interface BenefitGrantDownloadablesWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitDownloadables;
  /**
   * properties
   */
  properties: BenefitGrantDownloadablesProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantDownloadablesProperties | null;
}

/**
 * BenefitGrantError
 */
export interface BenefitGrantError {
  /**
   * message
   */
  message: string;
  /**
   * type
   */
  type: string;
  /**
   * timestamp
   */
  timestamp: string;
}

/**
 * BenefitGrantFeatureFlagProperties
 */
export interface BenefitGrantFeatureFlagProperties extends Record<string, never> {}

/**
 * BenefitGrantFeatureFlagWebhook
 */
export interface BenefitGrantFeatureFlagWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitFeatureFlag;
  /**
   * properties
   */
  properties: BenefitGrantFeatureFlagProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantFeatureFlagProperties | null;
}

/**
 * BenefitGrantGitHubRepositoryProperties
 */
export interface BenefitGrantGitHubRepositoryProperties {
  /**
   * account_id
   */
  account_id?: string | null;
  /**
   * repository_owner
   */
  repository_owner?: string;
  /**
   * repository_name
   */
  repository_name?: string;
  /**
   * permission
   */
  permission?: Permission;
  /**
   * granted_account_id
   */
  granted_account_id?: string;
}

/**
 * BenefitGrantGitHubRepositoryWebhook
 */
export interface BenefitGrantGitHubRepositoryWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitGitHubRepository;
  /**
   * properties
   */
  properties: BenefitGrantGitHubRepositoryProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantGitHubRepositoryProperties | null;
}

/**
 * BenefitGrantLicenseKeysProperties
 */
export interface BenefitGrantLicenseKeysProperties {
  /**
   * user_provided_key
   */
  user_provided_key?: string;
  /**
   * license_key_id
   */
  license_key_id?: string;
  /**
   * display_key
   */
  display_key?: string;
}

/**
 * BenefitGrantLicenseKeysWebhook
 */
export interface BenefitGrantLicenseKeysWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitLicenseKeys;
  /**
   * properties
   */
  properties: BenefitGrantLicenseKeysProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantLicenseKeysProperties | null;
}

/**
 * BenefitGrantMetadata
 */
export interface BenefitGrantMetadata {
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * benefit_grant_id
   */
  benefit_grant_id: string;
  /**
   * benefit_type
   */
  benefit_type: BenefitType;
  /**
   * member_id
   */
  member_id?: string;
}

/**
 * BenefitGrantMeterCreditProperties
 */
export interface BenefitGrantMeterCreditProperties {
  /**
   * last_credited_meter_id
   */
  last_credited_meter_id?: string;
  /**
   * last_credited_units
   */
  last_credited_units?: number;
  /**
   * last_credited_at
   */
  last_credited_at?: string;
}

/**
 * BenefitGrantMeterCreditWebhook
 */
export interface BenefitGrantMeterCreditWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitMeterCredit;
  /**
   * properties
   */
  properties: BenefitGrantMeterCreditProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantMeterCreditProperties | null;
}

/**
 * BenefitGrantSlackSharedChannelProperties
 */
export interface BenefitGrantSlackSharedChannelProperties {
  /**
   * invited_email
   */
  invited_email?: string;
  /**
   * channel_id
   */
  channel_id?: string;
  /**
   * channel_name
   */
  channel_name?: string;
  /**
   * invite_id
   */
  invite_id?: string;
  /**
   * invite_url
   */
  invite_url?: string;
  /**
   * connected_team_id
   */
  connected_team_id?: string;
}

/**
 * BenefitGrantSlackSharedChannelWebhook
 */
export interface BenefitGrantSlackSharedChannelWebhook {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * The timestamp when the benefit was granted. If `None`, the benefit is not granted.
   */
  granted_at?: string | null;
  /**
   * Whether the benefit is granted.
   */
  is_granted: boolean;
  /**
   * The timestamp when the benefit was revoked. If `None`, the benefit is not revoked.
   */
  revoked_at?: string | null;
  /**
   * Whether the benefit is revoked.
   */
  is_revoked: boolean;
  /**
   * The ID of the subscription that granted this benefit.
   */
  subscription_id: string | null;
  /**
   * The ID of the order that granted this benefit.
   */
  order_id: string | null;
  /**
   * The ID of the customer concerned by this grant.
   */
  customer_id: string;
  /**
   * The ID of the member concerned by this grant.
   */
  member_id?: string | null;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The error information if the benefit grant failed with an unrecoverable error.
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: Customer;
  /**
   * member
   */
  member?: Member | null;
  /**
   * benefit
   */
  benefit: BenefitSlackSharedChannel;
  /**
   * properties
   */
  properties: BenefitGrantSlackSharedChannelProperties;
  /**
   * previous_properties
   */
  previous_properties?: BenefitGrantSlackSharedChannelProperties | null;
}

/**
 * BenefitGrantUpdate
 */
export interface BenefitGrantUpdate {
  /**
   * Set to None to undo a manual revocation.
   */
  manually_revoked_at?: null;
}

/**
 * An event created by Polar when a benefit is granted to a customer.
 */
export interface BenefitGrantedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.granted";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * BenefitLicenseKeyActivationCreateProperties
 */
export interface BenefitLicenseKeyActivationCreateProperties {
  /**
   * limit
   */
  limit: number;
  /**
   * enable_customer_admin
   */
  enable_customer_admin: boolean;
}

/**
 * BenefitLicenseKeyActivationProperties
 */
export interface BenefitLicenseKeyActivationProperties {
  /**
   * limit
   */
  limit: number;
  /**
   * enable_customer_admin
   */
  enable_customer_admin: boolean;
}

/**
 * BenefitLicenseKeyExpirationProperties
 */
export interface BenefitLicenseKeyExpirationProperties {
  /**
   * ttl
   */
  ttl: number;
  /**
   * timeframe
   */
  timeframe: Timeframe;
}

/**
 * BenefitLicenseKeys
 */
export interface BenefitLicenseKeys {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "license_keys";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitLicenseKeysProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * BenefitLicenseKeysCreate
 */
export interface BenefitLicenseKeysCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "license_keys";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitLicenseKeysCreateProperties;
}

/**
 * BenefitLicenseKeysCreateProperties
 */
export interface BenefitLicenseKeysCreateProperties {
  /**
   * prefix
   */
  prefix?: string | null;
  /**
   * expires
   */
  expires?: BenefitLicenseKeyExpirationProperties | null;
  /**
   * activations
   */
  activations?: BenefitLicenseKeyActivationCreateProperties | null;
  /**
   * limit_usage
   */
  limit_usage?: number | null;
}

/**
 * BenefitLicenseKeysProperties
 */
export interface BenefitLicenseKeysProperties {
  /**
   * prefix
   */
  prefix: string | null;
  /**
   * expires
   */
  expires: BenefitLicenseKeyExpirationProperties | null;
  /**
   * activations
   */
  activations: BenefitLicenseKeyActivationProperties | null;
  /**
   * limit_usage
   */
  limit_usage: number | null;
}

/**
 * BenefitLicenseKeysPublic
 */
export interface BenefitLicenseKeysPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "license_keys";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitLicenseKeysSubscriber
 */
export interface BenefitLicenseKeysSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "license_keys";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitLicenseKeysSubscriberProperties;
}

/**
 * BenefitLicenseKeysSubscriberProperties
 */
export interface BenefitLicenseKeysSubscriberProperties {
  /**
   * prefix
   */
  prefix: string | null;
  /**
   * expires
   */
  expires: BenefitLicenseKeyExpirationProperties | null;
  /**
   * activations
   */
  activations: BenefitLicenseKeyActivationProperties | null;
  /**
   * limit_usage
   */
  limit_usage: number | null;
}

/**
 * BenefitLicenseKeysUpdate
 */
export interface BenefitLicenseKeysUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * type
   */
  type: "license_keys";
  /**
   * properties
   */
  properties?: BenefitLicenseKeysCreateProperties;
}

/**
 * An event created by Polar when a benefit grant is created manually.
 */
export interface BenefitManuallyGrantedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.manually_granted";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * An event created by Polar when a benefit grant is manually revoked.
 */
export interface BenefitManuallyRevokedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.manually_revoked";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * A benefit of type `meter_unit`.

Use it to grant a number of units on a specific meter.
 */
export interface BenefitMeterCredit {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "meter_credit";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitMeterCreditProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * Schema to create a benefit of type `meter_unit`.
 */
export interface BenefitMeterCreditCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "meter_credit";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitMeterCreditCreateProperties;
}

/**
 * Properties for creating a benefit of type `meter_unit`.
 */
export interface BenefitMeterCreditCreateProperties {
  /**
   * units
   */
  units: number;
  /**
   * rollover
   */
  rollover: boolean;
  /**
   * prorate
   */
  prorate?: boolean;
  /**
   * meter_id
   */
  meter_id: string;
}

/**
 * Properties for a benefit of type `meter_unit`.
 */
export interface BenefitMeterCreditProperties {
  /**
   * units
   */
  units: number;
  /**
   * rollover
   */
  rollover: boolean;
  /**
   * prorate
   */
  prorate?: boolean;
  /**
   * meter_id
   */
  meter_id: string;
}

/**
 * A benefit of type `meter_credit`.

Grants a number of units on a specific meter.
 */
export interface BenefitMeterCreditPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "meter_credit";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * properties
   */
  properties: BenefitMeterCreditPublicProperties;
}

/**
 * Properties for a benefit of type `meter_credit`.
 */
export interface BenefitMeterCreditPublicProperties {
  /**
   * units
   */
  units: number;
  /**
   * meter_id
   */
  meter_id: string;
}

/**
 * BenefitMeterCreditSubscriber
 */
export interface BenefitMeterCreditSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "meter_credit";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitMeterCreditSubscriberProperties;
}

/**
 * Properties available to subscribers for a benefit of type `meter_unit`.
 */
export interface BenefitMeterCreditSubscriberProperties {
  /**
   * units
   */
  units: number;
  /**
   * rollover
   */
  rollover: boolean;
  /**
   * prorate
   */
  prorate?: boolean;
  /**
   * meter_id
   */
  meter_id: string;
}

/**
 * BenefitMeterCreditUpdate
 */
export interface BenefitMeterCreditUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * type
   */
  type: "meter_credit";
  /**
   * properties
   */
  properties?: BenefitMeterCreditCreateProperties;
}

/**
 * An event created by Polar when a benefit is revoked from a customer.
 */
export interface BenefitRevokedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.revoked";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * BenefitSlackSharedChannel
 */
export interface BenefitSlackSharedChannel {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "slack_shared_channel";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility: BenefitVisibility;
  /**
   * ID of the catalog that introduced this version of the benefit. None for benefits not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the benefit.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: BenefitSlackSharedChannelProperties;
  /**
   * visibility_configurable
   */
  visibility_configurable: boolean;
}

/**
 * BenefitSlackSharedChannelCreate
 */
export interface BenefitSlackSharedChannelCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "slack_shared_channel";
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description: string;
  /**
   * The ID of the organization owning the benefit. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The visibility of the benefit in the customer portal.
   */
  visibility?: BenefitVisibility | null;
  /**
   * properties
   */
  properties: BenefitSlackSharedChannelCreateProperties;
}

/**
 * BenefitSlackSharedChannelCreateProperties
 */
export interface BenefitSlackSharedChannelCreateProperties {
  /**
   * Polar Slack integration to use for this benefit.
   */
  slack_integration_id: string;
  /**
   * channel_name_template
   */
  channel_name_template: string;
  /**
   * private
   */
  private?: boolean;
  /**
   * welcome_message
   */
  welcome_message?: string | null;
  /**
   * archive_on_revoke
   */
  archive_on_revoke?: boolean;
  /**
   * team_invitees
   */
  team_invitees?: string[];
}

/**
 * BenefitSlackSharedChannelProperties
 */
export interface BenefitSlackSharedChannelProperties {
  /**
   * Polar Slack integration linked to this benefit.
   */
  slack_integration_id: string;
  /**
   * Template for the channel name. Supports placeholders: {customer_name}, {customer_email_local}, and {metadata.<key>} for any value stored in customer user metadata.
   */
  channel_name_template: string;
  /**
   * Create the channel as private (recommended).
   */
  private?: boolean;
  /**
   * Optional message posted to the channel right after creation.
   */
  welcome_message?: string | null;
  /**
   * Archive the channel when the benefit is revoked.
   */
  archive_on_revoke?: boolean;
  /**
   * Slack user IDs from the merchant workspace to invite to every channel created for this benefit.
   */
  team_invitees?: string[];
}

/**
 * BenefitSlackSharedChannelPublic
 */
export interface BenefitSlackSharedChannelPublic {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "slack_shared_channel";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
}

/**
 * BenefitSlackSharedChannelSubscriber
 */
export interface BenefitSlackSharedChannelSubscriber {
  /**
   * The ID of the benefit.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * type
   */
  type: "slack_shared_channel";
  /**
   * The description of the benefit.
   */
  description: string;
  /**
   * Whether the benefit is selectable when creating a product.
   */
  selectable: boolean;
  /**
   * Whether the benefit is deletable.
   */
  deletable: boolean;
  /**
   * Whether the benefit is deleted.
   */
  is_deleted: boolean;
  /**
   * The ID of the organization owning the benefit.
   */
  organization_id: string;
  /**
   * organization
   */
  organization: BenefitSubscriberOrganization;
  /**
   * properties
   */
  properties: BenefitSlackSharedChannelSubscriberProperties;
}

/**
 * BenefitSlackSharedChannelSubscriberProperties
 */
export interface BenefitSlackSharedChannelSubscriberProperties extends Record<string, never> {}

/**
 * BenefitSlackSharedChannelUpdate
 */
export interface BenefitSlackSharedChannelUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The description of the benefit. Will be displayed on products having this benefit.
   */
  description?: string;
  /**
   * type
   */
  type: "slack_shared_channel";
  /**
   * properties
   */
  properties?: BenefitSlackSharedChannelCreateProperties;
}

/**
 * BenefitSubscriberOrganization
 */
export interface BenefitSubscriberOrganization {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Organization name for display, falling back to the slug and then the ID.
   */
  display_name: string;
  /**
   * Organization name shown in checkout, customer portal, emails etc.
   */
  name: string | null;
  /**
   * Organization slug used in checkout, the customer portal and card statements.
   */
  slug: string | null;
  /**
   * Avatar URL shown in checkout, customer portal, emails etc.
   */
  avatar_url: string | null;
  /**
   * Proration behavior applied when customer updates their subscription from the portal.
   */
  proration_behavior: SubscriptionProrationBehavior | "auto";
  /**
   * Whether customers can update their subscriptions from the customer portal.
   */
  allow_customer_updates: boolean;
}

/**
 * An event created by Polar when a manual revocation is cleared.
 */
export interface BenefitUnrevokedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.unrevoked";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * An event created by Polar when a benefit is updated.
 */
export interface BenefitUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "benefit.updated";
  /**
   * metadata
   */
  metadata: BenefitGrantMetadata;
}

/**
 * CannotCreateOrganizationError
 */
export interface CannotCreateOrganizationError {
  /**
   * error
   */
  error: "CannotCreateOrganizationError";
  /**
   * detail
   */
  detail: string;
}

/**
 * Schema of a payment with a card payment method.
 */
export interface CardPayment {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The payment processor.
   */
  processor: PaymentProcessor;
  /**
   * The payment status.
   */
  status: PaymentStatus;
  /**
   * The payment amount in cents.
   */
  amount: number;
  /**
   * The payment currency
   */
  currency: string;
  /**
   * The payment method used.
   */
  method: "card";
  /**
   * What initiated this payment attempt, e.g. initial purchase, subscription renewal, or an automated dunning retry.
   */
  trigger: PaymentTrigger | null;
  /**
   * Error code, if the payment was declined.
   */
  decline_reason: string | null;
  /**
   * Human-readable error message, if the payment was declined.
   */
  decline_message: string | null;
  /**
   * The ID of the organization that owns the payment.
   */
  organization_id: string;
  /**
   * The ID of the checkout session associated with this payment.
   */
  checkout_id: string | null;
  /**
   * The ID of the order associated with this payment.
   */
  order_id: string | null;
  /**
   * Additional metadata from the payment processor for internal use.
   */
  processor_metadata?: Record<string, unknown>;
  /**
   * Additional metadata for the card payment method.
   */
  method_metadata: CardPaymentMetadata;
}

/**
 * Additional metadata for a card payment method.
 */
export interface CardPaymentMetadata {
  /**
   * The brand of the card used for the payment.
   */
  brand: string;
  /**
   * The last 4 digits of the card number.
   */
  last4: string;
  /**
   * The digital wallet the card was paid through, if any, e.g. Apple Pay or Google Pay.
   */
  wallet: string | null;
}

/**
 * Checkout session data retrieved using an access token.
 */
export interface Checkout {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * Payment processor used.
   */
  payment_processor: PaymentProcessor;
  /**
   * 
        Status of the checkout session.

        - Open: the checkout session was opened.
        - Expired: the checkout session was expired and is no more accessible.
        - Confirmed: the user on the checkout session clicked Pay. This is not indicative of the payment's success status.
        - Failed: the checkout definitely failed for technical reasons and cannot be retried. In most cases, this state is never reached.
        - Succeeded: the payment on the checkout was performed successfully.
        
   */
  status: CheckoutStatus;
  /**
   * Client secret used to update and complete the checkout session from the client.
   */
  client_secret: string;
  /**
   * URL where the customer can access the checkout session.
   */
  url: string;
  /**
   * Expiration date and time of the checkout session.
   */
  expires_at: string;
  /**
   * URL where the customer will be redirected after a successful payment.
   */
  success_url: string;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url: string | null;
  /**
   * When checkout is embedded, represents the Origin of the page embedding the checkout. Used as a security measure to send messages only to the embedding page.
   */
  embed_origin: string | null;
  /**
   * Amount in cents, before discounts and taxes.
   */
  amount: number;
  /**
   * Predefined number of seats (works with seat-based pricing only)
   */
  seats?: number | null;
  /**
   * Minimum number of seats (works with seat-based pricing only)
   */
  min_seats?: number | null;
  /**
   * Maximum number of seats (works with seat-based pricing only)
   */
  max_seats?: number | null;
  /**
   * Predefined number of units (works with unit-based pricing only)
   */
  units: number | null;
  /**
   * Minimum number of units (works with unit-based pricing only)
   */
  min_units: number | null;
  /**
   * Maximum number of units (works with unit-based pricing only)
   */
  max_units: number | null;
  /**
   * Discount amount in cents.
   */
  discount_amount: number;
  /**
   * Amount in cents, after discounts but before taxes.
   */
  net_amount: number;
  /**
   * Sales tax amount in cents. If `null`, it means there is no enough information yet to calculate it.
   */
  tax_amount: number | null;
  /**
   * Tax behavior of the checkout. `inclusive` means the price includes tax, `exclusive` means tax is added on top. If `null`, tax is not yet calculated.
   */
  tax_behavior: TaxBehavior | null;
  /**
   * Amount in cents, after discounts and taxes.
   */
  total_amount: number;
  /**
   * Currency code of the checkout session.
   */
  currency: string;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial: boolean | null;
  /**
   * Interval unit of the trial period, if any. This value is either set from the checkout, if `trial_interval` is set, or from the selected product.
   */
  active_trial_interval: TrialInterval | null;
  /**
   * Number of interval units of the trial period, if any. This value is either set from the checkout, if `trial_interval_count` is set, or from the selected product.
   */
  active_trial_interval_count: number | null;
  /**
   * End date and time of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * ID of the organization owning the checkout session.
   */
  organization_id: string;
  /**
   * ID of the product to checkout.
   */
  product_id: string | null;
  /**
   * ID of the discount applied to the checkout.
   */
  discount_id: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address: boolean;
  /**
   * Whether the discount is applicable to the checkout. Typically, free and custom prices are not discountable.
   */
  is_discount_applicable: boolean;
  /**
   * Whether the product price is free, regardless of discounts.
   */
  is_free_product_price: boolean;
  /**
   * Whether the checkout requires payment, e.g. in case of free products or discounts that cover the total amount.
   */
  is_payment_required: boolean;
  /**
   * Whether the checkout requires setting up a payment method, regardless of the amount, e.g. subscriptions that have first free cycles.
   */
  is_payment_setup_required: boolean;
  /**
   * Whether the checkout requires a payment form, whether because of a payment or payment method setup.
   */
  is_payment_form_required: boolean;
  /**
   * customer_id
   */
  customer_id: string | null;
  /**
   * Whether the customer is a business or an individual. If `true`, the customer will be required to fill their full billing address and billing name.
   */
  is_business_customer: boolean;
  /**
   * Name of the customer.
   */
  customer_name: string | null;
  /**
   * Email address of the customer.
   */
  customer_email: string | null;
  /**
   * customer_ip_address
   */
  customer_ip_address: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name: string | null;
  /**
   * customer_billing_address
   */
  customer_billing_address: Address | null;
  /**
   * customer_tax_id
   */
  customer_tax_id: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type: string | null;
  /**
   * payment_processor_metadata
   */
  payment_processor_metadata: Record<string, string>;
  /**
   * Determine which billing address fields should be disabled, optional or required in the checkout form.
   */
  billing_address_fields: CheckoutBillingAddressFields;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * ID of the customer in your system. If a matching customer exists on Polar, the resulting order will be linked to this customer. Otherwise, a new customer will be created with this external ID set.
   */
  external_customer_id: string | null;
  /**
   * List of products available to select.
   */
  products: CheckoutProduct[];
  /**
   * Product selected to checkout.
   */
  product: CheckoutProduct | null;
  /**
   * Price of the selected product.
   */
  product_price: ProductPrice | null;
  /**
   * Mapping of product IDs to their list of prices.
   */
  prices: Record<string, ProductPrice[]> | null;
  /**
   * discount
   */
  discount:
    | (
        | CheckoutDiscountFixedOnceForeverDuration
        | CheckoutDiscountFixedRepeatDuration
        | CheckoutDiscountPercentageOnceForeverDuration
        | CheckoutDiscountPercentageRepeatDuration
      )
    | null;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * attached_custom_fields
   */
  attached_custom_fields: AttachedCustomField[] | null;
  /**
   * customer_metadata
   */
  customer_metadata: Record<string, string | number | boolean>;
}

/**
 * CheckoutBillingAddressFields
 */
export interface CheckoutBillingAddressFields {
  /**
   * country
   */
  country: BillingAddressFieldMode;
  /**
   * state
   */
  state: BillingAddressFieldMode;
  /**
   * city
   */
  city: BillingAddressFieldMode;
  /**
   * postal_code
   */
  postal_code: BillingAddressFieldMode;
  /**
   * line1
   */
  line1: BillingAddressFieldMode;
  /**
   * line2
   */
  line2: BillingAddressFieldMode;
}

/**
 * Confirm a checkout session using a Stripe shared payment token granted by an agent.

Subscriptions require a recurring token matching the product's interval and
currency, which is then charged on every renewal. On a trial, the token is
first charged when the trial ends. Not supported for free checkouts.
 */
export interface CheckoutConfirmSharedPaymentToken<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the product to checkout. Must be present in the checkout's product list.
   */
  product_id?: string;
  /**
   * Amount in cents, before discounts and taxes. Only useful for custom prices, it'll be ignored for fixed and free prices.
   */
  amount?: number;
  /**
   * Number of seats for seat-based pricing.
   */
  seats?: number;
  /**
   * Number of units for unit-based pricing.
   */
  units?: number;
  /**
   * is_business_customer
   */
  is_business_customer?: boolean;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * Billing address of the customer.
   */
  customer_billing_address?: AddressInput;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type?: string | null;
  /**
   * Discount code to apply to the checkout.
   */
  discount_code?: string | null;
  /**
   * Disable the trial period for the checkout session. It's mainly useful when the trial is blocked because the customer already redeemed one.
   */
  allow_trial?: false;
  /**
   * ID of the Stripe shared payment token (`spt_...`).
   */
  shared_payment_token_id: string;
}

/**
 * Confirm a checkout session using a Stripe confirmation token.
 */
export interface CheckoutConfirmStripe<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the product to checkout. Must be present in the checkout's product list.
   */
  product_id?: string;
  /**
   * Amount in cents, before discounts and taxes. Only useful for custom prices, it'll be ignored for fixed and free prices.
   */
  amount?: number;
  /**
   * Number of seats for seat-based pricing.
   */
  seats?: number;
  /**
   * Number of units for unit-based pricing.
   */
  units?: number;
  /**
   * is_business_customer
   */
  is_business_customer?: boolean;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * Billing address of the customer.
   */
  customer_billing_address?: AddressInput;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type?: string | null;
  /**
   * Discount code to apply to the checkout.
   */
  discount_code?: string | null;
  /**
   * Disable the trial period for the checkout session. It's mainly useful when the trial is blocked because the customer already redeemed one.
   */
  allow_trial?: false;
  /**
   * ID of the Stripe confirmation token. Required for fixed prices and custom prices.
   */
  confirmation_token_id?: string;
}

/**
 * An event created by Polar when a checkout is created.
 */
export interface CheckoutCreatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "checkout.created";
  /**
   * metadata
   */
  metadata: CheckoutCreatedMetadata;
}

/**
 * CheckoutCreatedMetadata
 */
export interface CheckoutCreatedMetadata {
  /**
   * checkout_id
   */
  checkout_id: string;
  /**
   * checkout_status
   */
  checkout_status: string;
  /**
   * product_id
   */
  product_id?: string;
}

/**
 * Schema for a fixed amount discount that is applied once or forever.
 */
export interface CheckoutDiscountFixedOnceForeverDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * name
   */
  name: string;
  /**
   * code
   */
  code: string | null;
}

/**
 * Schema for a fixed amount discount that is applied on every invoice
for a certain number of months.
 */
export interface CheckoutDiscountFixedRepeatDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * name
   */
  name: string;
  /**
   * code
   */
  code: string | null;
}

/**
 * Schema for a percentage discount that is applied once or forever.
 */
export interface CheckoutDiscountPercentageOnceForeverDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * name
   */
  name: string;
  /**
   * code
   */
  code: string | null;
}

/**
 * Schema for a percentage discount that is applied on every invoice
for a certain number of months.
 */
export interface CheckoutDiscountPercentageRepeatDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * name
   */
  name: string;
  /**
   * code
   */
  code: string | null;
}

/**
 * Checkout link data.
 */
export interface CheckoutLink {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Payment processor used.
   */
  payment_processor: PaymentProcessor;
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details. If `null`, the product's setting is used.
   */
  trial_payment_setup_required: boolean | null;
  /**
   * Client secret used to access the checkout link.
   */
  client_secret: string;
  /**
   * URL where the customer will be redirected after a successful payment.
   */
  success_url: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url: string | null;
  /**
   * Optional label to distinguish links internally
   */
  label: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting.
   */
  require_billing_address: boolean;
  /**
   * ID of the discount to apply to the checkout. If the discount is not applicable anymore when opening the checkout link, it'll be ignored.
   */
  discount_id: string | null;
  /**
   * Preconfigured number of seats for seat-based pricing. When set, checkout sessions created from this link are locked to this number of seats and the customer won't be able to change it. All products on the link must use seat-based pricing and allow this number of seats. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  seats: number | null;
  /**
   * Preconfigured number of units for unit-based pricing. When set, checkout sessions created from this link are locked to this number of units and the customer won't be able to change it. All products on the link must use unit-based pricing and allow this number of units. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  units: number | null;
  /**
   * The organization ID.
   */
  organization_id: string;
  /**
   * products
   */
  products: CheckoutLinkProduct[];
  /**
   * discount
   */
  discount:
    | (
        | DiscountFixedOnceForeverDurationBase
        | DiscountFixedRepeatDurationBase
        | DiscountPercentageOnceForeverDurationBase
        | DiscountPercentageRepeatDurationBase
      )
    | null;
  /**
   * url
   */
  url: string;
}

/**
 * Schema to create a new checkout link.
 */
export interface CheckoutLinkCreateProducts {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details. If `null`, the product's setting is used.
   */
  trial_payment_setup_required?: boolean | null;
  /**
   * Payment processor to use. Currently only Stripe is supported.
   */
  payment_processor: "stripe";
  /**
   * Optional label to distinguish links internally
   */
  label?: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes?: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting.
   */
  require_billing_address?: boolean;
  /**
   * ID of the discount to apply to the checkout. If the discount is not applicable anymore when opening the checkout link, it'll be ignored.
   */
  discount_id?: string | null;
  /**
   * Preconfigured number of seats for seat-based pricing. When set, checkout sessions created from this link are locked to this number of seats and the customer won't be able to change it. All products on the link must use seat-based pricing and allow this number of seats. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  seats?: number | null;
  /**
   * Preconfigured number of units for unit-based pricing. When set, checkout sessions created from this link are locked to this number of units and the customer won't be able to change it. All products on the link must use unit-based pricing and allow this number of units. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  units?: number | null;
  /**
   * URL where the customer will be redirected after a successful payment.You can add the `checkout_id={CHECKOUT_ID}` query parameter to retrieve the checkout session id.
   */
  success_url?: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url?: string | null;
  /**
   * List of products that will be available to select at checkout.
   */
  products: string[];
}

/**
 * Product data for a checkout link.
 */
export interface CheckoutLinkProduct {
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * List of prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: BenefitPublic[];
  /**
   * List of medias associated to the product.
   */
  medias: ProductMediaFileRead[];
}

/**
 * Schema to update an existing checkout link.
 */
export interface CheckoutLinkUpdate {
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details. If `null`, the product's setting is used.
   */
  trial_payment_setup_required?: boolean | null;
  /**
   * List of products that will be available to select at checkout.
   */
  products?: string[];
  /**
   * label
   */
  label?: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes?: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting.
   */
  require_billing_address?: boolean;
  /**
   * ID of the discount to apply to the checkout. If the discount is not applicable anymore when opening the checkout link, it'll be ignored.
   */
  discount_id?: string | null;
  /**
   * Preconfigured number of seats for seat-based pricing. When set, checkout sessions created from this link are locked to this number of seats and the customer won't be able to change it. All products on the link must use seat-based pricing and allow this number of seats. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  seats?: number | null;
  /**
   * Preconfigured number of units for unit-based pricing. When set, checkout sessions created from this link are locked to this number of units and the customer won't be able to change it. All products on the link must use unit-based pricing and allow this number of units. If the products no longer accommodate this value when the link is opened, it'll be ignored.
   */
  units?: number | null;
  /**
   * URL where the customer will be redirected after a successful payment.You can add the `checkout_id={CHECKOUT_ID}` query parameter to retrieve the checkout session id.
   */
  success_url?: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url?: string | null;
}

/**
 * CheckoutLocked
 */
export interface CheckoutLocked {
  /**
   * error
   */
  error: "CheckoutLocked";
  /**
   * detail
   */
  detail: string;
}

/**
 * CheckoutOrganization
 */
export interface CheckoutOrganization {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Organization name for display, falling back to the slug and then the ID.
   */
  display_name: string;
  /**
   * Organization name shown in checkout, customer portal, emails etc.
   */
  name: string | null;
  /**
   * Organization slug used in checkout, the customer portal and card statements.
   */
  slug: string | null;
  /**
   * Avatar URL shown in checkout, customer portal, emails etc.
   */
  avatar_url: string | null;
  /**
   * Proration behavior applied when customer updates their subscription from the portal.
   */
  proration_behavior: SubscriptionProrationBehavior | "auto";
  /**
   * Whether customers can update their subscriptions from the customer portal.
   */
  allow_customer_updates: boolean;
  /**
   * Whether this organization has a Polar-hosted customer portal.
   */
  has_hosted_portal: boolean;
  /**
   * Whether the organization can accept payments.
   */
  payment_ready: boolean;
  /**
   * Why the organization can't accept payments.
   */
  payment_unavailable_reason: OrganizationPaymentUnavailableReason | null;
}

/**
 * Product data for a checkout session.
 */
export interface CheckoutProduct {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the product. None for products not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the product.
   */
  is_current: boolean;
  /**
   * List of prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: BenefitPublic[];
  /**
   * List of medias associated to the product.
   */
  medias: ProductMediaFileRead[];
}

/**
 * Create a new checkout session from a list of products.
Customers will be able to switch between those products.

Metadata set on the checkout will be copied
to the resulting order and/or subscription.
 */
export interface CheckoutProductsCreate<R extends References = NoConfig> {
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the discount to apply to the checkout.
   */
  discount_id?: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes?: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address?: boolean;
  /**
   * amount
   */
  amount?: number | null;
  /**
   * Predefined number of seats (works with seat-based pricing only)
   */
  seats?: number | null;
  /**
   * Minimum number of seats (works with seat-based pricing only)
   */
  min_seats?: number | null;
  /**
   * Maximum number of seats (works with seat-based pricing only)
   */
  max_seats?: number | null;
  /**
   * Predefined number of units (works with unit-based pricing only)
   */
  units?: number | null;
  /**
   * Minimum number of units (works with unit-based pricing only)
   */
  min_units?: number | null;
  /**
   * Maximum number of units (works with unit-based pricing only)
   */
  max_units?: number | null;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial?: boolean;
  /**
   * ID of an existing customer in the organization. The customer data will be pre-filled in the checkout form. The resulting order will be linked to this customer. Can't be combined with `external_customer_id`.
   */
  customer_id?: string | null;
  /**
   * Whether the customer is a business or an individual. If `true`, the customer will be required to fill their full billing address and billing name.
   */
  is_business_customer?: boolean;
  /**
   * ID of the customer in your system. If a matching customer exists on Polar, the resulting order will be linked to this customer. Otherwise, a new customer will be created with this external ID set. Can't be combined with `customer_id`.
   */
  external_customer_id?: string | null;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_ip_address
   */
  customer_ip_address?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * customer_billing_address
   */
  customer_billing_address?: AddressInput | null;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * Key-value object allowing you to store additional information that'll be copied to the created customer.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  customer_metadata?: Record<string, string | number | boolean>;
  /**
   * ID of a subscription to upgrade. It must be on a free pricing. If checkout is successful, metadata set on this checkout will be copied to the subscription, and existing keys will be overwritten.
   */
  subscription_id?: string | null;
  /**
   * URL where the customer will be redirected after a successful payment.You can add the `checkout_id={CHECKOUT_ID}` query parameter to retrieve the checkout session id.
   */
  success_url?: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url?: string | null;
  /**
   * If you plan to embed the checkout session, set this to the Origin of the embedding page. It'll allow the Polar iframe to communicate with the parent page.
   */
  embed_origin?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * currency
   */
  currency?: PresentmentCurrency | null;
  /**
   * List of product IDs available to select at that checkout. The first one will be selected by default.
   */
  products: string[];
  /**
   * Optional mapping of product IDs to a list of ad-hoc prices to create for that product. If not set, catalog prices of the product will be used.
   */
  prices?: Record<
    string,
    (
      | ProductPriceFixedCreate
      | ProductPriceCustomCreate
      | ProductPriceSeatBasedCreate
      | ProductPriceUnitBasedCreate
      | ProductPriceMeteredUnitCreate
      | ProductPriceMeteredTiersCreate
    )[]
  > | null;
}

/**
 * Create a new checkout session from a list of products,
referenced by their external ID.
Customers will be able to switch between those products.

Metadata set on the checkout will be copied
to the resulting order and/or subscription.
 */
export interface CheckoutProductsExternalCreate<R extends References = NoConfig> {
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the discount to apply to the checkout.
   */
  discount_id?: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes?: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address?: boolean;
  /**
   * amount
   */
  amount?: number | null;
  /**
   * Predefined number of seats (works with seat-based pricing only)
   */
  seats?: number | null;
  /**
   * Minimum number of seats (works with seat-based pricing only)
   */
  min_seats?: number | null;
  /**
   * Maximum number of seats (works with seat-based pricing only)
   */
  max_seats?: number | null;
  /**
   * Predefined number of units (works with unit-based pricing only)
   */
  units?: number | null;
  /**
   * Minimum number of units (works with unit-based pricing only)
   */
  min_units?: number | null;
  /**
   * Maximum number of units (works with unit-based pricing only)
   */
  max_units?: number | null;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial?: boolean;
  /**
   * ID of an existing customer in the organization. The customer data will be pre-filled in the checkout form. The resulting order will be linked to this customer. Can't be combined with `external_customer_id`.
   */
  customer_id?: string | null;
  /**
   * Whether the customer is a business or an individual. If `true`, the customer will be required to fill their full billing address and billing name.
   */
  is_business_customer?: boolean;
  /**
   * ID of the customer in your system. If a matching customer exists on Polar, the resulting order will be linked to this customer. Otherwise, a new customer will be created with this external ID set. Can't be combined with `customer_id`.
   */
  external_customer_id?: string | null;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_ip_address
   */
  customer_ip_address?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * customer_billing_address
   */
  customer_billing_address?: AddressInput | null;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * Key-value object allowing you to store additional information that'll be copied to the created customer.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  customer_metadata?: Record<string, string | number | boolean>;
  /**
   * ID of a subscription to upgrade. It must be on a free pricing. If checkout is successful, metadata set on this checkout will be copied to the subscription, and existing keys will be overwritten.
   */
  subscription_id?: string | null;
  /**
   * URL where the customer will be redirected after a successful payment.You can add the `checkout_id={CHECKOUT_ID}` query parameter to retrieve the checkout session id.
   */
  success_url?: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url?: string | null;
  /**
   * If you plan to embed the checkout session, set this to the Origin of the embedding page. It'll allow the Polar iframe to communicate with the parent page.
   */
  embed_origin?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * currency
   */
  currency?: PresentmentCurrency | null;
  /**
   * List of product external IDs available to select at that checkout. The first one will be selected by default.
   */
  external_products: CatalogReference<R, "products">[];
  /**
   * Optional mapping of product external IDs to a list of ad-hoc prices to create for that product. If not set, catalog prices of the product will be used.
   */
  prices?:
    | {
        [Key in CatalogReference<R, "products">]?: (
          | ProductPriceFixedCreate
          | ProductPriceCustomCreate
          | ProductPriceSeatBasedCreate
          | ProductPriceUnitBasedCreate
          | ProductPriceMeteredUnitCreate
          | ProductPriceMeteredTiersCreate
        )[];
      }
    | null;
}

/**
 * Checkout session data retrieved using the client secret.
 */
export interface CheckoutPublic {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * Payment processor used.
   */
  payment_processor: PaymentProcessor;
  /**
   * 
        Status of the checkout session.

        - Open: the checkout session was opened.
        - Expired: the checkout session was expired and is no more accessible.
        - Confirmed: the user on the checkout session clicked Pay. This is not indicative of the payment's success status.
        - Failed: the checkout definitely failed for technical reasons and cannot be retried. In most cases, this state is never reached.
        - Succeeded: the payment on the checkout was performed successfully.
        
   */
  status: CheckoutStatus;
  /**
   * Client secret used to update and complete the checkout session from the client.
   */
  client_secret: string;
  /**
   * URL where the customer can access the checkout session.
   */
  url: string;
  /**
   * Expiration date and time of the checkout session.
   */
  expires_at: string;
  /**
   * URL where the customer will be redirected after a successful payment.
   */
  success_url: string;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url: string | null;
  /**
   * When checkout is embedded, represents the Origin of the page embedding the checkout. Used as a security measure to send messages only to the embedding page.
   */
  embed_origin: string | null;
  /**
   * Amount in cents, before discounts and taxes.
   */
  amount: number;
  /**
   * Predefined number of seats (works with seat-based pricing only)
   */
  seats?: number | null;
  /**
   * Minimum number of seats (works with seat-based pricing only)
   */
  min_seats?: number | null;
  /**
   * Maximum number of seats (works with seat-based pricing only)
   */
  max_seats?: number | null;
  /**
   * Predefined number of units (works with unit-based pricing only)
   */
  units: number | null;
  /**
   * Minimum number of units (works with unit-based pricing only)
   */
  min_units: number | null;
  /**
   * Maximum number of units (works with unit-based pricing only)
   */
  max_units: number | null;
  /**
   * Discount amount in cents.
   */
  discount_amount: number;
  /**
   * Amount in cents, after discounts but before taxes.
   */
  net_amount: number;
  /**
   * Sales tax amount in cents. If `null`, it means there is no enough information yet to calculate it.
   */
  tax_amount: number | null;
  /**
   * Tax behavior of the checkout. `inclusive` means the price includes tax, `exclusive` means tax is added on top. If `null`, tax is not yet calculated.
   */
  tax_behavior: TaxBehavior | null;
  /**
   * Amount in cents, after discounts and taxes.
   */
  total_amount: number;
  /**
   * Currency code of the checkout session.
   */
  currency: string;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial: boolean | null;
  /**
   * Interval unit of the trial period, if any. This value is either set from the checkout, if `trial_interval` is set, or from the selected product.
   */
  active_trial_interval: TrialInterval | null;
  /**
   * Number of interval units of the trial period, if any. This value is either set from the checkout, if `trial_interval_count` is set, or from the selected product.
   */
  active_trial_interval_count: number | null;
  /**
   * End date and time of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * ID of the organization owning the checkout session.
   */
  organization_id: string;
  /**
   * ID of the product to checkout.
   */
  product_id: string | null;
  /**
   * ID of the discount applied to the checkout.
   */
  discount_id: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address: boolean;
  /**
   * Whether the discount is applicable to the checkout. Typically, free and custom prices are not discountable.
   */
  is_discount_applicable: boolean;
  /**
   * Whether the product price is free, regardless of discounts.
   */
  is_free_product_price: boolean;
  /**
   * Whether the checkout requires payment, e.g. in case of free products or discounts that cover the total amount.
   */
  is_payment_required: boolean;
  /**
   * Whether the checkout requires setting up a payment method, regardless of the amount, e.g. subscriptions that have first free cycles.
   */
  is_payment_setup_required: boolean;
  /**
   * Whether the checkout requires a payment form, whether because of a payment or payment method setup.
   */
  is_payment_form_required: boolean;
  /**
   * customer_id
   */
  customer_id: string | null;
  /**
   * Whether the customer is a business or an individual. If `true`, the customer will be required to fill their full billing address and billing name.
   */
  is_business_customer: boolean;
  /**
   * Name of the customer.
   */
  customer_name: string | null;
  /**
   * Email address of the customer.
   */
  customer_email: string | null;
  /**
   * customer_ip_address
   */
  customer_ip_address: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name: string | null;
  /**
   * customer_billing_address
   */
  customer_billing_address: Address | null;
  /**
   * customer_tax_id
   */
  customer_tax_id: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type: string | null;
  /**
   * payment_processor_metadata
   */
  payment_processor_metadata: Record<string, string>;
  /**
   * Determine which billing address fields should be disabled, optional or required in the checkout form.
   */
  billing_address_fields: CheckoutBillingAddressFields;
  /**
   * List of products available to select.
   */
  products: CheckoutProduct[];
  /**
   * Product selected to checkout.
   */
  product: CheckoutProduct | null;
  /**
   * Price of the selected product.
   */
  product_price: ProductPrice | null;
  /**
   * Mapping of product IDs to their list of prices.
   */
  prices: Record<string, ProductPrice[]> | null;
  /**
   * discount
   */
  discount:
    | (
        | CheckoutDiscountFixedOnceForeverDuration
        | CheckoutDiscountFixedRepeatDuration
        | CheckoutDiscountPercentageOnceForeverDuration
        | CheckoutDiscountPercentageRepeatDuration
      )
    | null;
  /**
   * organization
   */
  organization: CheckoutOrganization;
  /**
   * attached_custom_fields
   */
  attached_custom_fields: AttachedCustomField[] | null;
  /**
   * Payment method types to offer in the payment form.
   */
  payment_method_types: string[];
  /**
   * ucp
   */
  ucp: UCP;
}

/**
 * Checkout session data retrieved using the client secret after confirmation.

It contains a customer session token to retrieve order information
right after the checkout.
 */
export interface CheckoutPublicConfirmed {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * Payment processor used.
   */
  payment_processor: PaymentProcessor;
  /**
   * status
   */
  status: "confirmed";
  /**
   * Client secret used to update and complete the checkout session from the client.
   */
  client_secret: string;
  /**
   * URL where the customer can access the checkout session.
   */
  url: string;
  /**
   * Expiration date and time of the checkout session.
   */
  expires_at: string;
  /**
   * URL where the customer will be redirected after a successful payment.
   */
  success_url: string;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url: string | null;
  /**
   * When checkout is embedded, represents the Origin of the page embedding the checkout. Used as a security measure to send messages only to the embedding page.
   */
  embed_origin: string | null;
  /**
   * Amount in cents, before discounts and taxes.
   */
  amount: number;
  /**
   * Predefined number of seats (works with seat-based pricing only)
   */
  seats?: number | null;
  /**
   * Minimum number of seats (works with seat-based pricing only)
   */
  min_seats?: number | null;
  /**
   * Maximum number of seats (works with seat-based pricing only)
   */
  max_seats?: number | null;
  /**
   * Predefined number of units (works with unit-based pricing only)
   */
  units: number | null;
  /**
   * Minimum number of units (works with unit-based pricing only)
   */
  min_units: number | null;
  /**
   * Maximum number of units (works with unit-based pricing only)
   */
  max_units: number | null;
  /**
   * Discount amount in cents.
   */
  discount_amount: number;
  /**
   * Amount in cents, after discounts but before taxes.
   */
  net_amount: number;
  /**
   * Sales tax amount in cents. If `null`, it means there is no enough information yet to calculate it.
   */
  tax_amount: number | null;
  /**
   * Tax behavior of the checkout. `inclusive` means the price includes tax, `exclusive` means tax is added on top. If `null`, tax is not yet calculated.
   */
  tax_behavior: TaxBehavior | null;
  /**
   * Amount in cents, after discounts and taxes.
   */
  total_amount: number;
  /**
   * Currency code of the checkout session.
   */
  currency: string;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial: boolean | null;
  /**
   * Interval unit of the trial period, if any. This value is either set from the checkout, if `trial_interval` is set, or from the selected product.
   */
  active_trial_interval: TrialInterval | null;
  /**
   * Number of interval units of the trial period, if any. This value is either set from the checkout, if `trial_interval_count` is set, or from the selected product.
   */
  active_trial_interval_count: number | null;
  /**
   * End date and time of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * ID of the organization owning the checkout session.
   */
  organization_id: string;
  /**
   * ID of the product to checkout.
   */
  product_id: string | null;
  /**
   * ID of the discount applied to the checkout.
   */
  discount_id: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address: boolean;
  /**
   * Whether the discount is applicable to the checkout. Typically, free and custom prices are not discountable.
   */
  is_discount_applicable: boolean;
  /**
   * Whether the product price is free, regardless of discounts.
   */
  is_free_product_price: boolean;
  /**
   * Whether the checkout requires payment, e.g. in case of free products or discounts that cover the total amount.
   */
  is_payment_required: boolean;
  /**
   * Whether the checkout requires setting up a payment method, regardless of the amount, e.g. subscriptions that have first free cycles.
   */
  is_payment_setup_required: boolean;
  /**
   * Whether the checkout requires a payment form, whether because of a payment or payment method setup.
   */
  is_payment_form_required: boolean;
  /**
   * customer_id
   */
  customer_id: string | null;
  /**
   * Whether the customer is a business or an individual. If `true`, the customer will be required to fill their full billing address and billing name.
   */
  is_business_customer: boolean;
  /**
   * Name of the customer.
   */
  customer_name: string | null;
  /**
   * Email address of the customer.
   */
  customer_email: string | null;
  /**
   * customer_ip_address
   */
  customer_ip_address: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name: string | null;
  /**
   * customer_billing_address
   */
  customer_billing_address: Address | null;
  /**
   * customer_tax_id
   */
  customer_tax_id: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type: string | null;
  /**
   * payment_processor_metadata
   */
  payment_processor_metadata: Record<string, string>;
  /**
   * Determine which billing address fields should be disabled, optional or required in the checkout form.
   */
  billing_address_fields: CheckoutBillingAddressFields;
  /**
   * List of products available to select.
   */
  products: CheckoutProduct[];
  /**
   * Product selected to checkout.
   */
  product: CheckoutProduct | null;
  /**
   * Price of the selected product.
   */
  product_price: ProductPrice | null;
  /**
   * Mapping of product IDs to their list of prices.
   */
  prices: Record<string, ProductPrice[]> | null;
  /**
   * discount
   */
  discount:
    | (
        | CheckoutDiscountFixedOnceForeverDuration
        | CheckoutDiscountFixedRepeatDuration
        | CheckoutDiscountPercentageOnceForeverDuration
        | CheckoutDiscountPercentageRepeatDuration
      )
    | null;
  /**
   * organization
   */
  organization: CheckoutOrganization;
  /**
   * attached_custom_fields
   */
  attached_custom_fields: AttachedCustomField[] | null;
  /**
   * Payment method types to offer in the payment form.
   */
  payment_method_types: string[];
  /**
   * ucp
   */
  ucp: UCP;
  /**
   * customer_session_token
   */
  customer_session_token: string | null;
}

/**
 * Update an existing checkout session using an access token.
 */
export interface CheckoutUpdate<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the product to checkout. Must be present in the checkout's product list.
   */
  product_id?: string;
  /**
   * Amount in cents, before discounts and taxes. Only useful for custom prices, it'll be ignored for fixed and free prices.
   */
  amount?: number;
  /**
   * Number of seats for seat-based pricing.
   */
  seats?: number;
  /**
   * Number of units for unit-based pricing.
   */
  units?: number;
  /**
   * is_business_customer
   */
  is_business_customer?: boolean;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * Billing address of the customer.
   */
  customer_billing_address?: AddressInput;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * ID in your system of the product to checkout. Must be present in the checkout's product list. Can't be combined with `product_id`.
   */
  external_product_id?: CatalogReference<R, "products">;
  /**
   * currency
   */
  currency?: PresentmentCurrency;
  /**
   * ID of the discount to apply to the checkout.
   */
  discount_id?: string | null;
  /**
   * Whether to allow the customer to apply discount codes. If you apply a discount through `discount_id`, it'll still be applied, but the customer won't be able to change it.
   */
  allow_discount_codes?: boolean;
  /**
   * Whether to require the customer to fill their full billing address, instead of just the country. Customers in the US will always be required to fill their full address, regardless of this setting. If you preset the billing address, this setting will be automatically set to `true`.
   */
  require_billing_address?: boolean;
  /**
   * Whether to enable the trial period for the checkout session. If `false`, the trial period will be disabled, even if the selected product has a trial configured.
   */
  allow_trial?: boolean;
  /**
   * customer_ip_address
   */
  customer_ip_address?: string | null;
  /**
   * Key-value object allowing you to store additional information that'll be copied to the created customer.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  customer_metadata?: Record<string, string | number | boolean>;
  /**
   * URL where the customer will be redirected after a successful payment.You can add the `checkout_id={CHECKOUT_ID}` query parameter to retrieve the checkout session id.
   */
  success_url?: string | null;
  /**
   * When set, a back button will be shown in the checkout to return to this URL.
   */
  return_url?: string | null;
  /**
   * If you plan to embed the checkout session, set this to the Origin of the embedding page. It'll allow the Polar iframe to communicate with the parent page.
   */
  embed_origin?: string | null;
}

/**
 * Update an existing checkout session using the client secret.
 */
export interface CheckoutUpdatePublic<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * ID of the product to checkout. Must be present in the checkout's product list.
   */
  product_id?: string;
  /**
   * Amount in cents, before discounts and taxes. Only useful for custom prices, it'll be ignored for fixed and free prices.
   */
  amount?: number;
  /**
   * Number of seats for seat-based pricing.
   */
  seats?: number;
  /**
   * Number of units for unit-based pricing.
   */
  units?: number;
  /**
   * is_business_customer
   */
  is_business_customer?: boolean;
  /**
   * customer_name
   */
  customer_name?: string | null;
  /**
   * customer_email
   */
  customer_email?: string | null;
  /**
   * customer_billing_name
   */
  customer_billing_name?: string | null;
  /**
   * Billing address of the customer.
   */
  customer_billing_address?: AddressInput;
  /**
   * customer_tax_id
   */
  customer_tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * Payment method type selected by the customer in the checkout form, e.g. `card`, `apple_pay` or `upi`.
   */
  payment_method_type?: string | null;
  /**
   * Discount code to apply to the checkout.
   */
  discount_code?: string | null;
  /**
   * Disable the trial period for the checkout session. It's mainly useful when the trial is blocked because the customer already redeemed one.
   */
  allow_trial?: false;
}

/**
 * Context
 */
export interface Context extends Record<string, never> {}

/**
 * CostMetadataInput
 */
export interface CostMetadataInput {
  /**
   * The amount in cents.
   */
  amount: number | string;
  /**
   * The currency. Currently, only `usd` is supported.
   */
  currency: string;
}

/**
 * CostMetadataOutput
 */
export interface CostMetadataOutput {
  /**
   * The amount in cents.
   */
  amount: string;
  /**
   * The currency. Currently, only `usd` is supported.
   */
  currency: string;
}

/**
 * CountAggregation
 */
export interface CountAggregation {
  /**
   * func
   */
  func?: "count";
}

/**
 * CursorPagination
 */
export interface CursorPagination {
  /**
   * has_next_page
   */
  has_next_page: boolean;
}

/**
 * Schema for a custom field of type checkbox.
 */
export interface CustomFieldCheckbox {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * type
   */
  type: "checkbox";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the custom field. None for custom fields not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the custom field.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: CustomFieldCheckboxProperties;
}

/**
 * CustomFieldCheckboxProperties
 */
export interface CustomFieldCheckboxProperties {
  /**
   * form_label
   */
  form_label?: string;
  /**
   * form_help_text
   */
  form_help_text?: string;
  /**
   * form_placeholder
   */
  form_placeholder?: string;
}

/**
 * Schema to create a custom field of type checkbox.
 */
export interface CustomFieldCreateCheckbox {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "checkbox";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * properties
   */
  properties: CustomFieldCheckboxProperties;
}

/**
 * Schema to create a custom field of type date.
 */
export interface CustomFieldCreateDate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "date";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * properties
   */
  properties: CustomFieldDateProperties;
}

/**
 * Schema to create a custom field of type number.
 */
export interface CustomFieldCreateNumber {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "number";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * properties
   */
  properties: CustomFieldNumberProperties;
}

/**
 * Schema to create a custom field of type select.
 */
export interface CustomFieldCreateSelect {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "select";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * properties
   */
  properties: CustomFieldSelectProperties;
}

/**
 * Schema to create a custom field of type text.
 */
export interface CustomFieldCreateText {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * type
   */
  type: "text";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * properties
   */
  properties: CustomFieldTextProperties;
}

/**
 * Schema for a custom field of type date.
 */
export interface CustomFieldDate {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * type
   */
  type: "date";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the custom field. None for custom fields not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the custom field.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: CustomFieldDateProperties;
}

/**
 * CustomFieldDateProperties
 */
export interface CustomFieldDateProperties {
  /**
   * form_label
   */
  form_label?: string;
  /**
   * form_help_text
   */
  form_help_text?: string;
  /**
   * form_placeholder
   */
  form_placeholder?: string;
  /**
   * ge
   */
  ge?: number;
  /**
   * le
   */
  le?: number;
}

/**
 * Schema for a custom field of type number.
 */
export interface CustomFieldNumber {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * type
   */
  type: "number";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the custom field. None for custom fields not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the custom field.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: CustomFieldNumberProperties;
}

/**
 * CustomFieldNumberProperties
 */
export interface CustomFieldNumberProperties {
  /**
   * form_label
   */
  form_label?: string;
  /**
   * form_help_text
   */
  form_help_text?: string;
  /**
   * form_placeholder
   */
  form_placeholder?: string;
  /**
   * ge
   */
  ge?: number;
  /**
   * le
   */
  le?: number;
}

/**
 * Schema for a custom field of type select.
 */
export interface CustomFieldSelect {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * type
   */
  type: "select";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the custom field. None for custom fields not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the custom field.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: CustomFieldSelectProperties;
}

/**
 * CustomFieldSelectOption
 */
export interface CustomFieldSelectOption {
  /**
   * value
   */
  value: string;
  /**
   * label
   */
  label: string;
}

/**
 * CustomFieldSelectProperties
 */
export interface CustomFieldSelectProperties {
  /**
   * form_label
   */
  form_label?: string;
  /**
   * form_help_text
   */
  form_help_text?: string;
  /**
   * form_placeholder
   */
  form_placeholder?: string;
  /**
   * options
   */
  options: CustomFieldSelectOption[];
}

/**
 * Schema for a custom field of type text.
 */
export interface CustomFieldText {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * type
   */
  type: "text";
  /**
   * Identifier of the custom field. It'll be used as key when storing the value.
   */
  slug: string;
  /**
   * Name of the custom field.
   */
  name: string;
  /**
   * The ID of the organization owning the custom field.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the custom field. None for custom fields not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the custom field.
   */
  is_current: boolean;
  /**
   * properties
   */
  properties: CustomFieldTextProperties;
}

/**
 * CustomFieldTextProperties
 */
export interface CustomFieldTextProperties {
  /**
   * form_label
   */
  form_label?: string;
  /**
   * form_help_text
   */
  form_help_text?: string;
  /**
   * form_placeholder
   */
  form_placeholder?: string;
  /**
   * textarea
   */
  textarea?: boolean;
  /**
   * min_length
   */
  min_length?: number;
  /**
   * max_length
   */
  max_length?: number;
}

/**
 * Schema to update a custom field of type checkbox.
 */
export interface CustomFieldUpdateCheckbox {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the custom field.
   */
  name?: string;
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug?: string;
  /**
   * type
   */
  type: "checkbox";
  /**
   * properties
   */
  properties?: CustomFieldCheckboxProperties;
}

/**
 * Schema to update a custom field of type date.
 */
export interface CustomFieldUpdateDate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the custom field.
   */
  name?: string;
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug?: string;
  /**
   * type
   */
  type: "date";
  /**
   * properties
   */
  properties?: CustomFieldDateProperties;
}

/**
 * Schema to update a custom field of type number.
 */
export interface CustomFieldUpdateNumber {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the custom field.
   */
  name?: string;
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug?: string;
  /**
   * type
   */
  type: "number";
  /**
   * properties
   */
  properties?: CustomFieldNumberProperties;
}

/**
 * Schema to update a custom field of type select.
 */
export interface CustomFieldUpdateSelect {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the custom field.
   */
  name?: string;
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug?: string;
  /**
   * type
   */
  type: "select";
  /**
   * properties
   */
  properties?: CustomFieldSelectProperties;
}

/**
 * Schema to update a custom field of type text.
 */
export interface CustomFieldUpdateText {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the custom field.
   */
  name?: string;
  /**
   * Identifier of the custom field. It'll be used as key when storing the value. Must be unique across the organization.It can only contain ASCII letters, numbers and hyphens.
   */
  slug?: string;
  /**
   * type
   */
  type: "text";
  /**
   * properties
   */
  properties?: CustomFieldTextProperties;
}

/**
 * CustomerBenefitGrantCustom
 */
export interface CustomerBenefitGrantCustom {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitCustomSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantCustomProperties;
}

/**
 * CustomerBenefitGrantCustomUpdate
 */
export interface CustomerBenefitGrantCustomUpdate {
  /**
   * benefit_type
   */
  benefit_type: "custom";
}

/**
 * CustomerBenefitGrantDiscord
 */
export interface CustomerBenefitGrantDiscord {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * member
   */
  member?: CustomerBenefitGrantMember | null;
  /**
   * benefit
   */
  benefit: BenefitDiscordSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantDiscordProperties;
}

/**
 * CustomerBenefitGrantDiscordPropertiesUpdate
 */
export interface CustomerBenefitGrantDiscordPropertiesUpdate {
  /**
   * account_id
   */
  account_id: string | null;
}

/**
 * CustomerBenefitGrantDiscordUpdate
 */
export interface CustomerBenefitGrantDiscordUpdate {
  /**
   * benefit_type
   */
  benefit_type: "discord";
  /**
   * properties
   */
  properties: CustomerBenefitGrantDiscordPropertiesUpdate;
}

/**
 * CustomerBenefitGrantDownloadables
 */
export interface CustomerBenefitGrantDownloadables {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitDownloadablesSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantDownloadablesProperties;
}

/**
 * CustomerBenefitGrantDownloadablesUpdate
 */
export interface CustomerBenefitGrantDownloadablesUpdate {
  /**
   * benefit_type
   */
  benefit_type: "downloadables";
}

/**
 * CustomerBenefitGrantFeatureFlag
 */
export interface CustomerBenefitGrantFeatureFlag {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitFeatureFlagSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantFeatureFlagProperties;
}

/**
 * CustomerBenefitGrantFeatureFlagUpdate
 */
export interface CustomerBenefitGrantFeatureFlagUpdate {
  /**
   * benefit_type
   */
  benefit_type: "feature_flag";
}

/**
 * CustomerBenefitGrantGitHubRepository
 */
export interface CustomerBenefitGrantGitHubRepository {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * member
   */
  member?: CustomerBenefitGrantMember | null;
  /**
   * benefit
   */
  benefit: BenefitGitHubRepositorySubscriber;
  /**
   * properties
   */
  properties: BenefitGrantGitHubRepositoryProperties;
}

/**
 * CustomerBenefitGrantGitHubRepositoryPropertiesUpdate
 */
export interface CustomerBenefitGrantGitHubRepositoryPropertiesUpdate {
  /**
   * account_id
   */
  account_id: string | null;
}

/**
 * CustomerBenefitGrantGitHubRepositoryUpdate
 */
export interface CustomerBenefitGrantGitHubRepositoryUpdate {
  /**
   * benefit_type
   */
  benefit_type: "github_repository";
  /**
   * properties
   */
  properties: CustomerBenefitGrantGitHubRepositoryPropertiesUpdate;
}

/**
 * CustomerBenefitGrantLicenseKeys
 */
export interface CustomerBenefitGrantLicenseKeys {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitLicenseKeysSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantLicenseKeysProperties;
}

/**
 * CustomerBenefitGrantLicenseKeysUpdate
 */
export interface CustomerBenefitGrantLicenseKeysUpdate {
  /**
   * benefit_type
   */
  benefit_type: "license_keys";
}

/**
 * CustomerBenefitGrantMember
 */
export interface CustomerBenefitGrantMember {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * oauth_accounts
   */
  oauth_accounts: Record<string, CustomerPortalOAuthAccount>;
}

/**
 * CustomerBenefitGrantMeterCredit
 */
export interface CustomerBenefitGrantMeterCredit {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitMeterCreditSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantMeterCreditProperties;
}

/**
 * CustomerBenefitGrantMeterCreditUpdate
 */
export interface CustomerBenefitGrantMeterCreditUpdate {
  /**
   * benefit_type
   */
  benefit_type: "meter_credit";
}

/**
 * CustomerBenefitGrantSlackSharedChannel
 */
export interface CustomerBenefitGrantSlackSharedChannel {
  /**
   * When the manual grant was requested, if applicable.
   */
  manually_granted_at: string | null;
  /**
   * When this grant was manually revoked, if applicable.
   */
  manually_revoked_at: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * granted_at
   */
  granted_at: string | null;
  /**
   * revoked_at
   */
  revoked_at: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * member_id
   */
  member_id?: string | null;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * order_id
   */
  order_id: string | null;
  /**
   * is_granted
   */
  is_granted: boolean;
  /**
   * is_revoked
   */
  is_revoked: boolean;
  /**
   * error
   */
  error?: BenefitGrantError | null;
  /**
   * customer
   */
  customer: CustomerPortalCustomer;
  /**
   * benefit
   */
  benefit: BenefitSlackSharedChannelSubscriber;
  /**
   * properties
   */
  properties: BenefitGrantSlackSharedChannelProperties;
}

/**
 * CustomerBenefitGrantSlackSharedChannelPropertiesUpdate
 */
export interface CustomerBenefitGrantSlackSharedChannelPropertiesUpdate {
  /**
   * invited_email
   */
  invited_email: string;
}

/**
 * CustomerBenefitGrantSlackSharedChannelUpdate
 */
export interface CustomerBenefitGrantSlackSharedChannelUpdate {
  /**
   * benefit_type
   */
  benefit_type: "slack_shared_channel";
  /**
   * properties
   */
  properties: CustomerBenefitGrantSlackSharedChannelPropertiesUpdate;
}

/**
 * An event created by Polar when a customer is created.
 */
export interface CustomerCreatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "customer.created";
  /**
   * metadata
   */
  metadata: CustomerCreatedMetadata;
}

/**
 * CustomerCreatedMetadata
 */
export interface CustomerCreatedMetadata {
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer_email
   */
  customer_email: string | null;
  /**
   * customer_name
   */
  customer_name: string | null;
  /**
   * customer_external_id
   */
  customer_external_id: string | null;
}

/**
 * CustomerCustomerMeter
 */
export interface CustomerCustomerMeter {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the customer.
   */
  customer_id: string;
  /**
   * The ID of the meter.
   */
  meter_id: string;
  /**
   * The number of consumed units.
   */
  consumed_units: number;
  /**
   * The number of credited units.
   */
  credited_units: number;
  /**
   * The balance of the meter, i.e. the difference between credited and consumed units.
   */
  balance: number;
  /**
   * meter
   */
  meter: CustomerCustomerMeterMeter;
}

/**
 * CustomerCustomerMeterMeter
 */
export interface CustomerCustomerMeterMeter {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The name of the meter. Will be shown on customer's invoices and usage.
   */
  name: string;
}

/**
 * CustomerCustomerSession
 */
export interface CustomerCustomerSession {
  /**
   * expires_at
   */
  expires_at: string;
  /**
   * return_url
   */
  return_url: string | null;
}

/**
 * An event created by Polar when a customer is deleted.
 */
export interface CustomerDeletedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "customer.deleted";
  /**
   * metadata
   */
  metadata: CustomerDeletedMetadata;
}

/**
 * CustomerDeletedMetadata
 */
export interface CustomerDeletedMetadata {
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer_email
   */
  customer_email: string | null;
  /**
   * customer_name
   */
  customer_name: string | null;
  /**
   * customer_external_id
   */
  customer_external_id: string | null;
}

/**
 * CustomerEmailUpdateRequest
 */
export interface CustomerEmailUpdateRequest {
  /**
   * email
   */
  email: string;
}

/**
 * CustomerEmailUpdateVerifyRequest
 */
export interface CustomerEmailUpdateVerifyRequest {
  /**
   * token
   */
  token: string;
}

/**
 * CustomerEmailUpdateVerifyResponse
 */
export interface CustomerEmailUpdateVerifyResponse {
  /**
   * token
   */
  token: string;
}

/**
 * A customer in an organization.
 */
export interface CustomerIndividual {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email: string;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer.
   */
  type: "individual";
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * CustomerIndividualCreate
 */
export interface CustomerIndividualCreate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * name
   */
  name?: string | null;
  /**
   * billing_name
   */
  billing_name?: string | null;
  /**
   * billing_address
   */
  billing_address?: AddressInput | null;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * Optional owner member to create with the customer. If not provided, an owner member will be automatically created using the customer's email and name.
   */
  owner?: MemberOwnerCreate | null;
  /**
   * type
   */
  type?: "individual";
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email: string;
}

/**
 * An active customer meter, with current consumed and credited units.
 */
export interface CustomerMeter {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the customer.
   */
  customer_id: string;
  /**
   * The ID of the meter.
   */
  meter_id: string;
  /**
   * The number of consumed units.
   */
  consumed_units: number;
  /**
   * The number of credited units.
   */
  credited_units: number;
  /**
   * The balance of the meter, i.e. the difference between credited and consumed units.
   */
  balance: number;
  /**
   * The customer associated with this meter.
   */
  customer: Customer;
  /**
   * The meter associated with this customer.
   */
  meter: Meter;
}

/**
 * CustomerMeterCreditExternalIDConflict
 */
export interface CustomerMeterCreditExternalIDConflict {
  /**
   * error
   */
  error: "CustomerMeterCreditExternalIDConflict";
  /**
   * detail
   */
  detail: string;
}

/**
 * CustomerMeterCreditNotReversible
 */
export interface CustomerMeterCreditNotReversible {
  /**
   * error
   */
  error: "CustomerMeterCreditNotReversible";
  /**
   * detail
   */
  detail: string;
}

/**
 * Schema to manually grant credits on a customer meter using external IDs.
 */
export interface CustomerMeterCreditsExternalIDCreate<R extends References = NoConfig> {
  /**
   * The number of units to credit.
   */
  units: number;
  /**
   * Whether unused credits carry over to the next meter period.
   */
  rollover?: boolean;
  /**
   * Your unique identifier for this credit. Retrying with the same `external_id` doesn't grant the credit twice.
   */
  external_id?: string | null;
  /**
   * The external ID of the customer.
   */
  external_customer_id: string;
  /**
   * The external ID of the meter, as set by config as code.
   */
  external_meter_id: CatalogReference<R, "meters">;
}

/**
 * Schema to manually grant credits on a customer meter using Polar IDs.
 */
export interface CustomerMeterCreditsIDCreate {
  /**
   * The number of units to credit.
   */
  units: number;
  /**
   * Whether unused credits carry over to the next meter period.
   */
  rollover?: boolean;
  /**
   * Your unique identifier for this credit. Retrying with the same `external_id` doesn't grant the credit twice.
   */
  external_id?: string | null;
  /**
   * The ID of the customer.
   */
  customer_id: string;
  /**
   * The ID of the meter.
   */
  meter_id: string;
}

/**
 * CustomerNotReady
 */
export interface CustomerNotReady {
  /**
   * error
   */
  error: "CustomerNotReady";
  /**
   * detail
   */
  detail: string;
}

/**
 * CustomerOrder
 */
export interface CustomerOrder {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * status
   */
  status: OrderStatus;
  /**
   * Whether the order has been paid for.
   */
  paid: boolean;
  /**
   * Amount in cents, before discounts and taxes.
   */
  subtotal_amount: number;
  /**
   * Discount amount in cents.
   */
  discount_amount: number;
  /**
   * Amount in cents, after discounts but before taxes.
   */
  net_amount: number;
  /**
   * Sales tax amount in cents.
   */
  tax_amount: number;
  /**
   * Tax behavior of the order. `inclusive` means the price includes tax, `exclusive` means tax is added on top. `null` if tax was not calculated.
   */
  tax_behavior: TaxBehavior | null;
  /**
   * Amount in cents, after discounts and taxes.
   */
  total_amount: number;
  /**
   * Customer's balance amount applied to this invoice. Can increase the total amount paid, if the customer has a negative balance,  or decrease it, if the customer has a positive balance.Amount in cents.
   */
  applied_balance_amount: number;
  /**
   * Amount in cents that is due for this order.
   */
  due_amount: number;
  /**
   * Amount refunded in cents.
   */
  refunded_amount: number;
  /**
   * Sales tax refunded in cents.
   */
  refunded_tax_amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * billing_reason
   */
  billing_reason: OrderBillingReason;
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * The invoice number associated with this order. `null` while the order is in `draft` status; assigned at finalize.
   */
  invoice_number: string | null;
  /**
   * Whether an invoice has been generated for this order.
   */
  is_invoice_generated: boolean;
  /**
   * The receipt number for this order. Set once the order is paid for organizations with receipts enabled. When set, a downloadable receipt PDF can be obtained via the receipt endpoint.
   */
  receipt_number: string | null;
  /**
   * Number of seats purchased (for seat-based one-time orders).
   */
  seats?: number | null;
  /**
   * Number of units purchased (for unit-based pricing).
   */
  units: number | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * product_id
   */
  product_id: string | null;
  /**
   * discount_id
   */
  discount_id: string | null;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * When the next automatic payment retry is scheduled. `null` if the order is not in dunning or all retries have been exhausted.
   */
  next_payment_attempt_at?: string | null;
  /**
   * product
   */
  product: CustomerOrderProduct | null;
  /**
   * subscription
   */
  subscription: CustomerOrderSubscription | null;
  /**
   * Line items composing the order.
   */
  items: OrderItemSchema[];
  /**
   * A summary description of the order.
   */
  description: string;
  /**
   * Whether the order has a positive amount due after discounts, taxes, and applied balance.
   */
  is_payment_required: boolean;
  /**
   * Whether a payment method must be set up for future subscription charges, even if the order has no amount due.
   */
  is_payment_setup_required: boolean;
  /**
   * payment_processor_metadata
   */
  payment_processor_metadata: Record<string, string>;
  /**
   * Amount in cents that can still be refunded (net, before taxes). Accounts for any applied customer balance and previous refunds.
   */
  refundable_amount: number;
  /**
   * Sales tax in cents that would be refunded if the full refundable amount is refunded.
   */
  refundable_tax_amount: number;
}

/**
 * CustomerOrderCreate
 */
export interface CustomerOrderCreate {
  /**
   * ID of the subscription whose trial ended.
   */
  subscription_id: string;
}

/**
 * Order's invoice data.
 */
export interface CustomerOrderInvoice {
  /**
   * The URL to the invoice.
   */
  url: string;
}

/**
 * CustomerOrderPayConfirmationToken
 */
export interface CustomerOrderPayConfirmationToken {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
  /**
   * payment_processor
   */
  payment_processor: PaymentProcessor;
  /**
   * confirmation_token_id
   */
  confirmation_token_id: string;
}

/**
 * CustomerOrderPayPaymentMethod
 */
export interface CustomerOrderPayPaymentMethod {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
  /**
   * payment_method_id
   */
  payment_method_id: string;
}

/**
 * Pay an order with a Stripe shared payment token granted by an agent.
 */
export interface CustomerOrderPaySharedPaymentToken {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
  /**
   * ID of the Stripe shared payment token (`spt_...`).
   */
  shared_payment_token_id: string;
}

/**
 * Pay a zero-due order that needs no payment method for future charges.
 */
export interface CustomerOrderPayWithoutCredentials {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
}

/**
 * CustomerOrderProduct
 */
export interface CustomerOrderProduct {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * List of prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: BenefitPublic[];
  /**
   * List of medias associated to the product.
   */
  medias: ProductMediaFileRead[];
  /**
   * organization
   */
  organization: CustomerOrganization;
}

/**
 * Order's receipt data.
 */
export interface CustomerOrderReceipt {
  /**
   * The URL to the receipt PDF.
   */
  url: string;
}

/**
 * CustomerOrderSubscription
 */
export interface CustomerOrderSubscription {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The amount of the subscription.
   */
  amount: number;
  /**
   * The currency of the subscription.
   */
  currency: string;
  /**
   * The interval at which the subscription recurs.
   */
  recurring_interval: RecurringInterval;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on.
   */
  recurring_interval_count: number;
  /**
   * The status of the subscription.
   */
  status: SubscriptionStatus;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * The start timestamp of the current meter period, if the product has a meter cycle set. Metered credits are granted and overage is settled on this cadence.
   */
  current_meter_period_start: string | null;
  /**
   * The end timestamp of the current meter period, if the product has a meter cycle set. This is when credits next renew.
   */
  current_meter_period_end: string | null;
  /**
   * The start timestamp of the trial period, if any.
   */
  trial_start: string | null;
  /**
   * The end timestamp of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription was canceled. The subscription might still be active if `cancel_at_period_end` is `true`.
   */
  canceled_at: string | null;
  /**
   * The timestamp when the subscription started.
   */
  started_at: string;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
  /**
   * The timestamp when the subscription ended.
   */
  ended_at: string | null;
  /**
   * The timestamp when the subscription entered `past_due` status.
   */
  past_due_at?: string | null;
  /**
   * Whether the subscription will be paused at the end of the current period.
   */
  pause_at_period_end: boolean;
  /**
   * The timestamp when the subscription was paused.
   */
  paused_at: string | null;
  /**
   * The timestamp when a paused subscription is scheduled to automatically resume, if set.
   */
  resumes_at: string | null;
  /**
   * The ID of the subscribed customer.
   */
  customer_id: string;
  /**
   * The ID of the subscribed product.
   */
  product_id: string;
  /**
   * The ID of the applied discount, if any.
   */
  discount_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * The number of seats for seat-based subscriptions. None for non-seat subscriptions.
   */
  seats?: number | null;
  /**
   * The number of units for unit-based subscriptions. None for non-unit subscriptions.
   */
  units: number | null;
  /**
   * customer_cancellation_reason
   */
  customer_cancellation_reason: CustomerCancellationReason | null;
  /**
   * customer_cancellation_comment
   */
  customer_cancellation_comment: string | null;
}

/**
 * Schema to update an order.
 */
export interface CustomerOrderUpdate {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
}

/**
 * CustomerOrganization
 */
export interface CustomerOrganization {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Organization name for display, falling back to the slug and then the ID.
   */
  display_name: string;
  /**
   * Organization name shown in checkout, customer portal, emails etc.
   */
  name: string | null;
  /**
   * Organization slug used in checkout, the customer portal and card statements.
   */
  slug: string | null;
  /**
   * Avatar URL shown in checkout, customer portal, emails etc.
   */
  avatar_url: string | null;
  /**
   * Proration behavior applied when customer updates their subscription from the portal.
   */
  proration_behavior: SubscriptionProrationBehavior | "auto";
  /**
   * Whether customers can update their subscriptions from the customer portal.
   */
  allow_customer_updates: boolean;
  /**
   * Settings related to the customer portal
   */
  customer_portal_settings: OrganizationCustomerPortalSettings;
  /**
   * Feature flags for the customer portal.
   */
  organization_features?: CustomerOrganizationFeatureSettings;
}

/**
 * Schema of an organization and related data for customer portal.
 */
export interface CustomerOrganizationData {
  /**
   * organization
   */
  organization: CustomerOrganization;
  /**
   * products
   */
  products: CustomerProduct[];
}

/**
 * Feature flags exposed to the customer portal.
 */
export interface CustomerOrganizationFeatureSettings {
  /**
   * Whether localization is enabled for this organization.
   */
  checkout_localization_enabled?: boolean;
}

/**
 * CustomerPaymentMethodCard
 */
export interface CustomerPaymentMethodCard {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: "card";
  /**
   * method_metadata
   */
  method_metadata: PaymentMethodCardMetadata;
  /**
   * Whether this payment method is the customer's default payment method.
   */
  is_default: boolean;
}

/**
 * CustomerPaymentMethodConfirm
 */
export interface CustomerPaymentMethodConfirm {
  /**
   * setup_intent_id
   */
  setup_intent_id: string;
  /**
   * set_default
   */
  set_default: boolean;
}

/**
 * CustomerPaymentMethodCreate
 */
export interface CustomerPaymentMethodCreate {
  /**
   * confirmation_token_id
   */
  confirmation_token_id: string;
  /**
   * set_default
   */
  set_default: boolean;
  /**
   * return_url
   */
  return_url: string;
}

/**
 * CustomerPaymentMethodCreateRequiresActionResponse
 */
export interface CustomerPaymentMethodCreateRequiresActionResponse {
  /**
   * status
   */
  status: "requires_action";
  /**
   * client_secret
   */
  client_secret: string;
}

/**
 * CustomerPaymentMethodCreateSucceededResponse
 */
export interface CustomerPaymentMethodCreateSucceededResponse {
  /**
   * status
   */
  status: "succeeded";
  /**
   * payment_method
   */
  payment_method: CustomerPaymentMethod;
}

/**
 * CustomerPaymentMethodGeneric
 */
export interface CustomerPaymentMethodGeneric {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: string;
  /**
   * Whether this payment method is the customer's default payment method.
   */
  is_default: boolean;
}

/**
 * CustomerPaymentMethodKrCard
 */
export interface CustomerPaymentMethodKrCard {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: "kr_card";
  /**
   * method_metadata
   */
  method_metadata: PaymentMethodKrCardMetadata;
  /**
   * Whether this payment method is the customer's default payment method.
   */
  is_default: boolean;
}

/**
 * CustomerPortalCustomer
 */
export interface CustomerPortalCustomer {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * email
   */
  email: string | null;
  /**
   * email_verified
   */
  email_verified: boolean;
  /**
   * name
   */
  name: string | null;
  /**
   * billing_name
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * oauth_accounts
   */
  oauth_accounts: Record<string, CustomerPortalOAuthAccount>;
  /**
   * default_payment_method_id
   */
  default_payment_method_id?: string | null;
  /**
   * type
   */
  type?: CustomerType | null;
  /**
   * locale
   */
  locale?: string | null;
}

/**
 * CustomerPortalCustomerSettings
 */
export interface CustomerPortalCustomerSettings {
  /**
   * allow_email_change
   */
  allow_email_change?: boolean;
}

/**
 * CustomerPortalCustomerUpdate
 */
export interface CustomerPortalCustomerUpdate {
  /**
   * billing_name
   */
  billing_name?: string;
  /**
   * billing_address
   */
  billing_address?: AddressInput;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * default_payment_method_id
   */
  default_payment_method_id?: string;
}

/**
 * A member of the customer's team as seen in the customer portal.
 */
export interface CustomerPortalMember {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The email address of the member.
   */
  email: string;
  /**
   * The name of the member.
   */
  name: string | null;
  /**
   * The role of the member within the team.
   */
  role: MemberRole;
}

/**
 * Schema for adding a new member to the customer's team.
 */
export interface CustomerPortalMemberCreate {
  /**
   * The email address of the new member.
   */
  email: string;
  /**
   * The name of the new member (optional).
   */
  name?: string | null;
  /**
   * The role for the new member. Defaults to 'member'.
   */
  role?: MemberRole;
}

/**
 * Schema for updating a member in the customer portal.
 */
export interface CustomerPortalMemberUpdate {
  /**
   * The new name for the member.
   */
  name?: string;
  /**
   * The new role for the member.
   */
  role?: MemberRole;
}

/**
 * CustomerPortalOAuthAccount
 */
export interface CustomerPortalOAuthAccount {
  /**
   * account_id
   */
  account_id: string;
  /**
   * account_username
   */
  account_username: string | null;
}

/**
 * CustomerPortalSubscriptionSettings
 */
export interface CustomerPortalSubscriptionSettings {
  /**
   * update_seats
   */
  update_seats: boolean;
  /**
   * update_plan
   */
  update_plan: boolean;
  /**
   * update_units
   */
  update_units?: boolean;
  /**
   * pause
   */
  pause?: boolean;
}

/**
 * CustomerPortalUsageSettings
 */
export interface CustomerPortalUsageSettings {
  /**
   * show
   */
  show: boolean;
}

/**
 * Schema of a product for customer portal.
 */
export interface CustomerProduct {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * List of available prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: BenefitPublic[];
  /**
   * The medias associated to the product.
   */
  medias: ProductMediaFileRead[];
}

/**
 * CustomerSeat
 */
export interface CustomerSeat {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The seat ID
   */
  id: string;
  /**
   * The subscription ID (for recurring seats)
   */
  subscription_id: string | null;
  /**
   * The order ID (for one-time purchase seats)
   */
  order_id: string | null;
  /**
   * Status of the seat
   */
  status: SeatStatus;
  /**
   * The customer ID. When member_model_enabled is true, this is the billing customer (purchaser). When false, this is the seat member customer.
   */
  customer_id: string | null;
  /**
   * The member ID of the seat occupant
   */
  member_id: string | null;
  /**
   * The member associated with this seat
   */
  member: Member | null;
  /**
   * Email of the seat member (set when member_model_enabled is true)
   */
  email: string | null;
  /**
   * The assigned customer email
   */
  customer_email: string | null;
  /**
   * When the invitation token expires
   */
  invitation_token_expires_at: string | null;
  /**
   * When the seat was claimed
   */
  claimed_at: string | null;
  /**
   * When the seat was revoked
   */
  revoked_at: string | null;
  /**
   * Additional metadata for the seat
   */
  seat_metadata: Record<string, unknown> | null;
}

/**
 * CustomerSeatAssign
 */
export interface CustomerSeatAssign {
  /**
   * Subscription ID. Required if neither order_id nor checkout_id is provided.
   */
  subscription_id?: string | null;
  /**
   * Order ID for one-time purchases. Required if subscription_id is not provided.
   */
  order_id?: string | null;
  /**
   * Email of the customer to assign the seat to
   */
  email?: string | null;
  /**
   * External customer ID for the seat assignment
   */
  external_customer_id?: string | null;
  /**
   * Customer ID for the seat assignment
   */
  customer_id?: string | null;
  /**
   * External member ID for the seat assignment. Can be used alone (lookup existing member) or with email (create/validate member).
   */
  external_member_id?: string | null;
  /**
   * Member ID for the seat assignment.
   */
  member_id?: string | null;
  /**
   * Additional metadata for the seat (max 10 keys, 1KB total)
   */
  metadata?: Record<string, unknown> | null;
  /**
   * If true, the seat will be immediately claimed without sending an invitation email. API-only feature.
   */
  immediate_claim?: boolean;
  /**
   * Checkout ID. Resolves to the subscription or order produced by the checkout.
   */
  checkout_id?: string | null;
}

/**
 * Response after successfully claiming a seat.
 */
export interface CustomerSeatClaimResponse {
  /**
   * The claimed seat
   */
  seat: CustomerSeat;
  /**
   * Session token for immediate customer portal access
   */
  customer_session_token: string;
}

/**
 * A customer session that can be used to authenticate as a customer.
 */
export interface CustomerSession {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * token
   */
  token: string;
  /**
   * expires_at
   */
  expires_at: string;
  /**
   * return_url
   */
  return_url: string | null;
  /**
   * customer_portal_url
   */
  customer_portal_url: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: Customer;
}

/**
 * Schema for creating a customer session using an external customer ID.
 */
export interface CustomerSessionCustomerExternalIDCreate {
  /**
   * ID of the member to create a session for. When not provided and the organization has `member_model_enabled`, the owner member of the customer will be used for individual customers. Can't be combined with `external_member_id`.
   */
  member_id?: string | null;
  /**
   * External ID of the member to create a session for. Alternative to `member_id`. Can't be combined with it. Works with either `customer_id` or `external_customer_id`: the member must belong to that customer.
   */
  external_member_id?: string | null;
  /**
   * When set, a back button will be shown in the customer portal to return to this URL.
   */
  return_url?: string | null;
  /**
   * External ID of the customer to create a session for. Can't be combined with `customer_id`.
   */
  external_customer_id: string;
}

/**
 * Schema for creating a customer session using a customer ID.
 */
export interface CustomerSessionCustomerIDCreate {
  /**
   * ID of the member to create a session for. When not provided and the organization has `member_model_enabled`, the owner member of the customer will be used for individual customers. Can't be combined with `external_member_id`.
   */
  member_id?: string | null;
  /**
   * External ID of the member to create a session for. Alternative to `member_id`. Can't be combined with it. Works with either `customer_id` or `external_customer_id`: the member must belong to that customer.
   */
  external_member_id?: string | null;
  /**
   * When set, a back button will be shown in the customer portal to return to this URL.
   */
  return_url?: string | null;
  /**
   * ID of the customer to create a session for. Can't be combined with `external_customer_id`.
   */
  customer_id: string;
}

/**
 * An active benefit grant for a customer.
 */
export interface CustomerStateBenefitGrant {
  /**
   * The ID of the grant.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The timestamp when the benefit was granted.
   */
  granted_at: string;
  /**
   * The ID of the benefit concerned by this grant.
   */
  benefit_id: string;
  /**
   * The external ID of the benefit concerned by this grant, if any. It stays the same across benefit versions.
   */
  external_benefit_id: string | null;
  /**
   * The ID of the member holding this grant, or `None` for a grant to the whole customer.
   */
  member_id: string | null;
  /**
   * The external ID of the member holding this grant, if any. `None` for a grant to the whole customer.
   */
  external_member_id: string | null;
  /**
   * The type of the benefit concerned by this grant.
   */
  benefit_type: BenefitType;
  /**
   * The metadata of the benefit concerned by this grant.
   */
  benefit_metadata: MetadataOutputType;
  /**
   * properties
   */
  properties:
    | BenefitGrantDiscordProperties
    | BenefitGrantGitHubRepositoryProperties
    | BenefitGrantDownloadablesProperties
    | BenefitGrantLicenseKeysProperties
    | BenefitGrantCustomProperties
    | BenefitGrantFeatureFlagProperties
    | BenefitGrantSlackSharedChannelProperties;
}

/**
 * A customer along with additional state information:

* Active subscriptions
* Granted benefits
* Active meters
 */
export interface CustomerStateIndividual {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email: string;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer.
   */
  type: "individual";
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
  /**
   * The customer's active subscriptions.
   */
  active_subscriptions: CustomerStateSubscription[];
  /**
   * The customer's active benefit grants.
   */
  granted_benefits: CustomerStateBenefitGrant[];
  /**
   * The customer's active meters.
   */
  active_meters: CustomerStateMeter[];
}

/**
 * An active meter for a customer, with latest consumed and credited units.
 */
export interface CustomerStateMeter {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the meter.
   */
  meter_id: string;
  /**
   * The external ID of the meter, if any. It stays the same across meter versions.
   */
  external_meter_id: string | null;
  /**
   * The number of consumed units.
   */
  consumed_units: number;
  /**
   * The number of credited units.
   */
  credited_units: number;
  /**
   * The balance of the meter, i.e. the difference between credited and consumed units.
   */
  balance: number;
}

/**
 * An active customer subscription.
 */
export interface CustomerStateSubscription {
  /**
   * The ID of the subscription.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * status
   */
  status: "active" | "trialing";
  /**
   * The amount of the subscription.
   */
  amount: number;
  /**
   * The currency of the subscription.
   */
  currency: string;
  /**
   * The interval at which the subscription recurs.
   */
  recurring_interval: RecurringInterval;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * The start timestamp of the trial period, if any.
   */
  trial_start: string | null;
  /**
   * The end timestamp of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription was canceled. The subscription might still be active if `cancel_at_period_end` is `true`.
   */
  canceled_at: string | null;
  /**
   * The timestamp when the subscription started.
   */
  started_at: string;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
  /**
   * The ID of the subscribed product.
   */
  product_id: string;
  /**
   * The external ID of the subscribed product, if any. It stays the same across product versions.
   */
  external_product_id: string | null;
  /**
   * The ID of the applied discount, if any.
   */
  discount_id: string | null;
  /**
   * The number of seats for seat-based subscriptions. None for non-seat subscriptions.
   */
  seats: number | null;
  /**
   * The number of units for unit-based subscriptions. None for non-unit subscriptions.
   */
  units: number | null;
  /**
   * List of meters associated with the subscription.
   */
  meters: CustomerStateSubscriptionMeter[];
}

/**
 * Current consumption and spending for a subscription meter.
 */
export interface CustomerStateSubscriptionMeter {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The number of consumed units so far in this billing period.
   */
  consumed_units: number;
  /**
   * The number of credited units so far in this billing period.
   */
  credited_units: number;
  /**
   * The amount due in cents so far in this billing period.
   */
  amount: number;
  /**
   * The ID of the meter.
   */
  meter_id: string;
}

/**
 * A team customer along with additional state information:

* Active subscriptions
* Granted benefits
* Active meters
 */
export interface CustomerStateTeam {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer. Team customers can have multiple members.
   */
  type: "team";
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
  /**
   * The customer's active subscriptions.
   */
  active_subscriptions: CustomerStateSubscription[];
  /**
   * The customer's active benefit grants.
   */
  granted_benefits: CustomerStateBenefitGrant[];
  /**
   * The customer's active meters.
   */
  active_meters: CustomerStateMeter[];
}

/**
 * CustomerSubscription
 */
export interface CustomerSubscription {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The amount of the subscription.
   */
  amount: number;
  /**
   * The currency of the subscription.
   */
  currency: string;
  /**
   * The interval at which the subscription recurs.
   */
  recurring_interval: RecurringInterval;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on.
   */
  recurring_interval_count: number;
  /**
   * The status of the subscription.
   */
  status: SubscriptionStatus;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * The start timestamp of the current meter period, if the product has a meter cycle set. Metered credits are granted and overage is settled on this cadence.
   */
  current_meter_period_start: string | null;
  /**
   * The end timestamp of the current meter period, if the product has a meter cycle set. This is when credits next renew.
   */
  current_meter_period_end: string | null;
  /**
   * The start timestamp of the trial period, if any.
   */
  trial_start: string | null;
  /**
   * The end timestamp of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription was canceled. The subscription might still be active if `cancel_at_period_end` is `true`.
   */
  canceled_at: string | null;
  /**
   * The timestamp when the subscription started.
   */
  started_at: string;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
  /**
   * The timestamp when the subscription ended.
   */
  ended_at: string | null;
  /**
   * The timestamp when the subscription entered `past_due` status.
   */
  past_due_at?: string | null;
  /**
   * Whether the subscription will be paused at the end of the current period.
   */
  pause_at_period_end: boolean;
  /**
   * The timestamp when the subscription was paused.
   */
  paused_at: string | null;
  /**
   * The timestamp when a paused subscription is scheduled to automatically resume, if set.
   */
  resumes_at: string | null;
  /**
   * The ID of the subscribed customer.
   */
  customer_id: string;
  /**
   * The ID of the subscribed product.
   */
  product_id: string;
  /**
   * The ID of the applied discount, if any.
   */
  discount_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * The number of seats for seat-based subscriptions. None for non-seat subscriptions.
   */
  seats?: number | null;
  /**
   * The number of units for unit-based subscriptions. None for non-unit subscriptions.
   */
  units: number | null;
  /**
   * customer_cancellation_reason
   */
  customer_cancellation_reason: CustomerCancellationReason | null;
  /**
   * customer_cancellation_comment
   */
  customer_cancellation_comment: string | null;
  /**
   * product
   */
  product: CustomerSubscriptionProduct;
  /**
   * ID of the payment method pinned to the subscription, if any.
   */
  payment_method_id: string | null;
  /**
   * List of enabled prices for the subscription.
   */
  prices: ProductPrice[];
  /**
   * List of meters associated with the subscription.
   */
  meters: CustomerSubscriptionMeter[];
  /**
   * Pending subscription update that will be applied at the beginning of the next period. If `null`, there is no pending update.
   */
  pending_update: PendingSubscriptionUpdate | null;
}

/**
 * CustomerSubscriptionCancel
 */
export interface CustomerSubscriptionCancel {
  /**
   * Cancel an active subscription once the current period ends.

Or uncancel a subscription currently set to be revoked at period end.
   */
  cancel_at_period_end?: boolean;
  /**
   * Customers reason for cancellation.

* `too_expensive`: Too expensive for the customer.
* `missing_features`: Customer is missing certain features.
* `switched_service`: Customer switched to another service.
* `unused`: Customer is not using it enough.
* `customer_service`: Customer is not satisfied with the customer service.
* `low_quality`: Customer is unhappy with the quality.
* `too_complex`: Customer considers the service too complicated.
* `other`: Other reason(s).
   */
  cancellation_reason?: CustomerCancellationReason | null;
  /**
   * Customer feedback and why they decided to cancel.
   */
  cancellation_comment?: string | null;
}

/**
 * CustomerSubscriptionMeter
 */
export interface CustomerSubscriptionMeter {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The number of consumed units so far in this billing period.
   */
  consumed_units: number;
  /**
   * The number of credited units so far in this billing period.
   */
  credited_units: number;
  /**
   * The amount due in cents so far in this billing period.
   */
  amount: number;
  /**
   * The ID of the meter.
   */
  meter_id: string;
  /**
   * meter
   */
  meter: CustomerSubscriptionMeterMeter;
}

/**
 * CustomerSubscriptionMeterMeter
 */
export interface CustomerSubscriptionMeterMeter {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The name of the meter. Will be shown on customer's invoices and usage.
   */
  name: string;
}

/**
 * CustomerSubscriptionPause
 */
export interface CustomerSubscriptionPause {
  /**
   * Pause an active subscription at the end of the current period.

Or cancel a scheduled pause on a subscription set to be paused at
period end.
   */
  pause_at_period_end: boolean;
  /**
   * Date at which the paused subscription should automatically resume. If not set, it stays paused until resumed. Must be after the current period end.
   */
  resumes_at?: string | null;
}

/**
 * CustomerSubscriptionProduct
 */
export interface CustomerSubscriptionProduct {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * List of prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: BenefitPublic[];
  /**
   * List of medias associated to the product.
   */
  medias: ProductMediaFileRead[];
  /**
   * organization
   */
  organization: CustomerOrganization;
}

/**
 * CustomerSubscriptionResume
 */
export interface CustomerSubscriptionResume {
  /**
   * Resume a paused subscription immediately, starting a new billing period and charging the customer.
   */
  resume: true;
}

/**
 * CustomerSubscriptionUpdateClear
 */
export interface CustomerSubscriptionUpdateClear {
  /**
   * Clear the pending subscription update.
   */
  pending_update: null;
}

/**
 * CustomerSubscriptionUpdateProduct
 */
export interface CustomerSubscriptionUpdateProduct {
  /**
   * Update subscription to another product.
   */
  product_id: string;
}

/**
 * CustomerSubscriptionUpdateSeats
 */
export interface CustomerSubscriptionUpdateSeats {
  /**
   * Update the number of seats for this subscription.
   */
  seats: number;
}

/**
 * CustomerSubscriptionUpdateUnits
 */
export interface CustomerSubscriptionUpdateUnits {
  /**
   * Update the number of units for this subscription.
   */
  units: number;
}

/**
 * A team customer in an organization.
 */
export interface CustomerTeam {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer. Team customers can have multiple members.
   */
  type: "team";
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * CustomerTeamCreate
 */
export interface CustomerTeamCreate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * name
   */
  name?: string | null;
  /**
   * billing_name
   */
  billing_name?: string | null;
  /**
   * billing_address
   */
  billing_address?: AddressInput | null;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * Optional owner member to create with the customer. If not provided, an owner member will be automatically created using the customer's email and name.
   */
  owner?: MemberOwnerCreate | null;
  /**
   * type
   */
  type: "team";
  /**
   * The email address of the team customer. Optional for team customers — if omitted, an owner with an email must be provided.
   */
  email?: string | null;
}

/**
 * CustomerUpdate
 */
export interface CustomerUpdate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string;
  /**
   * name
   */
  name?: string | null;
  /**
   * billing_name
   */
  billing_name?: string | null;
  /**
   * billing_address
   */
  billing_address?: AddressInput;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string;
  /**
   * The customer type. Can only be upgraded from 'individual' to 'team', never downgraded.
   */
  type?: CustomerType;
}

/**
 * CustomerUpdateExternalID
 */
export interface CustomerUpdateExternalID {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string;
  /**
   * name
   */
  name?: string | null;
  /**
   * billing_name
   */
  billing_name?: string | null;
  /**
   * billing_address
   */
  billing_address?: AddressInput;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * locale
   */
  locale?: string | null;
}

/**
 * An event created by Polar when a customer is updated.
 */
export interface CustomerUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "customer.updated";
  /**
   * metadata
   */
  metadata: CustomerUpdatedMetadata;
}

/**
 * CustomerUpdatedFields
 */
export interface CustomerUpdatedFields {
  /**
   * name
   */
  name?: string | null;
  /**
   * billing_name
   */
  billing_name?: string | null;
  /**
   * email
   */
  email?: string | null;
  /**
   * billing_address
   */
  billing_address?: AddressDict | null;
  /**
   * tax_id
   */
  tax_id?: string | null;
  /**
   * metadata
   */
  metadata?: Record<string, string | number | boolean> | null;
}

/**
 * CustomerUpdatedMetadata
 */
export interface CustomerUpdatedMetadata {
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer_email
   */
  customer_email: string | null;
  /**
   * customer_name
   */
  customer_name: string | null;
  /**
   * customer_external_id
   */
  customer_external_id: string | null;
  /**
   * updated_fields
   */
  updated_fields: CustomerUpdatedFields;
}

/**
 * Schema to create a fixed amount discount.
 */
export interface DiscountFixedCreate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout. Must be between 3 and 256 characters long and contain only alphanumeric characters.If not provided, the discount can only be applied via the API.
   */
  code?: string | null;
  /**
   * Optional timestamp after which the discount is redeemable.
   */
  starts_at?: string | null;
  /**
   * Optional timestamp after which the discount is no longer redeemable.
   */
  ends_at?: string | null;
  /**
   * Optional maximum number of times the discount can be redeemed.
   */
  max_redemptions?: number | null;
  /**
   * Optional maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer?: number | null;
  /**
   * products
   */
  products?: string[] | null;
  /**
   * The ID of the organization owning the discount. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * type
   */
  type?: "fixed";
  /**
   * For subscriptions, determines if the discount should be applied once on the first invoice, forever, or for a certain number of months determined by `duration_in_months`.
   */
  duration: DiscountDuration;
  /**
   * Number of months the discount should be applied.

Required when `duration` is `repeating`. Must be omitted otherwise.

For this to work on yearly pricing, you should multiply this by 12.
For example, to apply the discount for 2 years, set this to 24.
   */
  duration_in_months?: number | null;
  /**
   * Map of currency to fixed amount to discount from the total. This allows specifying different discount amounts for different currencies.
   */
  amounts: Record<string, number>;
}

/**
 * Schema for a fixed amount discount that is applied once or forever.
 */
export interface DiscountFixedOnceForeverDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
  /**
   * products
   */
  products: DiscountProduct[];
}

/**
 * DiscountFixedOnceForeverDurationBase
 */
export interface DiscountFixedOnceForeverDurationBase {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
}

/**
 * Schema for a fixed amount discount that is applied on every invoice
for a certain number of months.
 */
export interface DiscountFixedRepeatDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
  /**
   * products
   */
  products: DiscountProduct[];
}

/**
 * DiscountFixedRepeatDurationBase
 */
export interface DiscountFixedRepeatDurationBase {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total.
   */
  amounts: Record<string, number>;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
}

/**
 * Schema to create a percentage discount.
 */
export interface DiscountPercentageCreate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout. Must be between 3 and 256 characters long and contain only alphanumeric characters.If not provided, the discount can only be applied via the API.
   */
  code?: string | null;
  /**
   * Optional timestamp after which the discount is redeemable.
   */
  starts_at?: string | null;
  /**
   * Optional timestamp after which the discount is no longer redeemable.
   */
  ends_at?: string | null;
  /**
   * Optional maximum number of times the discount can be redeemed.
   */
  max_redemptions?: number | null;
  /**
   * Optional maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer?: number | null;
  /**
   * products
   */
  products?: string[] | null;
  /**
   * The ID of the organization owning the discount. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * type
   */
  type?: "percentage";
  /**
   * For subscriptions, determines if the discount should be applied once on the first invoice, forever, or for a certain number of months determined by `duration_in_months`.
   */
  duration: DiscountDuration;
  /**
   * Number of months the discount should be applied.

Required when `duration` is `repeating`. Must be omitted otherwise.

For this to work on yearly pricing, you should multiply this by 12.
For example, to apply the discount for 2 years, set this to 24.
   */
  duration_in_months?: number | null;
  /**
   * Discount percentage in basis points.

A basis point is 1/100th of a percent.
For example, to create a 25.5% discount, set this to 2550.
   */
  basis_points: number;
}

/**
 * Schema for a percentage discount that is applied once or forever.
 */
export interface DiscountPercentageOnceForeverDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
  /**
   * products
   */
  products: DiscountProduct[];
}

/**
 * DiscountPercentageOnceForeverDurationBase
 */
export interface DiscountPercentageOnceForeverDurationBase {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
}

/**
 * Schema for a percentage discount that is applied on every invoice
for a certain number of months.
 */
export interface DiscountPercentageRepeatDuration {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
  /**
   * products
   */
  products: DiscountProduct[];
}

/**
 * DiscountPercentageRepeatDurationBase
 */
export interface DiscountPercentageRepeatDurationBase {
  /**
   * duration
   */
  duration: DiscountDuration;
  /**
   * duration_in_months
   */
  duration_in_months: number;
  /**
   * type
   */
  type: DiscountType;
  /**
   * Discount percentage in basis points. A basis point is 1/100th of a percent. For example, 1000 basis points equals a 10% discount.
   */
  basis_points: number;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name: string;
  /**
   * Code customers can use to apply the discount during checkout.
   */
  code: string | null;
  /**
   * Timestamp after which the discount is redeemable.
   */
  starts_at: string | null;
  /**
   * Timestamp after which the discount is no longer redeemable.
   */
  ends_at: string | null;
  /**
   * Maximum number of times the discount can be redeemed.
   */
  max_redemptions: number | null;
  /**
   * Maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer: number | null;
  /**
   * Number of times the discount has been redeemed.
   */
  redemptions_count: number;
  /**
   * The organization ID.
   */
  organization_id: string;
}

/**
 * A product that a discount can be applied to.
 */
export interface DiscountProduct {
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
}

/**
 * DiscountRedemptionLimitReached
 */
export interface DiscountRedemptionLimitReached {
  /**
   * error
   */
  error: "DiscountRedemptionLimitReached";
  /**
   * detail
   */
  detail: string;
}

/**
 * Schema to update a discount.
 */
export interface DiscountUpdate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Name of the discount. Will be displayed to the customer when the discount is applied.
   */
  name?: string;
  /**
   * Code customers can use to apply the discount during checkout. Must be between 3 and 256 characters long and contain only alphanumeric characters.If not provided, the discount can only be applied via the API.
   */
  code?: string | null;
  /**
   * Optional timestamp after which the discount is redeemable.
   */
  starts_at?: string | null;
  /**
   * Optional timestamp after which the discount is no longer redeemable.
   */
  ends_at?: string | null;
  /**
   * Optional maximum number of times the discount can be redeemed.
   */
  max_redemptions?: number | null;
  /**
   * Optional maximum number of times the discount can be redeemed by a single customer.
   */
  max_redemptions_per_customer?: number | null;
  /**
   * duration
   */
  duration?: DiscountDuration;
  /**
   * Number of months the discount should be applied.

For this to work on yearly pricing, you should multiply this by 12.
For example, to apply the discount for 2 years, set this to 24.
   */
  duration_in_months?: number;
  /**
   * type
   */
  type?: DiscountType;
  /**
   * Map of currency to fixed amount to discount from the total. This allows specifying different discount amounts for different currencies.
   */
  amounts?: Record<string, number>;
  /**
   * Discount percentage in basis points.

A basis point is 1/100th of a percent.
For example, to create a 25.5% discount, set this to 2550.
   */
  basis_points?: number;
  /**
   * List of product IDs the discount can be applied to.
   */
  products?: string[];
}

/**
 * Schema representing a dispute.

A dispute is a challenge raised by a customer or their bank regarding a payment.
 */
export interface Dispute {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Status of the dispute. `prevented` means we issued a refund before the dispute was escalated, avoiding any fees.
   */
  status: DisputeStatus;
  /**
   * Whether the dispute has been resolved (won or lost).
   */
  resolved: boolean;
  /**
   * Whether the dispute is closed (prevented, won, or lost).
   */
  closed: boolean;
  /**
   * Amount in cents disputed.
   */
  amount: number;
  /**
   * Tax amount in cents disputed.
   */
  tax_amount: number;
  /**
   * Currency code of the dispute.
   */
  currency: string;
  /**
   * The reason for the dispute as reported by the card network (e.g. `fraudulent`, `product_not_received`). `None` until the processor reports it.
   */
  reason: string | null;
  /**
   * Deadline to submit evidence in response to the dispute. `None` when no response is required.
   */
  evidence_due_by: string | null;
  /**
   * Whether the evidence submission deadline has passed.
   */
  past_due: boolean;
  /**
   * The ID of the order associated with the dispute.
   */
  order_id: string;
  /**
   * The ID of the payment associated with the dispute.
   */
  payment_id: string;
  /**
   * The customer who was charged for the disputed payment.
   */
  customer: DisputeCustomer;
  /**
   * The ID of the support case for this dispute, if one was opened.
   */
  case_id: string | null;
  /**
   * The evidence to provide when countering the dispute, based on its `reason`.
   */
  evidence_requirements: DisputeEvidenceRequirement[];
}

/**
 * DisputeAutoAcceptNotEnabled
 */
export interface DisputeAutoAcceptNotEnabled {
  /**
   * error
   */
  error: "DisputeAutoAcceptNotEnabled";
  /**
   * detail
   */
  detail: string;
}

/**
 * DisputeCustomer
 */
export interface DisputeCustomer {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer: 'individual' for single users, 'team' for customers with multiple members.
   */
  type: CustomerType;
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * A piece of evidence that supports countering a dispute.
 */
export interface DisputeEvidenceRequirement {
  /**
   * The evidence the card network expects.
   */
  field: DisputeEvidenceField;
  /**
   * Whether the evidence is text or an uploaded file.
   */
  kind: DisputeEvidenceKind;
  /**
   * Who provides the evidence. `platform` evidence is filled in by Polar from the order.
   */
  source: DisputeEvidenceSource;
}

/**
 * DisputeNotOpenError
 */
export interface DisputeNotOpenError {
  /**
   * error
   */
  error: "DisputeNotOpenError";
  /**
   * detail
   */
  detail: string;
}

/**
 * Schema to create a file to be associated with the downloadables benefit.
 */
export interface DownloadableFileCreate {
  /**
   * organization_id
   */
  organization_id?: string | null;
  /**
   * name
   */
  name: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
  /**
   * upload
   */
  upload: S3FileCreateMultipart;
  /**
   * service
   */
  service: "downloadable";
  /**
   * version
   */
  version?: string | null;
}

/**
 * File to be associated with the downloadables benefit.
 */
export interface DownloadableFileRead {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * version
   */
  version: string | null;
  /**
   * service
   */
  service: "downloadable";
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * created_at
   */
  created_at: string;
  /**
   * flagged_malicious_at
   */
  flagged_malicious_at: string | null;
  /**
   * size_readable
   */
  size_readable: string;
}

/**
 * DownloadableRead
 */
export interface DownloadableRead {
  /**
   * id
   */
  id: string;
  /**
   * benefit_id
   */
  benefit_id: string;
  /**
   * file
   */
  file: FileDownload;
}

/**
 * EventCreateCustomer
 */
export interface EventCreateCustomer {
  /**
   * The timestamp of the event.
   */
  timestamp?: string;
  /**
   * The name of the event.
   */
  name: string;
  /**
   * The ID of the organization owning the event. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * Your unique identifier for this event. Useful for deduplication and parent-child relationships.
   */
  external_id?: string | null;
  /**
   * The ID of the parent event. Can be either a Polar event ID (UUID) or an external event ID.
   */
  parent_id?: string | null;
  /**
   * Key-value object allowing you to store additional information about the event. Some keys like `_llm` are structured data that are handled specially by Polar.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: EventMetadataInput;
  /**
   * ID of the customer in your Polar organization associated with the event. Can't be combined with `external_customer_id` or `external_member_id`.
   */
  customer_id: string;
  /**
   * ID of the member within the customer's organization who performed the action. Used for member-level attribution in B2B. Can't be combined with `external_customer_id` or `external_member_id`.
   */
  member_id?: string | null;
}

/**
 * EventCreateExternalCustomer
 */
export interface EventCreateExternalCustomer {
  /**
   * The timestamp of the event.
   */
  timestamp?: string;
  /**
   * The name of the event.
   */
  name: string;
  /**
   * The ID of the organization owning the event. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * Your unique identifier for this event. Useful for deduplication and parent-child relationships.
   */
  external_id?: string | null;
  /**
   * The ID of the parent event. Can be either a Polar event ID (UUID) or an external event ID.
   */
  parent_id?: string | null;
  /**
   * Key-value object allowing you to store additional information about the event. Some keys like `_llm` are structured data that are handled specially by Polar.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: EventMetadataInput;
  /**
   * ID of the customer in your system associated with the event. Can't be combined with `customer_id` or `member_id`.
   */
  external_customer_id: string;
  /**
   * ID of the member in your system within the customer's organization who performed the action. Used for member-level attribution in B2B. Can't be combined with `customer_id` or `member_id`.
   */
  external_member_id?: string | null;
}

/**
 * EventMetadataInput
 */
export interface EventMetadataInput {
  /**
   * _cost
   */
  _cost?: CostMetadataInput;
  /**
   * _llm
   */
  _llm?: LLMMetadata;
  [key: string]: string | number | boolean | CostMetadataInput | LLMMetadata | undefined;
}

/**
 * EventMetadataOutput
 */
export interface EventMetadataOutput {
  /**
   * _cost
   */
  _cost?: CostMetadataOutput;
  /**
   * _llm
   */
  _llm?: LLMMetadata;
  [key: string]: string | number | boolean | CostMetadataOutput | LLMMetadata | undefined;
}

/**
 * EventName
 */
export interface EventName {
  /**
   * The name of the event.
   */
  name: string;
  /**
   * Human readable label of the event.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: EventSource;
  /**
   * Number of times the event has occurred.
   */
  occurrences: number;
  /**
   * The first time the event occurred.
   */
  first_seen: string;
  /**
   * The last time the event occurred.
   */
  last_seen: string;
}

/**
 * EventType
 */
export interface EventType {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The name of the event type.
   */
  name: string;
  /**
   * The label for the event type.
   */
  label: string;
  /**
   * Property path to extract dynamic label from event metadata.
   */
  label_property_selector?: string | null;
  /**
   * The ID of the organization owning the event type.
   */
  organization_id: string;
}

/**
 * EventTypeUpdate
 */
export interface EventTypeUpdate {
  /**
   * The label for the event type.
   */
  label: string;
  /**
   * Property path to extract a dynamic label from event metadata (e.g., 'subject' or 'metadata.subject'). Set to `null` to clear it.
   */
  label_property_selector?: string | null;
}

/**
 * EventTypeWithStats
 */
export interface EventTypeWithStats {
  /**
   * The ID of the event type. Null for system event types.
   */
  id?: string | null;
  /**
   * Creation timestamp of the event type. Null for system event types.
   */
  created_at?: string | null;
  /**
   * Last modification timestamp of the event type. Null for system event types.
   */
  modified_at?: string | null;
  /**
   * The name of the event type.
   */
  name: string;
  /**
   * The label for the event type.
   */
  label: string;
  /**
   * Property path to extract dynamic label from event metadata.
   */
  label_property_selector?: string | null;
  /**
   * The ID of the organization owning the event type.
   */
  organization_id: string;
  /**
   * The source of the events (system or user).
   */
  source: EventSource;
  /**
   * Number of times the event has occurred.
   */
  occurrences: number;
  /**
   * The first time the event occurred.
   */
  first_seen: string;
  /**
   * The last time the event occurred.
   */
  last_seen: string;
}

/**
 * EventsIngest
 */
export interface EventsIngest {
  /**
   * List of events to ingest.
   */
  events: (EventCreateCustomer | EventCreateExternalCustomer)[];
}

/**
 * EventsIngestResponse
 */
export interface EventsIngestResponse {
  /**
   * Number of events inserted.
   */
  inserted: number;
  /**
   * Number of duplicate events skipped.
   */
  duplicates?: number;
}

/**
 * A price that already exists for this product.

Useful when updating a product if you want to keep an existing price.
 */
export interface ExistingProductPrice {
  /**
   * id
   */
  id: string;
}

/**
 * ExpiredCheckoutError
 */
export interface ExpiredCheckoutError {
  /**
   * error
   */
  error: "ExpiredCheckoutError";
  /**
   * detail
   */
  detail: string;
}

/**
 * FileDownload
 */
export interface FileDownload {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * download
   */
  download: S3DownloadURL;
  /**
   * version
   */
  version: string | null;
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * service
   */
  service: FileServiceTypes;
  /**
   * size_readable
   */
  size_readable: string;
}

/**
 * FilePatch
 */
export interface FilePatch {
  /**
   * name
   */
  name?: string;
  /**
   * version
   */
  version?: string;
}

/**
 * FileUpload
 */
export interface FileUpload {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * upload
   */
  upload: S3FileUploadMultipart;
  /**
   * version
   */
  version: string | null;
  /**
   * is_uploaded
   */
  is_uploaded?: boolean;
  /**
   * service
   */
  service: FileServiceTypes;
  /**
   * size_readable
   */
  size_readable: string;
}

/**
 * FileUploadCompleted
 */
export interface FileUploadCompleted {
  /**
   * id
   */
  id: string;
  /**
   * path
   */
  path: string;
  /**
   * parts
   */
  parts: S3FileUploadCompletedPart[];
}

/**
 * Filter
 */
export interface Filter {
  /**
   * conjunction
   */
  conjunction: FilterConjunction;
  /**
   * clauses
   */
  clauses: (FilterClause | Filter)[];
}

/**
 * FilterClause
 */
export interface FilterClause {
  /**
   * property
   */
  property: string;
  /**
   * operator
   */
  operator: FilterOperator;
  /**
   * value
   */
  value: string | number | boolean;
}

/**
 * Schema of a payment with a generic payment method.
 */
export interface GenericPayment {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The payment processor.
   */
  processor: PaymentProcessor;
  /**
   * The payment status.
   */
  status: PaymentStatus;
  /**
   * The payment amount in cents.
   */
  amount: number;
  /**
   * The payment currency
   */
  currency: string;
  /**
   * The payment method used.
   */
  method: string;
  /**
   * What initiated this payment attempt, e.g. initial purchase, subscription renewal, or an automated dunning retry.
   */
  trigger: PaymentTrigger | null;
  /**
   * Error code, if the payment was declined.
   */
  decline_reason: string | null;
  /**
   * Human-readable error message, if the payment was declined.
   */
  decline_message: string | null;
  /**
   * The ID of the organization that owns the payment.
   */
  organization_id: string;
  /**
   * The ID of the checkout session associated with this payment.
   */
  checkout_id: string | null;
  /**
   * The ID of the order associated with this payment.
   */
  order_id: string | null;
  /**
   * Additional metadata from the payment processor for internal use.
   */
  processor_metadata?: Record<string, unknown>;
}

/**
 * GrantedLicenseKey
 */
export interface GrantedLicenseKey {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: LicenseKeyCustomer;
  /**
   * The ID of the seat member holding this key, if any.
   */
  member_id: string | null;
  /**
   * The seat member holding this key. Set for keys granted through a seat-based product; `null` for keys granted to the customer directly.
   */
  member: LicenseKeyMember | null;
  /**
   * The benefit ID.
   */
  benefit_id: string;
  /**
   * key
   */
  key: string;
  /**
   * display_key
   */
  display_key: string;
  /**
   * status
   */
  status: "granted";
  /**
   * limit_activations
   */
  limit_activations: number | null;
  /**
   * usage
   */
  usage: number;
  /**
   * limit_usage
   */
  limit_usage: number | null;
  /**
   * validations
   */
  validations: number;
  /**
   * last_validated_at
   */
  last_validated_at: string | null;
  /**
   * expires_at
   */
  expires_at: string | null;
  /**
   * The ID of the subscription granting the license key.
   */
  subscription_id: string | null;
  /**
   * The subscription granting the license key, if any.
   */
  subscription: LicenseKeySubscription | null;
  /**
   * The ID of the one-time order granting the license key.
   */
  order_id: string | null;
  /**
   * The one-time order granting the license key, if any.
   */
  order: LicenseKeyOrder | null;
}

/**
 * HTTPValidationError
 */
export interface HTTPValidationError {
  /**
   * detail
   */
  detail?: ValidationError[];
}

/**
 * HostedPortalUnavailable
 */
export interface HostedPortalUnavailable {
  /**
   * error
   */
  error: "HostedPortalUnavailable";
  /**
   * detail
   */
  detail: string;
}

/**
 * InactiveSubscription
 */
export interface InactiveSubscription {
  /**
   * error
   */
  error: "InactiveSubscription";
  /**
   * detail
   */
  detail: string;
}

/**
 * IntrospectTokenResponse
 */
export interface IntrospectTokenResponse {
  /**
   * active
   */
  active: boolean;
  /**
   * client_id
   */
  client_id: string;
  /**
   * token_type
   */
  token_type: TokenType;
  /**
   * scope
   */
  scope: string;
  /**
   * sub_type
   */
  sub_type: SubType;
  /**
   * sub
   */
  sub: string;
  /**
   * organizations
   */
  organizations: string[];
  /**
   * aud
   */
  aud: string;
  /**
   * iss
   */
  iss: string;
  /**
   * exp
   */
  exp: number;
  /**
   * iat
   */
  iat: number;
}

/**
 * Schema of a payment with a South Korean card payment method.
 */
export interface KrCardPayment {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The payment processor.
   */
  processor: PaymentProcessor;
  /**
   * The payment status.
   */
  status: PaymentStatus;
  /**
   * The payment amount in cents.
   */
  amount: number;
  /**
   * The payment currency
   */
  currency: string;
  /**
   * The payment method used.
   */
  method: "kr_card";
  /**
   * What initiated this payment attempt, e.g. initial purchase, subscription renewal, or an automated dunning retry.
   */
  trigger: PaymentTrigger | null;
  /**
   * Error code, if the payment was declined.
   */
  decline_reason: string | null;
  /**
   * Human-readable error message, if the payment was declined.
   */
  decline_message: string | null;
  /**
   * The ID of the organization that owns the payment.
   */
  organization_id: string;
  /**
   * The ID of the checkout session associated with this payment.
   */
  checkout_id: string | null;
  /**
   * The ID of the order associated with this payment.
   */
  order_id: string | null;
  /**
   * Additional metadata from the payment processor for internal use.
   */
  processor_metadata?: Record<string, unknown>;
  /**
   * Additional metadata for the South Korean card payment method.
   */
  method_metadata: KrCardPaymentMetadata;
}

/**
 * Additional metadata for a South Korean card payment method.
 */
export interface KrCardPaymentMetadata {
  /**
   * The local South Korean card brand used for the payment.
   */
  brand: string | null;
  /**
   * The last 4 digits of the card number.
   */
  last4: string | null;
}

/**
 * LLMMetadata
 */
export interface LLMMetadata {
  /**
   * The vendor of the event.
   */
  vendor: string;
  /**
   * The model used for the event.
   */
  model: string;
  /**
   * The LLM prompt used for the event.
   */
  prompt?: string | null;
  /**
   * The LLM response used for the event.
   */
  response?: string | null;
  /**
   * The number of LLM input tokens used for the event.
   */
  input_tokens: number;
  /**
   * The number of LLM input tokens neither read from nor written to the cache. `input_tokens` is the sum of `uncached_input_tokens`, `cache_read_input_tokens` and `cache_write_input_tokens`.
   */
  uncached_input_tokens?: number;
  /**
   * The number of LLM input tokens read from the cache. Part of `input_tokens`. Replaces the deprecated `cached_input_tokens`.
   */
  cache_read_input_tokens?: number;
  /**
   * The number of LLM input tokens written to the cache, with any retention. Part of `input_tokens`.
   */
  cache_write_input_tokens?: number;
  /**
   * The part of `cache_write_input_tokens` written to the cache with a 1-hour retention.
   */
  cache_write_1h_input_tokens?: number;
  /**
   * The number of LLM cached tokens that were used for the event.
   */
  cached_input_tokens?: number;
  /**
   * The number of LLM output tokens used for the event.
   */
  output_tokens: number;
  /**
   * The number of LLM reasoning (thinking) tokens used for the event. Part of `output_tokens`.
   */
  reasoning_output_tokens?: number;
  /**
   * The total number of LLM tokens used for the event.
   */
  total_tokens: number;
}

/**
 * LicenseKeyActivate
 */
export interface LicenseKeyActivate {
  /**
   * key
   */
  key: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * label
   */
  label: string;
  /**
   * Key-value object allowing you to set conditions that must match when validating the license key.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  conditions?: Record<string, string | number | boolean>;
  /**
   * Key-value object allowing you to store additional information about the activation

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  meta?: Record<string, string | number | boolean>;
}

/**
 * LicenseKeyActivationBase
 */
export interface LicenseKeyActivationBase {
  /**
   * id
   */
  id: string;
  /**
   * license_key_id
   */
  license_key_id: string;
  /**
   * label
   */
  label: string;
  /**
   * meta
   */
  meta: Record<string, string | number | boolean>;
  /**
   * created_at
   */
  created_at: string;
  /**
   * modified_at
   */
  modified_at: string | null;
}

/**
 * LicenseKeyActivationCreated
 */
export interface LicenseKeyActivationCreated {
  /**
   * id
   */
  id: string;
  /**
   * license_key_id
   */
  license_key_id: string;
  /**
   * label
   */
  label: string;
  /**
   * meta
   */
  meta: Record<string, string | number | boolean>;
  /**
   * created_at
   */
  created_at: string;
  /**
   * modified_at
   */
  modified_at: string | null;
  /**
   * license_key
   */
  license_key: GrantedLicenseKey;
}

/**
 * LicenseKeyActivationRead
 */
export interface LicenseKeyActivationRead {
  /**
   * id
   */
  id: string;
  /**
   * license_key_id
   */
  license_key_id: string;
  /**
   * label
   */
  label: string;
  /**
   * meta
   */
  meta: Record<string, string | number | boolean>;
  /**
   * created_at
   */
  created_at: string;
  /**
   * modified_at
   */
  modified_at: string | null;
  /**
   * license_key
   */
  license_key: LicenseKeyRead;
}

/**
 * LicenseKeyCustomer
 */
export interface LicenseKeyCustomer {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer: 'individual' for single users, 'team' for customers with multiple members.
   */
  type: CustomerType;
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * LicenseKeyDeactivate
 */
export interface LicenseKeyDeactivate {
  /**
   * key
   */
  key: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * activation_id
   */
  activation_id: string;
}

/**
 * LicenseKeyMember
 */
export interface LicenseKeyMember {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The email address of the seat member.
   */
  email: string;
  /**
   * The external ID of the seat member, if set.
   */
  external_id: string | null;
}

/**
 * LicenseKeyOrder
 */
export interface LicenseKeyOrder {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * status
   */
  status: OrderStatus;
  /**
   * Whether the order has been paid for.
   */
  paid: boolean;
}

/**
 * LicenseKeyRead
 */
export interface LicenseKeyRead {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: LicenseKeyCustomer;
  /**
   * The ID of the seat member holding this key, if any.
   */
  member_id: string | null;
  /**
   * The seat member holding this key. Set for keys granted through a seat-based product; `null` for keys granted to the customer directly.
   */
  member: LicenseKeyMember | null;
  /**
   * The benefit ID.
   */
  benefit_id: string;
  /**
   * key
   */
  key: string;
  /**
   * display_key
   */
  display_key: string;
  /**
   * status
   */
  status: LicenseKeyStatus;
  /**
   * limit_activations
   */
  limit_activations: number | null;
  /**
   * usage
   */
  usage: number;
  /**
   * limit_usage
   */
  limit_usage: number | null;
  /**
   * validations
   */
  validations: number;
  /**
   * last_validated_at
   */
  last_validated_at: string | null;
  /**
   * expires_at
   */
  expires_at: string | null;
}

/**
 * LicenseKeySubscription
 */
export interface LicenseKeySubscription {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The status of the subscription.
   */
  status: SubscriptionStatus;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
}

/**
 * LicenseKeyUpdate
 */
export interface LicenseKeyUpdate {
  /**
   * status
   */
  status?: LicenseKeyStatus;
  /**
   * usage
   */
  usage?: number;
  /**
   * limit_activations
   */
  limit_activations?: number | null;
  /**
   * limit_usage
   */
  limit_usage?: number | null;
  /**
   * expires_at
   */
  expires_at?: string | null;
}

/**
 * LicenseKeyValidate
 */
export interface LicenseKeyValidate<R extends References = NoConfig> {
  /**
   * key
   */
  key: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * activation_id
   */
  activation_id?: string;
  /**
   * The benefit ID.
   */
  benefit_id?: string;
  /**
   * The ID in your system of the benefit the license key must belong to. Matches every version of the benefit. Can't be combined with `benefit_id`.
   */
  external_benefit_id?: CatalogReference<R, "benefits">;
  /**
   * customer_id
   */
  customer_id?: string;
  /**
   * The ID in your system of the customer the license key must belong to. Can't be combined with `customer_id`.
   */
  external_customer_id?: string;
  /**
   * increment_usage
   */
  increment_usage?: number;
  /**
   * Key-value object allowing you to set conditions that must match when validating the license key.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  conditions?: Record<string, string | number | boolean>;
}

/**
 * LicenseKeyWithActivations
 */
export interface LicenseKeyWithActivations {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: LicenseKeyCustomer;
  /**
   * The ID of the seat member holding this key, if any.
   */
  member_id: string | null;
  /**
   * The seat member holding this key. Set for keys granted through a seat-based product; `null` for keys granted to the customer directly.
   */
  member: LicenseKeyMember | null;
  /**
   * The benefit ID.
   */
  benefit_id: string;
  /**
   * key
   */
  key: string;
  /**
   * display_key
   */
  display_key: string;
  /**
   * status
   */
  status: LicenseKeyStatus;
  /**
   * limit_activations
   */
  limit_activations: number | null;
  /**
   * usage
   */
  usage: number;
  /**
   * limit_usage
   */
  limit_usage: number | null;
  /**
   * validations
   */
  validations: number;
  /**
   * last_validated_at
   */
  last_validated_at: string | null;
  /**
   * expires_at
   */
  expires_at: string | null;
  /**
   * activations
   */
  activations: LicenseKeyActivationBase[];
}

/**
 * ListResourceBenefit
 */
export interface ListResourceBenefit {
  /**
   * items
   */
  items: Benefit[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceBenefitDownloadableFile
 */
export interface ListResourceBenefitDownloadableFile {
  /**
   * items
   */
  items: BenefitDownloadableFile[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceBenefitGrant
 */
export interface ListResourceBenefitGrant {
  /**
   * items
   */
  items: BenefitGrant[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCheckout
 */
export interface ListResourceCheckout {
  /**
   * items
   */
  items: Checkout[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCheckoutLink
 */
export interface ListResourceCheckoutLink {
  /**
   * items
   */
  items: CheckoutLink[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomField
 */
export interface ListResourceCustomField {
  /**
   * items
   */
  items: CustomField[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomer
 */
export interface ListResourceCustomer {
  /**
   * items
   */
  items: Customer[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerBenefitGrant
 */
export interface ListResourceCustomerBenefitGrant {
  /**
   * items
   */
  items: CustomerBenefitGrant[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerCustomerMeter
 */
export interface ListResourceCustomerCustomerMeter {
  /**
   * items
   */
  items: CustomerCustomerMeter[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerMeter
 */
export interface ListResourceCustomerMeter {
  /**
   * items
   */
  items: CustomerMeter[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerOrder
 */
export interface ListResourceCustomerOrder {
  /**
   * items
   */
  items: CustomerOrder[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerPaymentMethod
 */
export interface ListResourceCustomerPaymentMethod {
  /**
   * items
   */
  items: CustomerPaymentMethod[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerPortalMember
 */
export interface ListResourceCustomerPortalMember {
  /**
   * items
   */
  items: CustomerPortalMember[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceCustomerSubscription
 */
export interface ListResourceCustomerSubscription {
  /**
   * items
   */
  items: CustomerSubscription[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceDiscount
 */
export interface ListResourceDiscount {
  /**
   * items
   */
  items: Discount[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceDispute
 */
export interface ListResourceDispute {
  /**
   * items
   */
  items: Dispute[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceDownloadableRead
 */
export interface ListResourceDownloadableRead {
  /**
   * items
   */
  items: DownloadableRead[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceEvent
 */
export interface ListResourceEvent {
  /**
   * items
   */
  items: Event[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceEventName
 */
export interface ListResourceEventName {
  /**
   * items
   */
  items: EventName[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceEventTypeWithStats
 */
export interface ListResourceEventTypeWithStats {
  /**
   * items
   */
  items: EventTypeWithStats[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceFileRead
 */
export interface ListResourceFileRead {
  /**
   * items
   */
  items: FileRead[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceLicenseKeyRead
 */
export interface ListResourceLicenseKeyRead {
  /**
   * items
   */
  items: LicenseKeyRead[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceMember
 */
export interface ListResourceMember {
  /**
   * items
   */
  items: Member[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceMeter
 */
export interface ListResourceMeter {
  /**
   * items
   */
  items: Meter[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceOrder
 */
export interface ListResourceOrder {
  /**
   * items
   */
  items: Order[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceOrganization
 */
export interface ListResourceOrganization {
  /**
   * items
   */
  items: Organization[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceOrganizationDomain
 */
export interface ListResourceOrganizationDomain {
  /**
   * items
   */
  items: OrganizationDomain[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourcePayment
 */
export interface ListResourcePayment {
  /**
   * items
   */
  items: Payment[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourcePaymentMethod
 */
export interface ListResourcePaymentMethod {
  /**
   * items
   */
  items: PaymentMethod[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourcePlatformWebhookEndpoint
 */
export interface ListResourcePlatformWebhookEndpoint {
  /**
   * items
   */
  items: PlatformWebhookEndpoint[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceProduct
 */
export interface ListResourceProduct {
  /**
   * items
   */
  items: Product[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceRefund
 */
export interface ListResourceRefund {
  /**
   * items
   */
  items: Refund[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceSubscription
 */
export interface ListResourceSubscription {
  /**
   * items
   */
  items: Subscription[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceWebhookDelivery
 */
export interface ListResourceWebhookDelivery {
  /**
   * items
   */
  items: WebhookDelivery[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceWebhookEndpoint
 */
export interface ListResourceWebhookEndpoint {
  /**
   * items
   */
  items: WebhookEndpoint[];
  /**
   * pagination
   */
  pagination: Pagination;
}

/**
 * ListResourceWithCursorPaginationEvent
 */
export interface ListResourceWithCursorPaginationEvent {
  /**
   * items
   */
  items: Event[];
  /**
   * pagination
   */
  pagination: CursorPagination;
}

/**
 * ManualRetryLimitExceeded
 */
export interface ManualRetryLimitExceeded {
  /**
   * error
   */
  error: "ManualRetryLimitExceeded";
  /**
   * detail
   */
  detail: string;
}

/**
 * A member of a customer.
 */
export interface Member {
  /**
   * The ID of the member.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the customer this member belongs to.
   */
  customer_id: string;
  /**
   * The email address of the member.
   */
  email: string;
  /**
   * The name of the member.
   */
  name: string | null;
  /**
   * The ID of the member in your system. This must be unique within the customer.
   */
  external_id: string | null;
  /**
   * The role of the member within the customer.
   */
  role: MemberRole;
}

/**
 * Schema for creating a new member nested under a customer.

The customer is taken from the URL path, so it's not part of the body.
 */
export interface MemberCreateFromCustomer {
  /**
   * The email address of the member.
   */
  email: string;
  /**
   * name
   */
  name?: string | null;
  /**
   * The ID of the member in your system. This must be unique within the customer.
   */
  external_id?: string | null;
  /**
   * The role of the member within the customer. To assign or transfer ownership, use the member update endpoint.
   */
  role?: Role;
}

/**
 * Schema for creating an owner member during customer creation.
 */
export interface MemberOwnerCreate {
  /**
   * The email address of the member.
   */
  email: string;
  /**
   * name
   */
  name?: string | null;
  /**
   * The ID of the member in your system. This must be unique within the customer.
   */
  external_id?: string | null;
}

/**
 * Schema for updating a member.
 */
export interface MemberUpdate {
  /**
   * The name of the member.
   */
  name?: string;
  /**
   * email
   */
  email?: string;
  /**
   * The role of the member within the customer.
   */
  role?: MemberRole;
}

/**
 * MetadataOutputType
 */
export type MetadataOutputType = Record<string, string | number | boolean>;

/**
 * Meter
 */
export interface Meter {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The name of the meter. Will be shown on customer's invoices and usage.
   */
  name: string;
  /**
   * The unit of the meter.
   */
  unit: MeterUnit;
  /**
   * The label for the custom unit.
   */
  custom_label?: string | null;
  /**
   * The multiplier to convert from base unit to display scale.
   */
  custom_multiplier?: number | null;
  /**
   * The filter to apply on events that'll be used to calculate the meter.
   */
  filter: Filter;
  /**
   * The aggregation to apply on the filtered events to calculate the meter.
   */
  aggregation: CountAggregation | PropertyAggregation | UniqueAggregation;
  /**
   * The ID of the organization owning the meter.
   */
  organization_id: string;
  /**
   * Whether the meter is archived and the time it was archived.
   */
  archived_at?: string | null;
  /**
   * ID of the catalog that introduced this version of the meter. None for meters not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the meter.
   */
  is_current: boolean;
}

/**
 * MeterCreate
 */
export interface MeterCreate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The name of the meter. Will be shown on customer's invoices and usage.
   */
  name: string;
  /**
   * The unit of the meter.
   */
  unit?: MeterUnit;
  /**
   * The label for the custom unit, e.g. 'request'. Required when unit is 'custom'.
   */
  custom_label?: string | null;
  /**
   * The multiplier to convert from the base unit to display scale, e.g. 1000 to display per 1000 units. Defaults to 1 when not provided.
   */
  custom_multiplier?: number | null;
  /**
   * The filter to apply on events that'll be used to calculate the meter.
   */
  filter: Filter;
  /**
   * The aggregation to apply on the filtered events to calculate the meter.
   */
  aggregation: CountAggregation | PropertyAggregation | UniqueAggregation;
  /**
   * The ID of the organization owning the meter. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
}

/**
 * An event created by Polar when credits are added to a customer meter.
 */
export interface MeterCreditEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "meter.credited";
  /**
   * metadata
   */
  metadata: MeterCreditedMetadata;
}

/**
 * MeterCreditedMetadata
 */
export interface MeterCreditedMetadata {
  /**
   * meter_id
   */
  meter_id: string;
  /**
   * units
   */
  units: number;
  /**
   * rollover
   */
  rollover: boolean;
  /**
   * reason
   */
  reason?: "benefit" | "manual" | "meter_version_change" | "overdraft";
  /**
   * from_meter_id
   */
  from_meter_id?: string;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * catalog_migration_id
   */
  catalog_migration_id?: string;
}

/**
 * MeterQuantities
 */
export interface MeterQuantities {
  /**
   * quantities
   */
  quantities: MeterQuantity[];
  /**
   * The total quantity for the period.
   */
  total: number;
}

/**
 * MeterQuantity
 */
export interface MeterQuantity {
  /**
   * The timestamp for the current period.
   */
  timestamp: string;
  /**
   * The quantity for the current period.
   */
  quantity: number;
}

/**
 * An event created by Polar when a customer meter is reset.
 */
export interface MeterResetEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "meter.reset";
  /**
   * metadata
   */
  metadata: MeterResetMetadata;
}

/**
 * MeterResetMetadata
 */
export interface MeterResetMetadata {
  /**
   * meter_id
   */
  meter_id: string;
  /**
   * to_meter_id
   */
  to_meter_id?: string;
}

/**
 * MeterUpdate
 */
export interface MeterUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string | null;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The name of the meter. Will be shown on customer's invoices and usage.
   */
  name?: string;
  /**
   * The unit of the meter.
   */
  unit?: MeterUnit;
  /**
   * The label for the custom unit. Required when unit is 'custom'.
   */
  custom_label?: string | null;
  /**
   * The multiplier to convert from base unit to display scale. Required when unit is 'custom'.
   */
  custom_multiplier?: number | null;
  /**
   * The filter to apply on events that'll be used to calculate the meter.
   */
  filter?: Filter;
  /**
   * The aggregation to apply on the filtered events to calculate the meter.
   */
  aggregation?: CountAggregation | PropertyAggregation | UniqueAggregation;
  /**
   * Whether the meter is archived. Archived meters are no longer used for billing.
   */
  is_archived?: boolean;
}

/**
 * Information about a metric.
 */
export interface Metric {
  /**
   * Unique identifier for the metric.
   */
  slug: string;
  /**
   * Human-readable name for the metric.
   */
  display_name: string;
  /**
   * Type of the metric, useful to know the unit or format of the value.
   */
  type: MetricType;
}

/**
 * MetricPeriod
 */
export interface MetricPeriod {
  /**
   * Timestamp of this period data.
   */
  timestamp: string;
  /**
   * active_subscriptions
   */
  active_subscriptions?: number | null;
  /**
   * committed_subscriptions
   */
  committed_subscriptions?: number | null;
  /**
   * monthly_recurring_revenue
   */
  monthly_recurring_revenue?: number | null;
  /**
   * trial_monthly_recurring_revenue
   */
  trial_monthly_recurring_revenue?: number | null;
  /**
   * committed_monthly_recurring_revenue
   */
  committed_monthly_recurring_revenue?: number | null;
  /**
   * trial_committed_monthly_recurring_revenue
   */
  trial_committed_monthly_recurring_revenue?: number | null;
  /**
   * average_revenue_per_user
   */
  average_revenue_per_user?: number | null;
  /**
   * checkouts
   */
  checkouts?: number | null;
  /**
   * succeeded_checkouts
   */
  succeeded_checkouts?: number | null;
  /**
   * churned_subscriptions
   */
  churned_subscriptions?: number | null;
  /**
   * churn_rate
   */
  churn_rate?: number | null;
  /**
   * seats_total
   */
  seats_total?: number | null;
  /**
   * seats_claimed
   */
  seats_claimed?: number | null;
  /**
   * seats_pending
   */
  seats_pending?: number | null;
  /**
   * seat_customers
   */
  seat_customers?: number | null;
  /**
   * new_seat_customers
   */
  new_seat_customers?: number | null;
  /**
   * churned_seat_customers
   */
  churned_seat_customers?: number | null;
  /**
   * orders
   */
  orders?: number | null;
  /**
   * revenue
   */
  revenue?: number | null;
  /**
   * net_revenue
   */
  net_revenue?: number | null;
  /**
   * cumulative_revenue
   */
  cumulative_revenue?: number | null;
  /**
   * net_cumulative_revenue
   */
  net_cumulative_revenue?: number | null;
  /**
   * costs
   */
  costs?: number | null;
  /**
   * cumulative_costs
   */
  cumulative_costs?: number | null;
  /**
   * average_order_value
   */
  average_order_value?: number | null;
  /**
   * net_average_order_value
   */
  net_average_order_value?: number | null;
  /**
   * cost_per_user
   */
  cost_per_user?: number | null;
  /**
   * active_user_by_event
   */
  active_user_by_event?: number | null;
  /**
   * one_time_products
   */
  one_time_products?: number | null;
  /**
   * one_time_products_revenue
   */
  one_time_products_revenue?: number | null;
  /**
   * one_time_products_net_revenue
   */
  one_time_products_net_revenue?: number | null;
  /**
   * new_subscriptions
   */
  new_subscriptions?: number | null;
  /**
   * new_subscriptions_revenue
   */
  new_subscriptions_revenue?: number | null;
  /**
   * new_subscriptions_net_revenue
   */
  new_subscriptions_net_revenue?: number | null;
  /**
   * renewed_subscriptions
   */
  renewed_subscriptions?: number | null;
  /**
   * renewed_subscriptions_revenue
   */
  renewed_subscriptions_revenue?: number | null;
  /**
   * renewed_subscriptions_net_revenue
   */
  renewed_subscriptions_net_revenue?: number | null;
  /**
   * canceled_subscriptions
   */
  canceled_subscriptions?: number | null;
  /**
   * canceled_subscriptions_customer_service
   */
  canceled_subscriptions_customer_service?: number | null;
  /**
   * canceled_subscriptions_low_quality
   */
  canceled_subscriptions_low_quality?: number | null;
  /**
   * canceled_subscriptions_missing_features
   */
  canceled_subscriptions_missing_features?: number | null;
  /**
   * canceled_subscriptions_switched_service
   */
  canceled_subscriptions_switched_service?: number | null;
  /**
   * canceled_subscriptions_too_complex
   */
  canceled_subscriptions_too_complex?: number | null;
  /**
   * canceled_subscriptions_too_expensive
   */
  canceled_subscriptions_too_expensive?: number | null;
  /**
   * canceled_subscriptions_unused
   */
  canceled_subscriptions_unused?: number | null;
  /**
   * canceled_subscriptions_other
   */
  canceled_subscriptions_other?: number | null;
  /**
   * annual_recurring_revenue
   */
  annual_recurring_revenue?: number | null;
  /**
   * committed_annual_recurring_revenue
   */
  committed_annual_recurring_revenue?: number | null;
  /**
   * checkouts_conversion
   */
  checkouts_conversion?: number | null;
  /**
   * ltv
   */
  ltv?: number | null;
  /**
   * gross_margin
   */
  gross_margin?: number | null;
  /**
   * gross_margin_percentage
   */
  gross_margin_percentage?: number | null;
  /**
   * cashflow
   */
  cashflow?: number | null;
  /**
   * average_seats_per_customer
   */
  average_seats_per_customer?: number | null;
  /**
   * seat_utilization_rate
   */
  seat_utilization_rate?: number | null;
}

/**
 * Metrics
 */
export interface Metrics {
  /**
   * active_subscriptions
   */
  active_subscriptions?: Metric | null;
  /**
   * committed_subscriptions
   */
  committed_subscriptions?: Metric | null;
  /**
   * monthly_recurring_revenue
   */
  monthly_recurring_revenue?: Metric | null;
  /**
   * trial_monthly_recurring_revenue
   */
  trial_monthly_recurring_revenue?: Metric | null;
  /**
   * committed_monthly_recurring_revenue
   */
  committed_monthly_recurring_revenue?: Metric | null;
  /**
   * trial_committed_monthly_recurring_revenue
   */
  trial_committed_monthly_recurring_revenue?: Metric | null;
  /**
   * average_revenue_per_user
   */
  average_revenue_per_user?: Metric | null;
  /**
   * checkouts
   */
  checkouts?: Metric | null;
  /**
   * succeeded_checkouts
   */
  succeeded_checkouts?: Metric | null;
  /**
   * churned_subscriptions
   */
  churned_subscriptions?: Metric | null;
  /**
   * churn_rate
   */
  churn_rate?: Metric | null;
  /**
   * seats_total
   */
  seats_total?: Metric | null;
  /**
   * seats_claimed
   */
  seats_claimed?: Metric | null;
  /**
   * seats_pending
   */
  seats_pending?: Metric | null;
  /**
   * seat_customers
   */
  seat_customers?: Metric | null;
  /**
   * new_seat_customers
   */
  new_seat_customers?: Metric | null;
  /**
   * churned_seat_customers
   */
  churned_seat_customers?: Metric | null;
  /**
   * orders
   */
  orders?: Metric | null;
  /**
   * revenue
   */
  revenue?: Metric | null;
  /**
   * net_revenue
   */
  net_revenue?: Metric | null;
  /**
   * cumulative_revenue
   */
  cumulative_revenue?: Metric | null;
  /**
   * net_cumulative_revenue
   */
  net_cumulative_revenue?: Metric | null;
  /**
   * costs
   */
  costs?: Metric | null;
  /**
   * cumulative_costs
   */
  cumulative_costs?: Metric | null;
  /**
   * average_order_value
   */
  average_order_value?: Metric | null;
  /**
   * net_average_order_value
   */
  net_average_order_value?: Metric | null;
  /**
   * cost_per_user
   */
  cost_per_user?: Metric | null;
  /**
   * active_user_by_event
   */
  active_user_by_event?: Metric | null;
  /**
   * one_time_products
   */
  one_time_products?: Metric | null;
  /**
   * one_time_products_revenue
   */
  one_time_products_revenue?: Metric | null;
  /**
   * one_time_products_net_revenue
   */
  one_time_products_net_revenue?: Metric | null;
  /**
   * new_subscriptions
   */
  new_subscriptions?: Metric | null;
  /**
   * new_subscriptions_revenue
   */
  new_subscriptions_revenue?: Metric | null;
  /**
   * new_subscriptions_net_revenue
   */
  new_subscriptions_net_revenue?: Metric | null;
  /**
   * renewed_subscriptions
   */
  renewed_subscriptions?: Metric | null;
  /**
   * renewed_subscriptions_revenue
   */
  renewed_subscriptions_revenue?: Metric | null;
  /**
   * renewed_subscriptions_net_revenue
   */
  renewed_subscriptions_net_revenue?: Metric | null;
  /**
   * canceled_subscriptions
   */
  canceled_subscriptions?: Metric | null;
  /**
   * canceled_subscriptions_customer_service
   */
  canceled_subscriptions_customer_service?: Metric | null;
  /**
   * canceled_subscriptions_low_quality
   */
  canceled_subscriptions_low_quality?: Metric | null;
  /**
   * canceled_subscriptions_missing_features
   */
  canceled_subscriptions_missing_features?: Metric | null;
  /**
   * canceled_subscriptions_switched_service
   */
  canceled_subscriptions_switched_service?: Metric | null;
  /**
   * canceled_subscriptions_too_complex
   */
  canceled_subscriptions_too_complex?: Metric | null;
  /**
   * canceled_subscriptions_too_expensive
   */
  canceled_subscriptions_too_expensive?: Metric | null;
  /**
   * canceled_subscriptions_unused
   */
  canceled_subscriptions_unused?: Metric | null;
  /**
   * canceled_subscriptions_other
   */
  canceled_subscriptions_other?: Metric | null;
  /**
   * annual_recurring_revenue
   */
  annual_recurring_revenue?: Metric | null;
  /**
   * committed_annual_recurring_revenue
   */
  committed_annual_recurring_revenue?: Metric | null;
  /**
   * checkouts_conversion
   */
  checkouts_conversion?: Metric | null;
  /**
   * ltv
   */
  ltv?: Metric | null;
  /**
   * gross_margin
   */
  gross_margin?: Metric | null;
  /**
   * gross_margin_percentage
   */
  gross_margin_percentage?: Metric | null;
  /**
   * cashflow
   */
  cashflow?: Metric | null;
  /**
   * average_seats_per_customer
   */
  average_seats_per_customer?: Metric | null;
  /**
   * seat_utilization_rate
   */
  seat_utilization_rate?: Metric | null;
}

/**
 * Date interval limit to get metrics for a given interval.
 */
export interface MetricsIntervalLimit {
  /**
   * Minimum number of days for this interval.
   */
  min_days: number;
  /**
   * Maximum number of days for this interval.
   */
  max_days: number;
}

/**
 * Date interval limits to get metrics for each interval.
 */
export interface MetricsIntervalsLimits {
  /**
   * Limits for the hour interval.
   */
  hour: MetricsIntervalLimit;
  /**
   * Limits for the day interval.
   */
  day: MetricsIntervalLimit;
  /**
   * Limits for the week interval.
   */
  week: MetricsIntervalLimit;
  /**
   * Limits for the month interval.
   */
  month: MetricsIntervalLimit;
  /**
   * Limits for the year interval.
   */
  year: MetricsIntervalLimit;
}

/**
 * Date limits to get metrics.
 */
export interface MetricsLimits {
  /**
   * Minimum date to get metrics.
   */
  min_date: string;
  /**
   * Limits for each interval.
   */
  intervals: MetricsIntervalsLimits;
}

/**
 * Metrics response schema.
 */
export interface MetricsResponse {
  /**
   * List of data for each timestamp.
   */
  periods: MetricPeriod[];
  /**
   * Totals for the whole selected period.
   */
  totals: MetricsTotals;
  /**
   * Information about the returned metrics.
   */
  metrics: Metrics;
}

/**
 * MetricsTotals
 */
export interface MetricsTotals {
  /**
   * active_subscriptions
   */
  active_subscriptions?: number | null;
  /**
   * committed_subscriptions
   */
  committed_subscriptions?: number | null;
  /**
   * monthly_recurring_revenue
   */
  monthly_recurring_revenue?: number | null;
  /**
   * trial_monthly_recurring_revenue
   */
  trial_monthly_recurring_revenue?: number | null;
  /**
   * committed_monthly_recurring_revenue
   */
  committed_monthly_recurring_revenue?: number | null;
  /**
   * trial_committed_monthly_recurring_revenue
   */
  trial_committed_monthly_recurring_revenue?: number | null;
  /**
   * average_revenue_per_user
   */
  average_revenue_per_user?: number | null;
  /**
   * checkouts
   */
  checkouts?: number | null;
  /**
   * succeeded_checkouts
   */
  succeeded_checkouts?: number | null;
  /**
   * churned_subscriptions
   */
  churned_subscriptions?: number | null;
  /**
   * churn_rate
   */
  churn_rate?: number | null;
  /**
   * seats_total
   */
  seats_total?: number | null;
  /**
   * seats_claimed
   */
  seats_claimed?: number | null;
  /**
   * seats_pending
   */
  seats_pending?: number | null;
  /**
   * seat_customers
   */
  seat_customers?: number | null;
  /**
   * new_seat_customers
   */
  new_seat_customers?: number | null;
  /**
   * churned_seat_customers
   */
  churned_seat_customers?: number | null;
  /**
   * orders
   */
  orders?: number | null;
  /**
   * revenue
   */
  revenue?: number | null;
  /**
   * net_revenue
   */
  net_revenue?: number | null;
  /**
   * cumulative_revenue
   */
  cumulative_revenue?: number | null;
  /**
   * net_cumulative_revenue
   */
  net_cumulative_revenue?: number | null;
  /**
   * costs
   */
  costs?: number | null;
  /**
   * cumulative_costs
   */
  cumulative_costs?: number | null;
  /**
   * average_order_value
   */
  average_order_value?: number | null;
  /**
   * net_average_order_value
   */
  net_average_order_value?: number | null;
  /**
   * cost_per_user
   */
  cost_per_user?: number | null;
  /**
   * active_user_by_event
   */
  active_user_by_event?: number | null;
  /**
   * one_time_products
   */
  one_time_products?: number | null;
  /**
   * one_time_products_revenue
   */
  one_time_products_revenue?: number | null;
  /**
   * one_time_products_net_revenue
   */
  one_time_products_net_revenue?: number | null;
  /**
   * new_subscriptions
   */
  new_subscriptions?: number | null;
  /**
   * new_subscriptions_revenue
   */
  new_subscriptions_revenue?: number | null;
  /**
   * new_subscriptions_net_revenue
   */
  new_subscriptions_net_revenue?: number | null;
  /**
   * renewed_subscriptions
   */
  renewed_subscriptions?: number | null;
  /**
   * renewed_subscriptions_revenue
   */
  renewed_subscriptions_revenue?: number | null;
  /**
   * renewed_subscriptions_net_revenue
   */
  renewed_subscriptions_net_revenue?: number | null;
  /**
   * canceled_subscriptions
   */
  canceled_subscriptions?: number | null;
  /**
   * canceled_subscriptions_customer_service
   */
  canceled_subscriptions_customer_service?: number | null;
  /**
   * canceled_subscriptions_low_quality
   */
  canceled_subscriptions_low_quality?: number | null;
  /**
   * canceled_subscriptions_missing_features
   */
  canceled_subscriptions_missing_features?: number | null;
  /**
   * canceled_subscriptions_switched_service
   */
  canceled_subscriptions_switched_service?: number | null;
  /**
   * canceled_subscriptions_too_complex
   */
  canceled_subscriptions_too_complex?: number | null;
  /**
   * canceled_subscriptions_too_expensive
   */
  canceled_subscriptions_too_expensive?: number | null;
  /**
   * canceled_subscriptions_unused
   */
  canceled_subscriptions_unused?: number | null;
  /**
   * canceled_subscriptions_other
   */
  canceled_subscriptions_other?: number | null;
  /**
   * annual_recurring_revenue
   */
  annual_recurring_revenue?: number | null;
  /**
   * committed_annual_recurring_revenue
   */
  committed_annual_recurring_revenue?: number | null;
  /**
   * checkouts_conversion
   */
  checkouts_conversion?: number | null;
  /**
   * ltv
   */
  ltv?: number | null;
  /**
   * gross_margin
   */
  gross_margin?: number | null;
  /**
   * gross_margin_percentage
   */
  gross_margin_percentage?: number | null;
  /**
   * cashflow
   */
  cashflow?: number | null;
  /**
   * average_seats_per_customer
   */
  average_seats_per_customer?: number | null;
  /**
   * seat_utilization_rate
   */
  seat_utilization_rate?: number | null;
}

/**
 * MissingInvoiceBillingDetails
 */
export interface MissingInvoiceBillingDetails {
  /**
   * error
   */
  error: "MissingInvoiceBillingDetails";
  /**
   * detail
   */
  detail: string;
}

/**
 * NotOpenCheckout
 */
export interface NotOpenCheckout {
  /**
   * error
   */
  error: "NotOpenCheckout";
  /**
   * detail
   */
  detail: string;
}

/**
 * NotPermitted
 */
export interface NotPermitted {
  /**
   * error
   */
  error: "NotPermitted";
  /**
   * detail
   */
  detail: string;
}

/**
 * OAuth2ClientConfiguration
 */
export interface OAuth2ClientConfiguration {
  /**
   * redirect_uris
   */
  redirect_uris: string[];
  /**
   * token_endpoint_auth_method
   */
  token_endpoint_auth_method?: TokenEndpointAuthMethod;
  /**
   * grant_types
   */
  grant_types?: ("authorization_code" | "refresh_token")[];
  /**
   * response_types
   */
  response_types?: "code"[];
  /**
   * Signing algorithm for ID tokens. Defaults to RS256.
   */
  id_token_signed_response_alg?: IdTokenSignedResponseAlg;
  /**
   * scope
   */
  scope?: string;
  /**
   * client_name
   */
  client_name: string;
  /**
   * client_uri
   */
  client_uri?: string | null;
  /**
   * logo_uri
   */
  logo_uri?: string | null;
  /**
   * tos_uri
   */
  tos_uri?: string | null;
  /**
   * policy_uri
   */
  policy_uri?: string | null;
  /**
   * default_sub_type
   */
  default_sub_type?: SubType;
}

/**
 * OAuth2ClientConfigurationUpdate
 */
export interface OAuth2ClientConfigurationUpdate {
  /**
   * redirect_uris
   */
  redirect_uris: string[];
  /**
   * token_endpoint_auth_method
   */
  token_endpoint_auth_method?: TokenEndpointAuthMethod;
  /**
   * grant_types
   */
  grant_types?: ("authorization_code" | "refresh_token")[];
  /**
   * response_types
   */
  response_types?: "code"[];
  /**
   * Signing algorithm for ID tokens. Defaults to RS256.
   */
  id_token_signed_response_alg?: IdTokenSignedResponseAlg;
  /**
   * scope
   */
  scope?: string;
  /**
   * client_name
   */
  client_name: string;
  /**
   * client_uri
   */
  client_uri?: string | null;
  /**
   * logo_uri
   */
  logo_uri?: string | null;
  /**
   * tos_uri
   */
  tos_uri?: string | null;
  /**
   * policy_uri
   */
  policy_uri?: string | null;
  /**
   * default_sub_type
   */
  default_sub_type?: SubType;
  /**
   * client_id
   */
  client_id: string;
}

/**
 * OAuth2ClientPublic
 */
export interface OAuth2ClientPublic {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * client_id
   */
  client_id: string;
  /**
   * client_name
   */
  client_name: string | null;
  /**
   * client_uri
   */
  client_uri: string | null;
  /**
   * logo_uri
   */
  logo_uri: string | null;
  /**
   * tos_uri
   */
  tos_uri: string | null;
  /**
   * policy_uri
   */
  policy_uri: string | null;
}

/**
 * OffSessionChargesNotEnabled
 */
export interface OffSessionChargesNotEnabled {
  /**
   * error
   */
  error: "OffSessionChargesNotEnabled";
  /**
   * detail
   */
  detail: string;
}

/**
 * Order
 */
export interface Order {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * status
   */
  status: OrderStatus;
  /**
   * Whether the order has been paid for.
   */
  paid: boolean;
  /**
   * Amount in cents, before discounts and taxes.
   */
  subtotal_amount: number;
  /**
   * Discount amount in cents.
   */
  discount_amount: number;
  /**
   * Amount in cents, after discounts but before taxes.
   */
  net_amount: number;
  /**
   * Sales tax amount in cents.
   */
  tax_amount: number;
  /**
   * Tax behavior of the order. `inclusive` means the price includes tax, `exclusive` means tax is added on top. `null` if tax was not calculated.
   */
  tax_behavior: TaxBehavior | null;
  /**
   * Amount in cents, after discounts and taxes.
   */
  total_amount: number;
  /**
   * Customer's balance amount applied to this invoice. Can increase the total amount paid, if the customer has a negative balance,  or decrease it, if the customer has a positive balance.Amount in cents.
   */
  applied_balance_amount: number;
  /**
   * Amount in cents that is due for this order.
   */
  due_amount: number;
  /**
   * Amount refunded in cents.
   */
  refunded_amount: number;
  /**
   * Sales tax refunded in cents.
   */
  refunded_tax_amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * billing_reason
   */
  billing_reason: OrderBillingReason;
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * The invoice number associated with this order. `null` while the order is in `draft` status; assigned at finalize.
   */
  invoice_number: string | null;
  /**
   * Whether an invoice has been generated for this order.
   */
  is_invoice_generated: boolean;
  /**
   * The receipt number for this order. Set once the order is paid for organizations with receipts enabled. When set, a downloadable receipt PDF can be obtained via the receipt endpoint.
   */
  receipt_number: string | null;
  /**
   * Number of seats purchased (for seat-based one-time orders).
   */
  seats?: number | null;
  /**
   * Number of units purchased (for unit-based pricing).
   */
  units: number | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * product_id
   */
  product_id: string | null;
  /**
   * discount_id
   */
  discount_id: string | null;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * When the next automatic payment retry is scheduled. `null` if the order is not in dunning or all retries have been exhausted.
   */
  next_payment_attempt_at?: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * Platform fee amount in cents.
   */
  platform_fee_amount: number;
  /**
   * Currency of the platform fee.
   */
  platform_fee_currency: string | null;
  /**
   * customer
   */
  customer: OrderCustomer;
  /**
   * product
   */
  product: OrderProduct | null;
  /**
   * discount
   */
  discount:
    | (
        | DiscountFixedOnceForeverDurationBase
        | DiscountFixedRepeatDurationBase
        | DiscountPercentageOnceForeverDurationBase
        | DiscountPercentageRepeatDurationBase
      )
    | null;
  /**
   * subscription
   */
  subscription: OrderSubscription | null;
  /**
   * Line items composing the order.
   */
  items: OrderItemSchema[];
  /**
   * A summary description of the order.
   */
  description: string;
  /**
   * Amount in cents that can still be refunded (net, before taxes). Accounts for any applied customer balance and previous refunds.
   */
  refundable_amount: number;
  /**
   * Sales tax in cents that would be refunded if the full refundable amount is refunded.
   */
  refundable_tax_amount: number;
}

/**
 * Schema to create a draft order for an off-session charge.
 */
export interface OrderCreate<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the organization the order belongs to. **Required unless you use an organization token.** The customer and product must belong to this organization.
   */
  organization_id?: string | null;
  /**
   * The currency to charge in (ISO 4217, lowercase, e.g. `usd`). Defaults to the organization's default currency; specify it to force a different one, or when the product isn't priced in the organization's default currency.
   */
  currency?: string | null;
  /**
   * A custom amount to charge, in the smallest currency unit. Overrides the product's price; defaults to the product's configured price (0 for free products). A positive amount must be at least the currency's minimum. Can't be combined with `units`.
   */
  amount?: number | null;
  /**
   * The number of units to charge for. Required when the product has unit-based pricing, and rejected otherwise. The amount comes from the price's tiers. Can't be combined with `amount`.
   */
  units?: number | null;
  /**
   * A custom description for the order's line item, shown on the invoice and receipt (e.g. `5,000 tokens`). Defaults to the product name.
   */
  description?: string | null;
  /**
   * The ID of the customer the order is for. Must belong to the order's organization.
   */
  customer_id: string;
  /**
   * The ID of the one-time product to charge for. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.
   */
  product_id: string;
}

/**
 * Schema to create a draft order for an off-session charge,
referencing the customer and product by their external IDs.
 */
export interface OrderCreateExternal<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the organization the order belongs to. **Required unless you use an organization token.** The customer and product must belong to this organization.
   */
  organization_id?: string | null;
  /**
   * The currency to charge in (ISO 4217, lowercase, e.g. `usd`). Defaults to the organization's default currency; specify it to force a different one, or when the product isn't priced in the organization's default currency.
   */
  currency?: string | null;
  /**
   * A custom amount to charge, in the smallest currency unit. Overrides the product's price; defaults to the product's configured price (0 for free products). A positive amount must be at least the currency's minimum. Can't be combined with `units`.
   */
  amount?: number | null;
  /**
   * The number of units to charge for. Required when the product has unit-based pricing, and rejected otherwise. The amount comes from the price's tiers. Can't be combined with `amount`.
   */
  units?: number | null;
  /**
   * A custom description for the order's line item, shown on the invoice and receipt (e.g. `5,000 tokens`). Defaults to the product name.
   */
  description?: string | null;
  /**
   * The ID of the customer in your system the order is for. Must belong to the order's organization.
   */
  external_customer_id: string;
  /**
   * The ID of the one-time product in your system to charge for. Resolves to the current version of the product. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.
   */
  external_product_id: CatalogReference<R, "products">;
}

/**
 * Schema to create a draft order for an off-session charge,
referencing the customer by its external ID.
 */
export interface OrderCreateExternalCustomer<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the organization the order belongs to. **Required unless you use an organization token.** The customer and product must belong to this organization.
   */
  organization_id?: string | null;
  /**
   * The currency to charge in (ISO 4217, lowercase, e.g. `usd`). Defaults to the organization's default currency; specify it to force a different one, or when the product isn't priced in the organization's default currency.
   */
  currency?: string | null;
  /**
   * A custom amount to charge, in the smallest currency unit. Overrides the product's price; defaults to the product's configured price (0 for free products). A positive amount must be at least the currency's minimum. Can't be combined with `units`.
   */
  amount?: number | null;
  /**
   * The number of units to charge for. Required when the product has unit-based pricing, and rejected otherwise. The amount comes from the price's tiers. Can't be combined with `amount`.
   */
  units?: number | null;
  /**
   * A custom description for the order's line item, shown on the invoice and receipt (e.g. `5,000 tokens`). Defaults to the product name.
   */
  description?: string | null;
  /**
   * The ID of the customer in your system the order is for. Must belong to the order's organization.
   */
  external_customer_id: string;
  /**
   * The ID of the one-time product to charge for. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.
   */
  product_id: string;
}

/**
 * Schema to create a draft order for an off-session charge,
referencing the product by its external ID.
 */
export interface OrderCreateExternalProduct<R extends References = NoConfig> {
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: CustomFieldData<R>;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the organization the order belongs to. **Required unless you use an organization token.** The customer and product must belong to this organization.
   */
  organization_id?: string | null;
  /**
   * The currency to charge in (ISO 4217, lowercase, e.g. `usd`). Defaults to the organization's default currency; specify it to force a different one, or when the product isn't priced in the organization's default currency.
   */
  currency?: string | null;
  /**
   * A custom amount to charge, in the smallest currency unit. Overrides the product's price; defaults to the product's configured price (0 for free products). A positive amount must be at least the currency's minimum. Can't be combined with `units`.
   */
  amount?: number | null;
  /**
   * The number of units to charge for. Required when the product has unit-based pricing, and rejected otherwise. The amount comes from the price's tiers. Can't be combined with `amount`.
   */
  units?: number | null;
  /**
   * A custom description for the order's line item, shown on the invoice and receipt (e.g. `5,000 tokens`). Defaults to the product name.
   */
  description?: string | null;
  /**
   * The ID of the customer the order is for. Must belong to the order's organization.
   */
  customer_id: string;
  /**
   * The ID of the one-time product in your system to charge for. Resolves to the current version of the product. Must belong to the order's organization. Only fixed-price, free and unit-based products are supported.
   */
  external_product_id: CatalogReference<R, "products">;
}

/**
 * OrderCustomer
 */
export interface OrderCustomer {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer: 'individual' for single users, 'team' for customers with multiple members.
   */
  type: CustomerType;
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * Schema to finalize a draft order and trigger an off-session charge.
 */
export interface OrderFinalize {
  /**
   * ID of the payment method to charge. Must belong to the order's customer. Falls back to the customer's default payment method when unset.
   */
  payment_method_id?: string | null;
}

/**
 * Order's invoice data.
 */
export interface OrderInvoice {
  /**
   * The URL to the invoice.
   */
  url: string;
}

/**
 * An order line item.
 */
export interface OrderItemSchema {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Description of the line item charge.
   */
  label: string;
  /**
   * Amount in cents, before discounts and taxes.
   */
  amount: number;
  /**
   * Sales tax amount in cents.
   */
  tax_amount: number;
  /**
   * Whether this charge is due to a proration.
   */
  proration: boolean;
  /**
   * Associated price ID, if any.
   */
  product_price_id: string | null;
  /**
   * Start of the period covered by this line item, if any.
   */
  start_timestamp: string | null;
  /**
   * End of the period covered by this line item, if any.
   */
  end_timestamp: string | null;
}

/**
 * OrderNotDraft
 */
export interface OrderNotDraft {
  /**
   * error
   */
  error: "OrderNotDraft";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrderNotEligibleForInvoice
 */
export interface OrderNotEligibleForInvoice {
  /**
   * error
   */
  error: "OrderNotEligibleForInvoice";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrderNotEligibleForRetry
 */
export interface OrderNotEligibleForRetry {
  /**
   * error
   */
  error: "OrderNotEligibleForRetry";
  /**
   * detail
   */
  detail: string;
}

/**
 * An event created by Polar when an order is paid.
 */
export interface OrderPaidEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "order.paid";
  /**
   * metadata
   */
  metadata: OrderPaidMetadata;
}

/**
 * OrderPaidMetadata
 */
export interface OrderPaidMetadata {
  /**
   * order_id
   */
  order_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * billing_type
   */
  billing_type?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * net_amount
   */
  net_amount?: number;
  /**
   * tax_amount
   */
  tax_amount?: number;
  /**
   * applied_balance_amount
   */
  applied_balance_amount?: number;
  /**
   * discount_amount
   */
  discount_amount?: number;
  /**
   * discount_id
   */
  discount_id?: string;
  /**
   * platform_fee
   */
  platform_fee?: number;
  /**
   * subscription_id
   */
  subscription_id?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * OrderProduct
 */
export interface OrderProduct {
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * ID of the catalog that introduced this version of the product. None for products not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the product.
   */
  is_current: boolean;
}

/**
 * Order's receipt data.
 */
export interface OrderReceipt {
  /**
   * The URL to the receipt PDF.
   */
  url: string;
}

/**
 * An event created by Polar when an order is refunded.
 */
export interface OrderRefundedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "order.refunded";
  /**
   * metadata
   */
  metadata: OrderRefundedMetadata;
}

/**
 * OrderRefundedMetadata
 */
export interface OrderRefundedMetadata {
  /**
   * order_id
   */
  order_id: string;
  /**
   * refunded_amount
   */
  refunded_amount: number;
  /**
   * currency
   */
  currency: string;
}

/**
 * OrderSubscription
 */
export interface OrderSubscription {
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The amount of the subscription.
   */
  amount: number;
  /**
   * The currency of the subscription.
   */
  currency: string;
  /**
   * The interval at which the subscription recurs.
   */
  recurring_interval: RecurringInterval;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on.
   */
  recurring_interval_count: number;
  /**
   * The status of the subscription.
   */
  status: SubscriptionStatus;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * The start timestamp of the current meter period, if the product has a meter cycle set. Metered credits are granted and overage is settled on this cadence.
   */
  current_meter_period_start: string | null;
  /**
   * The end timestamp of the current meter period, if the product has a meter cycle set. This is when credits next renew.
   */
  current_meter_period_end: string | null;
  /**
   * The start timestamp of the trial period, if any.
   */
  trial_start: string | null;
  /**
   * The end timestamp of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription was canceled. The subscription might still be active if `cancel_at_period_end` is `true`.
   */
  canceled_at: string | null;
  /**
   * The timestamp when the subscription started.
   */
  started_at: string;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
  /**
   * The timestamp when the subscription ended.
   */
  ended_at: string | null;
  /**
   * The timestamp when the subscription entered `past_due` status.
   */
  past_due_at?: string | null;
  /**
   * Whether the subscription will be paused at the end of the current period.
   */
  pause_at_period_end: boolean;
  /**
   * The timestamp when the subscription was paused.
   */
  paused_at: string | null;
  /**
   * The timestamp when a paused subscription is scheduled to automatically resume, if set.
   */
  resumes_at: string | null;
  /**
   * The ID of the subscribed customer.
   */
  customer_id: string;
  /**
   * The ID of the subscribed product.
   */
  product_id: string;
  /**
   * The ID of the applied discount, if any.
   */
  discount_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * The number of seats for seat-based subscriptions. None for non-seat subscriptions.
   */
  seats?: number | null;
  /**
   * The number of units for unit-based subscriptions. None for non-unit subscriptions.
   */
  units: number | null;
  /**
   * customer_cancellation_reason
   */
  customer_cancellation_reason: CustomerCancellationReason | null;
  /**
   * customer_cancellation_comment
   */
  customer_cancellation_comment: string | null;
}

/**
 * An event created by Polar when an order is unvoided.
 */
export interface OrderUnvoidedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "order.unvoided";
  /**
   * metadata
   */
  metadata: OrderUnvoidedMetadata;
}

/**
 * OrderUnvoidedMetadata
 */
export interface OrderUnvoidedMetadata {
  /**
   * order_id
   */
  order_id: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
}

/**
 * Schema to update an order.
 */
export interface OrderUpdate {
  /**
   * The name of the customer that should appear on the invoice.
   */
  billing_name?: string | null;
  /**
   * The address of the customer that should appear on the invoice. Address fields used for tax calculation can only be updated on draft orders.
   */
  billing_address?: AddressInput;
  /**
   * Tax ID for the billing address on a draft order. Set to null to remove it.
   */
  tax_id?: string | null;
  /**
   * Discount code to apply to the draft order. Set to null to remove it.
   */
  discount_code?: string | null;
}

/**
 * An event created by Polar when an order is voided.
 */
export interface OrderVoidedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "order.voided";
  /**
   * metadata
   */
  metadata: OrderVoidedMetadata;
}

/**
 * OrderVoidedMetadata
 */
export interface OrderVoidedMetadata {
  /**
   * order_id
   */
  order_id: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
}

/**
 * Organization
 */
export interface Organization {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Organization name for display, falling back to the slug and then the ID.
   */
  display_name: string;
  /**
   * Organization name shown in checkout, customer portal, emails etc.
   */
  name: string | null;
  /**
   * Organization slug used in checkout, the customer portal and card statements.
   */
  slug: string | null;
  /**
   * Avatar URL shown in checkout, customer portal, emails etc.
   */
  avatar_url: string | null;
  /**
   * Proration behavior applied when customer updates their subscription from the portal.
   */
  proration_behavior: SubscriptionProrationBehavior | "auto";
  /**
   * Whether customers can update their subscriptions from the customer portal.
   */
  allow_customer_updates: boolean;
  /**
   * Public support email.
   */
  email: string | null;
  /**
   * Official website of the organization.
   */
  website: string | null;
  /**
   * Current organization status
   */
  status: OrganizationStatus;
  /**
   * When the business details were submitted for review.
   */
  details_submitted_at: string | null;
  /**
   * When Polar requested that the organization review and resubmit its onboarding information, if applicable.
   */
  onboarding_resubmission_requested_at: string | null;
  /**
   * Whether members must access this organization through its SSO connection.
   */
  sso_enforced: boolean;
  /**
   * Default presentment currency. Used as fallback in checkout and customer portal, if the customer's local currency is not available.
   */
  default_presentment_currency: string;
  /**
   * Default tax behavior applied on products.
   */
  default_tax_behavior: TaxBehaviorOption;
  /**
   * Organization feature settings
   */
  feature_settings: OrganizationFeatureSettings | null;
  /**
   * Settings related to subscriptions management
   */
  subscription_settings: OrganizationSubscriptionSettingsOutput;
  /**
   * Settings related to customer emails
   */
  customer_email_settings: OrganizationCustomerEmailSettings;
  /**
   * Settings related to the customer portal
   */
  customer_portal_settings: OrganizationCustomerPortalSettings;
  /**
   * Settings related to disputes
   */
  dispute_settings: OrganizationDisputeSettings;
  /**
   * Two-letter country code (ISO 3166-1 alpha-2).
   */
  country?: CountryAlpha2 | null;
  /**
   * ID of the platform that manages the organization.
   */
  platform_id: string | null;
  /**
   * ID of the organization in its platform's system.
   */
  external_id: string | null;
  /**
   * ID of the transactions account.
   */
  account_id: string | null;
  /**
   * ID of the payout account.
   */
  payout_account_id: string | null;
  /**
   * Capabilities currently granted to the organization.
   */
  capabilities: OrganizationCapabilities;
}

/**
 * Schema to create a file to be used as an organization avatar.
 */
export interface OrganizationAvatarFileCreate {
  /**
   * organization_id
   */
  organization_id?: string | null;
  /**
   * name
   */
  name: string;
  /**
   * MIME type of the file. Only images are supported for this type of file.
   */
  mime_type: string;
  /**
   * Size of the file. A maximum of 1 MB is allowed for this type of file.
   */
  size: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
  /**
   * upload
   */
  upload: S3FileCreateMultipart;
  /**
   * service
   */
  service: "organization_avatar";
  /**
   * version
   */
  version?: string | null;
}

/**
 * File to be used as an organization avatar.
 */
export interface OrganizationAvatarFileRead {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * version
   */
  version: string | null;
  /**
   * service
   */
  service: "organization_avatar";
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * created_at
   */
  created_at: string;
  /**
   * size_readable
   */
  size_readable: string;
  /**
   * public_url
   */
  public_url: string;
}

/**
 * OrganizationCapabilities
 */
export interface OrganizationCapabilities {
  /**
   * Whether the organization can accept new checkout payments.
   */
  checkout_payments: boolean;
  /**
   * Whether the organization can process subscription renewals.
   */
  subscription_renewals: boolean;
  /**
   * Whether the organization can withdraw its balance.
   */
  payouts: boolean;
  /**
   * Whether the organization can issue refunds.
   */
  refunds: boolean;
  /**
   * Whether the organization can access the API.
   */
  api_access: boolean;
  /**
   * Whether the organization can access the dashboard.
   */
  dashboard_access: boolean;
}

/**
 * OrganizationCompanyLegalEntitySchema
 */
export interface OrganizationCompanyLegalEntitySchema {
  /**
   * type
   */
  type: "company";
  /**
   * registered_name
   */
  registered_name: string;
}

/**
 * OrganizationCreate
 */
export interface OrganizationCreate {
  /**
   * name
   */
  name: string;
  /**
   * Required, except for an organization created by a platform.
   */
  slug?: string | null;
  /**
   * ID of the organization in the platform's system. Only a platform can set it.
   */
  external_id?: string | null;
  /**
   * Prefix of customer invoice numbers. Defaults to the slug, or to the start of the organization ID. Only a platform can set it.
   */
  customer_invoice_prefix?: string;
  /**
   * avatar_url
   */
  avatar_url?: string | null;
  /**
   * legal_entity
   */
  legal_entity?:
    | (OrganizationIndividualLegalEntitySchema | OrganizationCompanyLegalEntitySchema)
    | null;
  /**
   * Public support email.
   */
  email?: string | null;
  /**
   * Official website of the organization.
   */
  website?: string | null;
  /**
   * Additional, private, business details Polar needs about active organizations for compliance (KYC).
   */
  details?: OrganizationDetailsInput | null;
  /**
   * Two-letter country code (ISO 3166-1 alpha-2).
   */
  country?: CountryAlpha2Input | null;
  /**
   * feature_settings
   */
  feature_settings?: OrganizationFeatureSettingsUpdate | null;
  /**
   * subscription_settings
   */
  subscription_settings?: OrganizationSubscriptionSettingsInput | null;
  /**
   * customer_email_settings
   */
  customer_email_settings?: OrganizationCustomerEmailSettings | null;
  /**
   * customer_portal_settings
   */
  customer_portal_settings?: OrganizationCustomerPortalSettings | null;
  /**
   * Default presentment currency for the organization
   */
  default_presentment_currency?: PresentmentCurrency;
  /**
   * Default tax behavior applied on products.
   */
  default_tax_behavior?: TaxBehaviorOption;
}

/**
 * OrganizationCustomerEmailSettings
 */
export interface OrganizationCustomerEmailSettings {
  /**
   * order_confirmation
   */
  order_confirmation: boolean;
  /**
   * payment_method_expiration_reminder
   */
  payment_method_expiration_reminder: boolean;
  /**
   * subscription_cancellation
   */
  subscription_cancellation: boolean;
  /**
   * subscription_confirmation
   */
  subscription_confirmation: boolean;
  /**
   * subscription_cycled
   */
  subscription_cycled: boolean;
  /**
   * subscription_cycled_after_trial
   */
  subscription_cycled_after_trial: boolean;
  /**
   * subscription_past_due
   */
  subscription_past_due: boolean;
  /**
   * subscription_paused
   */
  subscription_paused: boolean;
  /**
   * subscription_resumed
   */
  subscription_resumed: boolean;
  /**
   * subscription_renewal_reminder
   */
  subscription_renewal_reminder: boolean;
  /**
   * subscription_revoked
   */
  subscription_revoked: boolean;
  /**
   * subscription_trial_conversion_reminder
   */
  subscription_trial_conversion_reminder: boolean;
  /**
   * subscription_uncanceled
   */
  subscription_uncanceled: boolean;
  /**
   * subscription_updated
   */
  subscription_updated: boolean;
}

/**
 * OrganizationCustomerPortalSettings
 */
export interface OrganizationCustomerPortalSettings {
  /**
   * usage
   */
  usage: CustomerPortalUsageSettings;
  /**
   * subscription
   */
  subscription: CustomerPortalSubscriptionSettings;
  /**
   * customer
   */
  customer?: CustomerPortalCustomerSettings;
}

/**
 * OrganizationDetailsInput
 */
export interface OrganizationDetailsInput {
  /**
   * Description of digital products being sold.
   */
  product_description?: string | null;
  /**
   * Categories of products being sold.
   */
  selling_categories?: string[];
  /**
   * Pricing models used by the organization.
   */
  pricing_models?: string[];
  /**
   * Switching from another platform?
   */
  switching?: boolean;
  /**
   * Which platform the organization is migrating from.
   */
  switching_from?: ("paddle" | "lemon_squeezy" | "gumroad" | "stripe" | "other") | null;
}

/**
 * `auto_accept_below_amount` is in Polar's settlement currency (USD).
 */
export interface OrganizationDisputeSettings {
  /**
   * auto_accept_below_amount
   */
  auto_accept_below_amount: number | null;
}

/**
 * OrganizationDisputeSettingsUpdate
 */
export interface OrganizationDisputeSettingsUpdate {
  /**
   * Concede disputes below this amount, in USD cents, without asking the organization. A dispute charged in another currency converts at the rate its payment settled at. `null` turns it off. The disputed amount and the processor's dispute fee are still deducted.
   */
  auto_accept_below_amount?: number | null;
}

/**
 * OrganizationDomain
 */
export interface OrganizationDomain {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Domain name.
   */
  domain: string;
  /**
   * When Polar verified the domain. `null` while pending.
   */
  verified_at: string | null;
  /**
   * Name of the DNS TXT record that proves ownership.
   */
  verification_record_name: string;
  /**
   * Value of the DNS TXT record that proves ownership.
   */
  verification_record_value: string | null;
}

/**
 * OrganizationDomainAlreadyExists
 */
export interface OrganizationDomainAlreadyExists {
  /**
   * error
   */
  error: "OrganizationDomainAlreadyExists";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrganizationDomainCreate
 */
export interface OrganizationDomainCreate {
  /**
   * Domain name, without scheme or path.
   */
  domain: string;
}

/**
 * OrganizationDomainRequiredBySSO
 */
export interface OrganizationDomainRequiredBySSO {
  /**
   * error
   */
  error: "OrganizationDomainRequiredBySSO";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrganizationDomainVerificationFailed
 */
export interface OrganizationDomainVerificationFailed {
  /**
   * error
   */
  error: "OrganizationDomainVerificationFailed";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrganizationDomainVerifiedElsewhere
 */
export interface OrganizationDomainVerifiedElsewhere {
  /**
   * error
   */
  error: "OrganizationDomainVerifiedElsewhere";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrganizationEmbedHosts
 */
export interface OrganizationEmbedHosts {
  /**
   * Hosts allowed to embed this organization's checkout. An entry is a host and an optional port, without a scheme: HTTPS is always allowed, and HTTP too for local hosts — `localhost`, any `.localhost` or `.local` name, and loopback or private addresses. `*.example.com` matches any subdomain, but not `example.com` itself. An app origin such as `chrome-extension://abcdef` carries its scheme, having no host to match on.
   */
  hosts: string[];
}

/**
 * OrganizationEmbedHostsAdd
 */
export interface OrganizationEmbedHostsAdd {
  /**
   * Hosts allowed to embed this organization's checkout. An entry is a host and an optional port, without a scheme: HTTPS is always allowed, and HTTP too for local hosts — `localhost`, any `.localhost` or `.local` name, and loopback or private addresses. `*.example.com` matches any subdomain, but not `example.com` itself. An app origin such as `chrome-extension://abcdef` carries its scheme, having no host to match on.
   */
  hosts: string[];
}

/**
 * OrganizationFeatureSettings
 */
export interface OrganizationFeatureSettings {
  /**
   * If this organization has issue funding enabled
   */
  issue_funding_enabled?: boolean;
  /**
   * If this organization has checkout localization enabled
   */
  checkout_localization_enabled?: boolean;
  /**
   * Ordered list of metric slugs shown on the dashboard overview.
   */
  overview_metrics?: string[] | null;
  /**
   * If this organization has access to reset proration behavior.
   */
  reset_proration_behavior_enabled?: boolean;
  /**
   * If this organization can create and finalize draft orders via the API (off-session charges against a saved payment method).
   */
  off_session_charges_enabled?: boolean;
  /**
   * Enables the slack shared channel benefit
   */
  slack_benefit_enabled?: boolean;
  /**
   * If this organization has preview access to new features enabled
   */
  preview_access_enabled?: boolean;
  /**
   * If this organization has single sign-on configuration enabled
   */
  sso_enabled?: boolean;
  /**
   * If this organization can set a threshold below which Polar concedes disputes on its behalf.
   */
  dispute_auto_accept_enabled?: boolean;
  /**
   * If this organization can migrate its billing from another provider (e.g. Stripe) to Polar.
   */
  merchant_migration_enabled?: boolean;
  /**
   * If this organization can manage its configuration from a declarative config document.
   */
  config_as_code_enabled?: boolean;
  /**
   * If changes to this organization's products, benefits and meters create new versions, published as catalogs. Config as code implies it.
   */
  catalog_versioning_enabled?: boolean;
  /**
   * If this organization's metered usage is billed from the reducer instead of the legacy billing entries.
   */
  reducer_billing_enabled?: boolean;
  /**
   * If this organization can use unique aggregation meters with reducer billing.
   */
  reducer_unique_meters_enabled?: boolean;
}

/**
 * Feature settings that organizations can update themselves.

Other feature settings are managed by Polar staff: they're ignored if
provided and keep their current value.
 */
export interface OrganizationFeatureSettingsUpdate {
  /**
   * If this organization has checkout localization enabled
   */
  checkout_localization_enabled?: boolean;
  /**
   * Ordered list of metric slugs shown on the dashboard overview.
   */
  overview_metrics?: string[];
}

/**
 * OrganizationIndividualLegalEntitySchema
 */
export interface OrganizationIndividualLegalEntitySchema {
  /**
   * type
   */
  type: "individual";
}

/**
 * OrganizationNotReadyForPayments
 */
export interface OrganizationNotReadyForPayments {
  /**
   * error
   */
  error: "OrganizationNotReadyForPayments";
  /**
   * detail
   */
  detail: string;
}

/**
 * OrganizationSubscriptionSettingsInput
 */
export interface OrganizationSubscriptionSettingsInput {
  /**
   * allow_multiple_subscriptions
   */
  allow_multiple_subscriptions: boolean;
  /**
   * proration_behavior
   */
  proration_behavior: PublicSubscriptionProrationBehavior | "auto";
  /**
   * benefit_revocation_grace_period
   */
  benefit_revocation_grace_period: number;
  /**
   * trial_ended_reactivation_period
   */
  trial_ended_reactivation_period?: number;
  /**
   * prevent_trial_abuse
   */
  prevent_trial_abuse: boolean;
  /**
   * allow_customer_updates
   */
  allow_customer_updates: boolean;
}

/**
 * OrganizationSubscriptionSettingsOutput
 */
export interface OrganizationSubscriptionSettingsOutput {
  /**
   * allow_multiple_subscriptions
   */
  allow_multiple_subscriptions: boolean;
  /**
   * proration_behavior
   */
  proration_behavior: PublicSubscriptionProrationBehavior | "auto";
  /**
   * benefit_revocation_grace_period
   */
  benefit_revocation_grace_period: number;
  /**
   * trial_ended_reactivation_period
   */
  trial_ended_reactivation_period: number;
  /**
   * prevent_trial_abuse
   */
  prevent_trial_abuse: boolean;
  /**
   * allow_customer_updates
   */
  allow_customer_updates: boolean;
}

/**
 * OrganizationUpdate
 */
export interface OrganizationUpdate {
  /**
   * name
   */
  name?: string;
  /**
   * avatar_url
   */
  avatar_url?: string | null;
  /**
   * Public support email.
   */
  email?: string | null;
  /**
   * Official website of the organization.
   */
  website?: string | null;
  /**
   * Additional, private, business details Polar needs about active organizations for compliance (KYC).
   */
  details?: OrganizationDetailsInput;
  /**
   * Two-letter country code (ISO 3166-1 alpha-2).
   */
  country?: CountryAlpha2Input | null;
  /**
   * feature_settings
   */
  feature_settings?: OrganizationFeatureSettingsUpdate;
  /**
   * subscription_settings
   */
  subscription_settings?: OrganizationSubscriptionSettingsInput;
  /**
   * customer_email_settings
   */
  customer_email_settings?: OrganizationCustomerEmailSettings;
  /**
   * customer_portal_settings
   */
  customer_portal_settings?: OrganizationCustomerPortalSettings;
  /**
   * dispute_settings
   */
  dispute_settings?: OrganizationDisputeSettingsUpdate;
  /**
   * Default presentment currency for the organization
   */
  default_presentment_currency?: PresentmentCurrency;
  /**
   * Default tax behavior applied on products.
   */
  default_tax_behavior?: TaxBehaviorOption;
  /**
   * Whether members must access this organization through its SSO connection. Turning this on requires an active SSO session for this organization and at least one enabled SSO connection.
   */
  sso_enforced?: boolean;
}

/**
 * Pagination
 */
export interface Pagination {
  /**
   * total_count
   */
  total_count: number;
  /**
   * max_page
   */
  max_page: number;
}

/**
 * PauseResumeNotAllowed
 */
export interface PauseResumeNotAllowed {
  /**
   * error
   */
  error: "PauseResumeNotAllowed";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentActionRequired
 */
export interface PaymentActionRequired {
  /**
   * error
   */
  error: "PaymentActionRequired";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentAlreadyInProgress
 */
export interface PaymentAlreadyInProgress {
  /**
   * error
   */
  error: "PaymentAlreadyInProgress";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentError
 */
export interface PaymentError {
  /**
   * error
   */
  error: "PaymentError";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentFailed
 */
export interface PaymentFailed {
  /**
   * error
   */
  error: "PaymentFailed";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentMethodCard
 */
export interface PaymentMethodCard {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: "card";
  /**
   * method_metadata
   */
  method_metadata: PaymentMethodCardMetadata;
}

/**
 * PaymentMethodCardMetadata
 */
export interface PaymentMethodCardMetadata {
  /**
   * brand
   */
  brand: string;
  /**
   * last4
   */
  last4: string;
  /**
   * exp_month
   */
  exp_month: number;
  /**
   * exp_year
   */
  exp_year: number;
  /**
   * wallet
   */
  wallet?: string | null;
}

/**
 * PaymentMethodGeneric
 */
export interface PaymentMethodGeneric {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: string;
}

/**
 * PaymentMethodInUseByActiveSubscription
 */
export interface PaymentMethodInUseByActiveSubscription {
  /**
   * error
   */
  error: "PaymentMethodInUseByActiveSubscription";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentMethodKrCard
 */
export interface PaymentMethodKrCard {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * processor
   */
  processor: PaymentProcessor;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * type
   */
  type: "kr_card";
  /**
   * method_metadata
   */
  method_metadata: PaymentMethodKrCardMetadata;
}

/**
 * PaymentMethodKrCardMetadata
 */
export interface PaymentMethodKrCardMetadata {
  /**
   * brand
   */
  brand: string | null;
  /**
   * last4
   */
  last4: string | null;
}

/**
 * PaymentMethodRequired
 */
export interface PaymentMethodRequired {
  /**
   * error
   */
  error: "PaymentMethodRequired";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentMethodSetupFailed
 */
export interface PaymentMethodSetupFailed {
  /**
   * error
   */
  error: "PaymentMethodSetupFailed";
  /**
   * detail
   */
  detail: string;
}

/**
 * PaymentNotReady
 */
export interface PaymentNotReady {
  /**
   * error
   */
  error: "PaymentNotReady";
  /**
   * detail
   */
  detail: string;
}

/**
 * Pending update to be applied to a subscription at the beginning of the next period.
 */
export interface PendingSubscriptionUpdate {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The date and time when the subscription update will be applied.
   */
  applies_at: string;
  /**
   * ID of the new product to apply to the subscription. If `null`, the product won't be changed.
   */
  product_id: string | null;
  /**
   * Number of seats to apply to the subscription. If `null`, the number of seats won't be changed.
   */
  seats: number | null;
  /**
   * Number of units to apply to the subscription. If `null`, the number of units won't be changed.
   */
  units: number | null;
  /**
   * ID of the new discount to apply to the subscription. If `null`, the subscription keeps its current discount.
   */
  discount_id: string | null;
  /**
   * Whether the subscription's current discount will be removed.
   */
  discount_unset: boolean;
  /**
   * ID of the catalog migration that scheduled this update. `null` if the update wasn't scheduled by a catalog migration.
   */
  catalog_migration_id: string | null;
}

/**
 * PlatformWebhookEndpoint
 */
export interface PlatformWebhookEndpoint {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The platform that owns the endpoint.
   */
  platform_id: string;
  /**
   * The URL where the webhook events will be sent.
   */
  url: string;
  /**
   * The name of the endpoint.
   */
  name: string | null;
  /**
   * The API version used for event payloads.
   */
  api_version: string;
  /**
   * format
   */
  format: "raw";
  /**
   * The events that will trigger the webhook.
   */
  events: WebhookEventType[];
  /**
   * Whether the endpoint receives events.
   */
  enabled: boolean;
}

/**
 * PlatformWebhookEndpointCreate
 */
export interface PlatformWebhookEndpointCreate {
  /**
   * The URL where the webhook events will be sent.
   */
  url: string;
  /**
   * A name for the endpoint.
   */
  name?: string | null;
  /**
   * format
   */
  format?: "raw";
  /**
   * The events that will trigger the webhook.
   */
  events: WebhookEventType[];
}

/**
 * PlatformWebhookEndpointUpdate
 */
export interface PlatformWebhookEndpointUpdate {
  /**
   * The URL where the webhook events will be sent.
   */
  url?: string;
  /**
   * Set to null to clear the name.
   */
  name?: string | null;
  /**
   * The events that will trigger the webhook.
   */
  events?: WebhookEventType[];
  /**
   * Whether the endpoint receives events.
   */
  enabled?: boolean;
}

/**
 * PlatformWebhookEndpointWithSecret
 */
export interface PlatformWebhookEndpointWithSecret {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The platform that owns the endpoint.
   */
  platform_id: string;
  /**
   * The URL where the webhook events will be sent.
   */
  url: string;
  /**
   * The name of the endpoint.
   */
  name: string | null;
  /**
   * The API version used for event payloads.
   */
  api_version: string;
  /**
   * format
   */
  format: "raw";
  /**
   * The events that will trigger the webhook.
   */
  events: WebhookEventType[];
  /**
   * Whether the endpoint receives events.
   */
  enabled: boolean;
  /**
   * The secret used to sign the webhook events.
   */
  secret: string;
}

/**
 * Information about the authenticated portal user.
 */
export interface PortalAuthenticatedUser {
  /**
   * Type of authenticated user: 'customer' or 'member'
   */
  type: string;
  /**
   * User's name, if available.
   */
  name: string | null;
  /**
   * User's email address.
   */
  email: string;
  /**
   * Associated customer ID.
   */
  customer_id: string;
  /**
   * Member ID. Only set for members.
   */
  member_id?: string | null;
  /**
   * Member role (owner, billing_manager, member). Only set for members.
   */
  role?: string | null;
}

/**
 * A product.
 */
export interface Product {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count: number | null;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description: string | null;
  /**
   * The visibility of the product.
   */
  visibility: ProductVisibility;
  /**
   * The recurring interval of the product. If `None`, the product is a one-time purchase.
   */
  recurring_interval: RecurringInterval | null;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on. None for one-time products.
   */
  recurring_interval_count: number | null;
  /**
   * The meter cycle of the product, independent of the billing interval. If `None`, metered concerns follow the billing interval.
   */
  meter_interval: RecurringInterval | null;
  /**
   * Number of meter interval units. None when no meter cycle is set.
   */
  meter_interval_count: number | null;
  /**
   * Whether the product is a subscription.
   */
  is_recurring: boolean;
  /**
   * Whether the product is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the organization owning the product.
   */
  organization_id: string;
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details.
   */
  trial_payment_setup_required: boolean;
  /**
   * ID of the catalog that introduced this version of the product. None for products not managed by declarative config.
   */
  catalog_id: string | null;
  /**
   * Whether this is the current version of the product.
   */
  is_current: boolean;
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Whether the product can be permanently deleted. Products referenced by an order, subscription, trial or discount cannot be deleted.
   */
  is_deletable: boolean;
  /**
   * List of prices for this product.
   */
  prices: ProductPrice[];
  /**
   * List of benefits granted by the product.
   */
  benefits: Benefit[];
  /**
   * List of medias associated to the product.
   */
  medias: ProductMediaFileRead[];
  /**
   * List of custom fields attached to the product.
   */
  attached_custom_fields: AttachedCustomField[];
}

/**
 * Schema to update the benefits granted by a product.
 */
export interface ProductBenefitsUpdate {
  /**
   * List of benefit IDs. Each one must be on the same organization as the product.
   */
  benefits: string[];
}

/**
 * ProductCreateOneTime
 */
export interface ProductCreateOneTime {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description?: string | null;
  /**
   * The visibility of the product.
   */
  visibility?: ProductVisibility;
  /**
   * List of available prices for this product. It may combine at most one fixed price with one seat-based price (billed as `fixed + seat_charge`), or contain a single custom or free price, plus any number of metered prices. A free price cannot be combined with other prices, and a custom price cannot be combined with a fixed or seat-based price. Metered prices are not supported on one-time purchase products.
   */
  prices: (
    | ProductPriceFixedCreate
    | ProductPriceCustomCreate
    | ProductPriceSeatBasedCreate
    | ProductPriceUnitBasedCreate
    | ProductPriceMeteredUnitCreate
    | ProductPriceMeteredTiersCreate
  )[];
  /**
   * List of file IDs. Each one must be on the same organization as the product, of type `product_media` and correctly uploaded.
   */
  medias?: string[] | null;
  /**
   * List of custom fields to attach.
   */
  attached_custom_fields?: AttachedCustomFieldCreate[];
  /**
   * The ID of the organization owning the product. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * States that the product is a one-time purchase.
   */
  recurring_interval?: null;
  /**
   * One-time products don't have a recurring interval count.
   */
  recurring_interval_count?: null;
}

/**
 * ProductCreateRecurring
 */
export interface ProductCreateRecurring {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The name of the product.
   */
  name: string;
  /**
   * The description of the product.
   */
  description?: string | null;
  /**
   * The visibility of the product.
   */
  visibility?: ProductVisibility;
  /**
   * List of available prices for this product. It may combine at most one fixed price with one seat-based price (billed as `fixed + seat_charge`), or contain a single custom or free price, plus any number of metered prices. A free price cannot be combined with other prices, and a custom price cannot be combined with a fixed or seat-based price. Metered prices are not supported on one-time purchase products.
   */
  prices: (
    | ProductPriceFixedCreate
    | ProductPriceCustomCreate
    | ProductPriceSeatBasedCreate
    | ProductPriceUnitBasedCreate
    | ProductPriceMeteredUnitCreate
    | ProductPriceMeteredTiersCreate
  )[];
  /**
   * List of file IDs. Each one must be on the same organization as the product, of type `product_media` and correctly uploaded.
   */
  medias?: string[] | null;
  /**
   * List of custom fields to attach.
   */
  attached_custom_fields?: AttachedCustomFieldCreate[];
  /**
   * The ID of the organization owning the product. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details.
   */
  trial_payment_setup_required?: boolean;
  /**
   * The recurring interval of the product.
   */
  recurring_interval: RecurringInterval;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on.
   */
  recurring_interval_count?: number;
  /**
   * Optional meter cycle, independent of the billing interval. When set, overage settlement, meter resets and meter-credit grants run on this cadence rather than the billing interval — e.g. yearly billing with monthly credits. It must evenly divide the billing interval. If `None`, metered concerns follow the billing interval. **Once set, it can't be changed.**
   */
  meter_interval?: RecurringInterval | null;
  /**
   * Number of meter interval units. Defaults to 1 when `meter_interval` is set. Ignored when `meter_interval` is `None`.
   */
  meter_interval_count?: number | null;
}

/**
 * Schema to create a file to be used as a product media file.
 */
export interface ProductMediaFileCreate {
  /**
   * organization_id
   */
  organization_id?: string | null;
  /**
   * name
   */
  name: string;
  /**
   * MIME type of the file. Only images are supported for this type of file.
   */
  mime_type: string;
  /**
   * Size of the file. A maximum of 10 MB is allowed for this type of file.
   */
  size: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
  /**
   * upload
   */
  upload: S3FileCreateMultipart;
  /**
   * service
   */
  service: "product_media";
  /**
   * version
   */
  version?: string | null;
}

/**
 * File to be used as a product media file.
 */
export interface ProductMediaFileRead {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * version
   */
  version: string | null;
  /**
   * service
   */
  service: "product_media";
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * created_at
   */
  created_at: string;
  /**
   * size_readable
   */
  size_readable: string;
  /**
   * public_url
   */
  public_url: string;
}

/**
 * ProductNotDeletable
 */
export interface ProductNotDeletable {
  /**
   * error
   */
  error: "ProductNotDeletable";
  /**
   * detail
   */
  detail: string;
}

/**
 * A pay-what-you-want price for a product.
 */
export interface ProductPriceCustom {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "custom";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * The minimum amount the customer can pay. If 0, the price is 'free or pay what you want'.
   */
  minimum_amount: number;
  /**
   * The maximum amount the customer can pay.
   */
  maximum_amount: number | null;
  /**
   * The initial amount shown to the customer.
   */
  preset_amount: number | null;
}

/**
 * Schema to create a pay-what-you-want price.
 */
export interface ProductPriceCustomCreate {
  /**
   * amount_type
   */
  amount_type: "custom";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * The minimum amount the customer can pay. If set to 0, the price is 'free or pay what you want' and $0 is accepted. If set to a value below the minimum price amount for the currency, it will be rejected. Defaults to the minimum price amount for the currency. Minimum per currency:
- USD: 0.5
- AED: 2
- ALL: 50
- AMD: 200
- AOA: 500
- ARS: 750
- AUD: 0.7
- AWG: 1
- AZN: 1
- BAM: 1
- BBD: 2
- BDT: 70
- BIF: 2,000
- BMD: 1
- BND: 1
- BOB: 5
- BRL: 2.5
- BSD: 1
- BWP: 10
- BZD: 2
- CAD: 0.7
- CDF: 2,000
- CHF: 0.5
- CLP: 500
- CNY: 5
- COP: 2,000
- CRC: 300
- CVE: 50
- CZK: 15
- DJF: 100
- DKK: 3.2
- DOP: 40
- DZD: 70
- EGP: 30
- ETB: 80
- EUR: 0.5
- FJD: 2
- FKP: 1
- GBP: 0.4
- GEL: 2
- GNF: 5,000
- GIP: 1
- GMD: 40
- GTQ: 5
- GYD: 200
- HKD: 4
- HNL: 20
- HTG: 70
- HUF: 175
- IDR: 9,000
- ILS: 1.5
- INR: 60
- ISK: 70
- JMD: 80
- JPY: 80
- KES: 70
- KGS: 50
- KHR: 3,000
- KMF: 500
- KRW: 800
- KYD: 1
- KZT: 300
- LAK: 20,000
- LKR: 200
- LRD: 100
- LSL: 10
- MAD: 5
- MDL: 10
- MGA: 3,000
- MKD: 50
- MNT: 2,000
- MOP: 5
- MUR: 50
- MVR: 8
- MXN: 9
- MWK: 1,000
- MYR: 2
- MZN: 50
- NAD: 10
- NGN: 700
- NIO: 20
- NOK: 5
- NPR: 80
- NZD: 0.9
- PAB: 1
- PEN: 2
- PGK: 3
- PHP: 35
- PKR: 200
- PLN: 2
- PYG: 4,000
- QAR: 2
- RON: 2.5
- RSD: 60
- RWF: 1,000
- SAR: 2
- SBD: 4
- SCR: 8
- SEK: 5
- SGD: 0.7
- SHP: 1
- SOS: 500
- SRD: 20
- SZL: 10
- THB: 20
- TJS: 5
- TOP: 2
- TRY: 30
- TTD: 4
- TWD: 20
- TZS: 2,000
- UAH: 30
- UGX: 2,000
- UYU: 20
- UZS: 7,000
- VND: 20,000
- VUV: 100
- WST: 2
- XAF: 500
- XCD: 2
- XCG: 1
- XOF: 500
- XPF: 100
- YER: 200
- ZAR: 9
- ZMW: 10
- Other currencies: 50 minor units
   */
  minimum_amount?: number;
  /**
   * The maximum amount the customer can pay. Maximum per currency:
- USD: 999,999.99
- EUR: 999,999.99
- GBP: 999,999.99
- ARS: 1,400,000
- CDF: 2,800,000
- COP: 4,000,000
- IDR: 16,000,000
- KHR: 4,000,000
- LAK: 21,000,000
- MNT: 3,500,000
- MWK: 1,750,000
- NGN: 1,550,000
- TZS: 2,500,000
- UGX: 3,700,000
- UZS: 12,500,000
- Other currencies: 99,999,999 minor units
   */
  maximum_amount?: number | null;
  /**
   * The initial amount shown to the customer. If 0, the customer will see $0 as the default. If set to a value below the minimum price amount for the currency, it will be rejected.Minimum per currency:
- USD: 0.5
- AED: 2
- ALL: 50
- AMD: 200
- AOA: 500
- ARS: 750
- AUD: 0.7
- AWG: 1
- AZN: 1
- BAM: 1
- BBD: 2
- BDT: 70
- BIF: 2,000
- BMD: 1
- BND: 1
- BOB: 5
- BRL: 2.5
- BSD: 1
- BWP: 10
- BZD: 2
- CAD: 0.7
- CDF: 2,000
- CHF: 0.5
- CLP: 500
- CNY: 5
- COP: 2,000
- CRC: 300
- CVE: 50
- CZK: 15
- DJF: 100
- DKK: 3.2
- DOP: 40
- DZD: 70
- EGP: 30
- ETB: 80
- EUR: 0.5
- FJD: 2
- FKP: 1
- GBP: 0.4
- GEL: 2
- GNF: 5,000
- GIP: 1
- GMD: 40
- GTQ: 5
- GYD: 200
- HKD: 4
- HNL: 20
- HTG: 70
- HUF: 175
- IDR: 9,000
- ILS: 1.5
- INR: 60
- ISK: 70
- JMD: 80
- JPY: 80
- KES: 70
- KGS: 50
- KHR: 3,000
- KMF: 500
- KRW: 800
- KYD: 1
- KZT: 300
- LAK: 20,000
- LKR: 200
- LRD: 100
- LSL: 10
- MAD: 5
- MDL: 10
- MGA: 3,000
- MKD: 50
- MNT: 2,000
- MOP: 5
- MUR: 50
- MVR: 8
- MXN: 9
- MWK: 1,000
- MYR: 2
- MZN: 50
- NAD: 10
- NGN: 700
- NIO: 20
- NOK: 5
- NPR: 80
- NZD: 0.9
- PAB: 1
- PEN: 2
- PGK: 3
- PHP: 35
- PKR: 200
- PLN: 2
- PYG: 4,000
- QAR: 2
- RON: 2.5
- RSD: 60
- RWF: 1,000
- SAR: 2
- SBD: 4
- SCR: 8
- SEK: 5
- SGD: 0.7
- SHP: 1
- SOS: 500
- SRD: 20
- SZL: 10
- THB: 20
- TJS: 5
- TOP: 2
- TRY: 30
- TTD: 4
- TWD: 20
- TZS: 2,000
- UAH: 30
- UGX: 2,000
- UYU: 20
- UZS: 7,000
- VND: 20,000
- VUV: 100
- WST: 2
- XAF: 500
- XCD: 2
- XCG: 1
- XOF: 500
- XPF: 100
- YER: 200
- ZAR: 9
- ZMW: 10
- Other currencies: 50 minor units
   */
  preset_amount?: number | null;
}

/**
 * A fixed price for a product.
 */
export interface ProductPriceFixed {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "fixed";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * The price in cents.
   */
  price_amount: number;
}

/**
 * Schema to create a fixed price.
 */
export interface ProductPriceFixedCreate {
  /**
   * amount_type
   */
  amount_type: "fixed";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * The price in cents. Set to `0` for a free price.
Minimum amounts per currency:
- USD: 0.5
- AED: 2
- ALL: 50
- AMD: 200
- AOA: 500
- ARS: 750
- AUD: 0.7
- AWG: 1
- AZN: 1
- BAM: 1
- BBD: 2
- BDT: 70
- BIF: 2,000
- BMD: 1
- BND: 1
- BOB: 5
- BRL: 2.5
- BSD: 1
- BWP: 10
- BZD: 2
- CAD: 0.7
- CDF: 2,000
- CHF: 0.5
- CLP: 500
- CNY: 5
- COP: 2,000
- CRC: 300
- CVE: 50
- CZK: 15
- DJF: 100
- DKK: 3.2
- DOP: 40
- DZD: 70
- EGP: 30
- ETB: 80
- EUR: 0.5
- FJD: 2
- FKP: 1
- GBP: 0.4
- GEL: 2
- GNF: 5,000
- GIP: 1
- GMD: 40
- GTQ: 5
- GYD: 200
- HKD: 4
- HNL: 20
- HTG: 70
- HUF: 175
- IDR: 9,000
- ILS: 1.5
- INR: 60
- ISK: 70
- JMD: 80
- JPY: 80
- KES: 70
- KGS: 50
- KHR: 3,000
- KMF: 500
- KRW: 800
- KYD: 1
- KZT: 300
- LAK: 20,000
- LKR: 200
- LRD: 100
- LSL: 10
- MAD: 5
- MDL: 10
- MGA: 3,000
- MKD: 50
- MNT: 2,000
- MOP: 5
- MUR: 50
- MVR: 8
- MXN: 9
- MWK: 1,000
- MYR: 2
- MZN: 50
- NAD: 10
- NGN: 700
- NIO: 20
- NOK: 5
- NPR: 80
- NZD: 0.9
- PAB: 1
- PEN: 2
- PGK: 3
- PHP: 35
- PKR: 200
- PLN: 2
- PYG: 4,000
- QAR: 2
- RON: 2.5
- RSD: 60
- RWF: 1,000
- SAR: 2
- SBD: 4
- SCR: 8
- SEK: 5
- SGD: 0.7
- SHP: 1
- SOS: 500
- SRD: 20
- SZL: 10
- THB: 20
- TJS: 5
- TOP: 2
- TRY: 30
- TTD: 4
- TWD: 20
- TZS: 2,000
- UAH: 30
- UGX: 2,000
- UYU: 20
- UZS: 7,000
- VND: 20,000
- VUV: 100
- WST: 2
- XAF: 500
- XCD: 2
- XCG: 1
- XOF: 500
- XPF: 100
- YER: 200
- ZAR: 9
- ZMW: 10
- Other currencies: 50 minor units
   */
  price_amount: number;
}

/**
 * A meter associated to a metered price.
 */
export interface ProductPriceMeter {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The name of the meter.
   */
  name: string;
  /**
   * The unit of the meter.
   */
  unit: MeterUnit;
  /**
   * The label for the custom unit.
   */
  custom_label: string | null;
  /**
   * The multiplier to convert from base unit to display scale.
   */
  custom_multiplier: number | null;
}

/**
 * A metered, usage-based, price for a product, billed from tiers.
 */
export interface ProductPriceMeteredTiers {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "metered_tiers";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * The maximum amount in cents that can be charged, regardless of the number of units consumed.
   */
  cap_amount: number | null;
  /**
   * The ID of the meter associated to the price.
   */
  meter_id: string;
  /**
   * The meter associated to the price.
   */
  meter: ProductPriceMeter;
  /**
   * The pricing tiers based on consumed units.
   */
  tiers: Tiers;
}

/**
 * Schema to create a metered price billed from tiers on consumed units.
 */
export interface ProductPriceMeteredTiersCreate {
  /**
   * amount_type
   */
  amount_type: "metered_tiers";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * The ID of the meter associated to the price.
   */
  meter_id: string;
  /**
   * Tiered pricing based on consumed units.
   */
  tiers: TiersInput;
  /**
   * Optional maximum amount in cents that can be charged, regardless of the number of units consumed.
   */
  cap_amount?: number | null;
}

/**
 * A metered, usage-based, price for a product, with a fixed unit price.
 */
export interface ProductPriceMeteredUnit {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "metered_unit";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * The maximum amount in cents that can be charged, regardless of the number of units consumed.
   */
  cap_amount: number | null;
  /**
   * The ID of the meter associated to the price.
   */
  meter_id: string;
  /**
   * The meter associated to the price.
   */
  meter: ProductPriceMeter;
  /**
   * The price per unit in cents.
   */
  unit_amount: string;
}

/**
 * Schema to create a metered price with a fixed unit price.
 */
export interface ProductPriceMeteredUnitCreate {
  /**
   * amount_type
   */
  amount_type: "metered_unit";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * The ID of the meter associated to the price.
   */
  meter_id: string;
  /**
   * The price per unit in cents. Supports up to 12 decimal places.
   */
  unit_amount: number | string;
  /**
   * Optional maximum amount in cents that can be charged, regardless of the number of units consumed.
   */
  cap_amount?: number | null;
}

/**
 * A seat-based price for a product.
 */
export interface ProductPriceSeatBased {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "seat_based";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * Tiered pricing based on the purchased seat quantity.
   */
  tiers: Tiers;
  /**
   * The minimum purchasable seat quantity (inclusive).
   */
  minimum_units: number | null;
  /**
   * The maximum purchasable seat quantity, from the last tier's bound. `null` for unlimited.
   */
  maximum_units: number | null;
}

/**
 * Schema to create a seat-based price with volume-based tiers.
 */
export interface ProductPriceSeatBasedCreate {
  /**
   * amount_type
   */
  amount_type: "seat_based";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * Tiered pricing based on the purchased seat quantity.
   */
  tiers: TiersInput;
  /**
   * The minimum purchasable seat quantity (inclusive). Defaults to 1 when not set.
   */
  minimum_units?: number | null;
}

/**
 * A unit-based price for a product: the buyer picks a quantity of units,
pays for it up-front. On subscriptions, quantity changes are prorated.
 */
export interface ProductPriceUnitBased {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the price.
   */
  id: string;
  /**
   * The source of the price . `catalog` is a predefined price, while `ad_hoc` is a price created dynamically on a Checkout session.
   */
  source: ProductPriceSource;
  /**
   * amount_type
   */
  amount_type: "unit_based";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency: string;
  /**
   * The tax behavior of the price. If null, it defaults to the organization's default tax behavior.
   */
  tax_behavior: TaxBehaviorOption | null;
  /**
   * Whether the price is archived and no longer available.
   */
  is_archived: boolean;
  /**
   * The ID of the product owning the price.
   */
  product_id: string;
  /**
   * Tiered pricing based on the purchased unit quantity.
   */
  tiers: Tiers;
  /**
   * The minimum purchasable quantity (inclusive).
   */
  minimum_units: number | null;
  /**
   * Per-locale unit nouns shown at checkout and on invoices. `null` defaults to "unit"/"units".
   */
  unit_label: Record<string, Record<string, string>> | null;
  /**
   * The maximum purchasable quantity, from the last tier's bound. `null` for unlimited.
   */
  maximum_units: number | null;
}

/**
 * Schema to create a unit-based price: the buyer picks a quantity of units,
pays for it up-front. On subscriptions, quantity changes are prorated.
 */
export interface ProductPriceUnitBasedCreate {
  /**
   * amount_type
   */
  amount_type: "unit_based";
  /**
   * The currency in which the customer will be charged.
   */
  price_currency?: PresentmentCurrency;
  /**
   * The tax behavior of the price. If not set, it will default to the organization's default tax behavior.
   */
  tax_behavior?: TaxBehaviorOption | null;
  /**
   * Tiered pricing based on the purchased unit quantity.
   */
  tiers: TiersInput;
  /**
   * The minimum purchasable quantity (inclusive). Defaults to 1 when not set.
   */
  minimum_units?: number | null;
  /**
   * Per-locale unit nouns shown at checkout and on invoices. `{"en": {"=1": "device", "other": "devices"}}`. Defaults to "unit"/"units" when unset.
   */
  unit_label?: Record<string, Record<string, string>> | null;
}

/**
 * Schema to update a product.
 */
export interface ProductUpdate {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource. It must start with a letter or digit and contain only letters, digits, `_`, `-`, `.` and `:`.
   */
  external_id?: string;
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The interval unit for the trial period.
   */
  trial_interval?: TrialInterval | null;
  /**
   * The number of interval units for the trial period.
   */
  trial_interval_count?: number | null;
  /**
   * The name of the product.
   */
  name?: string;
  /**
   * The description of the product.
   */
  description?: string | null;
  /**
   * Whether the product is archived. If `true`, the product won't be available for purchase anymore. Existing customers will still have access to their benefits, and subscriptions will continue normally.
   */
  is_archived?: boolean;
  /**
   * The visibility of the product.
   */
  visibility?: ProductVisibility;
  /**
   * List of available prices for this product. If you want to keep existing prices, include them in the list as an `ExistingProductPrice` object.
   */
  prices?: (
    | ExistingProductPrice
    | (
        | ProductPriceFixedCreate
        | ProductPriceCustomCreate
        | ProductPriceSeatBasedCreate
        | ProductPriceUnitBasedCreate
        | ProductPriceMeteredUnitCreate
        | ProductPriceMeteredTiersCreate
      )
  )[];
  /**
   * List of file IDs. Each one must be on the same organization as the product, of type `product_media` and correctly uploaded.
   */
  medias?: string[];
  /**
   * List of custom fields to attach.
   */
  attached_custom_fields?: AttachedCustomFieldCreate[];
  /**
   * Whether customers must provide a payment method to start a trial. If `false`, customers can start a trial without entering payment details.
   */
  trial_payment_setup_required?: boolean;
}

/**
 * PropertyAggregation
 */
export interface PropertyAggregation {
  /**
   * func
   */
  func: Func;
  /**
   * property
   */
  property: string;
}

/**
 * Refund
 */
export interface Refund {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * status
   */
  status: RefundStatus;
  /**
   * reason
   */
  reason: RefundReason;
  /**
   * amount
   */
  amount: number;
  /**
   * tax_amount
   */
  tax_amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * order_id
   */
  order_id: string;
  /**
   * subscription_id
   */
  subscription_id: string | null;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * revoke_benefits
   */
  revoke_benefits: boolean;
  /**
   * dispute
   */
  dispute: RefundDispute | null;
}

/**
 * RefundCreate
 */
export interface RefundCreate {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * order_id
   */
  order_id: string;
  /**
   * Reason for the refund.
   */
  reason: Reason;
  /**
   * Amount to refund in cents. Minimum is 1.
   */
  amount: number;
  /**
   * An internal comment about the refund.
   */
  comment?: string | null;
  /**
   * Should this refund trigger the associated customer benefits to be revoked?

**Note:**
Only allowed in case the `order` is a one-time purchase.
Subscriptions automatically revoke customer benefits once the
subscription itself is revoked, i.e fully canceled.
   */
  revoke_benefits?: boolean;
}

/**
 * Dispute associated with a refund,
in case we prevented a dispute by issuing a refund.
 */
export interface RefundDispute {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Status of the dispute. `prevented` means we issued a refund before the dispute was escalated, avoiding any fees.
   */
  status: DisputeStatus;
  /**
   * Whether the dispute has been resolved (won or lost).
   */
  resolved: boolean;
  /**
   * Whether the dispute is closed (prevented, won, or lost).
   */
  closed: boolean;
  /**
   * Amount in cents disputed.
   */
  amount: number;
  /**
   * Tax amount in cents disputed.
   */
  tax_amount: number;
  /**
   * Currency code of the dispute.
   */
  currency: string;
  /**
   * The reason for the dispute as reported by the card network (e.g. `fraudulent`, `product_not_received`). `None` until the processor reports it.
   */
  reason: string | null;
  /**
   * Deadline to submit evidence in response to the dispute. `None` when no response is required.
   */
  evidence_due_by: string | null;
  /**
   * Whether the evidence submission deadline has passed.
   */
  past_due: boolean;
  /**
   * The ID of the order associated with the dispute.
   */
  order_id: string;
  /**
   * The ID of the payment associated with the dispute.
   */
  payment_id: string;
}

/**
 * RefundPaymentAlreadyRefundedByStripe
 */
export interface RefundPaymentAlreadyRefundedByStripe {
  /**
   * error
   */
  error: "RefundPaymentAlreadyRefundedByStripe";
  /**
   * detail
   */
  detail: string;
}

/**
 * RefundedAlready
 */
export interface RefundedAlready {
  /**
   * error
   */
  error: "RefundedAlready";
  /**
   * detail
   */
  detail: string;
}

/**
 * ResourceNotFound
 */
export interface ResourceNotFound {
  /**
   * error
   */
  error: "ResourceNotFound";
  /**
   * detail
   */
  detail: string;
}

/**
 * RevokeTokenResponse
 */
export interface RevokeTokenResponse extends Record<string, never> {}

/**
 * RotateNotPermitted
 */
export interface RotateNotPermitted {
  /**
   * error
   */
  error: "RotateNotPermitted";
  /**
   * detail
   */
  detail: string;
}

/**
 * RotatedLicenseKey
 */
export interface RotatedLicenseKey {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: LicenseKeyCustomer;
  /**
   * The ID of the seat member holding this key, if any.
   */
  member_id: string | null;
  /**
   * The seat member holding this key. Set for keys granted through a seat-based product; `null` for keys granted to the customer directly.
   */
  member: LicenseKeyMember | null;
  /**
   * The benefit ID.
   */
  benefit_id: string;
  /**
   * key
   */
  key: string;
  /**
   * display_key
   */
  display_key: string;
  /**
   * status
   */
  status: Status;
  /**
   * limit_activations
   */
  limit_activations: number | null;
  /**
   * usage
   */
  usage: number;
  /**
   * limit_usage
   */
  limit_usage: number | null;
  /**
   * validations
   */
  validations: number;
  /**
   * last_validated_at
   */
  last_validated_at: string | null;
  /**
   * expires_at
   */
  expires_at: string | null;
}

/**
 * S3DownloadURL
 */
export interface S3DownloadURL {
  /**
   * url
   */
  url: string;
  /**
   * headers
   */
  headers?: Record<string, string>;
  /**
   * expires_at
   */
  expires_at: string;
}

/**
 * S3FileCreateMultipart
 */
export interface S3FileCreateMultipart {
  /**
   * parts
   */
  parts: S3FileCreatePart[];
}

/**
 * S3FileCreatePart
 */
export interface S3FileCreatePart {
  /**
   * number
   */
  number: number;
  /**
   * chunk_start
   */
  chunk_start: number;
  /**
   * chunk_end
   */
  chunk_end: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
}

/**
 * S3FileUploadCompletedPart
 */
export interface S3FileUploadCompletedPart {
  /**
   * number
   */
  number: number;
  /**
   * checksum_etag
   */
  checksum_etag: string;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
}

/**
 * S3FileUploadMultipart
 */
export interface S3FileUploadMultipart {
  /**
   * id
   */
  id: string;
  /**
   * path
   */
  path: string;
  /**
   * parts
   */
  parts: S3FileUploadPart[];
}

/**
 * S3FileUploadPart
 */
export interface S3FileUploadPart {
  /**
   * number
   */
  number: number;
  /**
   * chunk_start
   */
  chunk_start: number;
  /**
   * chunk_end
   */
  chunk_end: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
  /**
   * url
   */
  url: string;
  /**
   * expires_at
   */
  expires_at: string;
  /**
   * headers
   */
  headers?: Record<string, string>;
}

/**
 * SSOEnforcementRequiresConnection
 */
export interface SSOEnforcementRequiresConnection {
  /**
   * error
   */
  error: "SSOEnforcementRequiresConnection";
  /**
   * detail
   */
  detail: string;
}

/**
 * SSORequiresVerifiedDomain
 */
export interface SSORequiresVerifiedDomain {
  /**
   * error
   */
  error: "SSORequiresVerifiedDomain";
  /**
   * detail
   */
  detail: string;
}

/**
 * SeatAssign
 */
export interface SeatAssign {
  /**
   * Subscription ID. Required if neither order_id nor checkout_id is provided.
   */
  subscription_id?: string | null;
  /**
   * Order ID for one-time purchases. Required if subscription_id is not provided.
   */
  order_id?: string | null;
  /**
   * Email of the customer to assign the seat to
   */
  email?: string | null;
  /**
   * External customer ID for the seat assignment
   */
  external_customer_id?: string | null;
  /**
   * Customer ID for the seat assignment
   */
  customer_id?: string | null;
  /**
   * External member ID for the seat assignment. Can be used alone (lookup existing member) or with email (create/validate member).
   */
  external_member_id?: string | null;
  /**
   * Member ID for the seat assignment.
   */
  member_id?: string | null;
  /**
   * Additional metadata for the seat (max 10 keys, 1KB total)
   */
  metadata?: Record<string, unknown> | null;
  /**
   * If true, the seat will be immediately claimed without sending an invitation email. API-only feature.
   */
  immediate_claim?: boolean;
}

/**
 * SeatClaim
 */
export interface SeatClaim {
  /**
   * Invitation token to claim the seat
   */
  invitation_token: string;
}

/**
 * Read-only information about a seat claim invitation.
Safe for email scanners - no side effects when fetched.
 */
export interface SeatClaimInfo {
  /**
   * Name of the product
   */
  product_name: string;
  /**
   * ID of the product
   */
  product_id: string;
  /**
   * Name of the organization
   */
  organization_name: string | null;
  /**
   * Slug of the organization
   */
  organization_slug: string | null;
  /**
   * Email of the customer assigned to this seat
   */
  customer_email: string;
  /**
   * Whether the seat can be claimed
   */
  can_claim: boolean;
}

/**
 * SeatsList
 */
export interface SeatsList {
  /**
   * List of seats
   */
  seats: CustomerSeat[];
  /**
   * Number of available seats
   */
  available_seats: number;
  /**
   * Total number of seats for the subscription
   */
  total_seats: number;
}

/**
 * SharedPaymentTokenError
 */
export interface SharedPaymentTokenError {
  /**
   * error
   */
  error: "SharedPaymentTokenError";
  /**
   * detail
   */
  detail: string;
}

/**
 * Subscription
 */
export interface Subscription {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The amount of the subscription.
   */
  amount: number;
  /**
   * The currency of the subscription.
   */
  currency: string;
  /**
   * The interval at which the subscription recurs.
   */
  recurring_interval: RecurringInterval;
  /**
   * Number of interval units of the subscription. If this is set to 1 the charge will happen every interval (e.g. every month), if set to 2 it will be every other month, and so on.
   */
  recurring_interval_count: number;
  /**
   * The status of the subscription.
   */
  status: SubscriptionStatus;
  /**
   * The start timestamp of the current billing period.
   */
  current_period_start: string;
  /**
   * The end timestamp of the current billing period.
   */
  current_period_end: string;
  /**
   * The start timestamp of the current meter period, if the product has a meter cycle set. Metered credits are granted and overage is settled on this cadence.
   */
  current_meter_period_start: string | null;
  /**
   * The end timestamp of the current meter period, if the product has a meter cycle set. This is when credits next renew.
   */
  current_meter_period_end: string | null;
  /**
   * The start timestamp of the trial period, if any.
   */
  trial_start: string | null;
  /**
   * The end timestamp of the trial period, if any.
   */
  trial_end: string | null;
  /**
   * Whether the subscription will be canceled at the end of the current period.
   */
  cancel_at_period_end: boolean;
  /**
   * The timestamp when the subscription was canceled. The subscription might still be active if `cancel_at_period_end` is `true`.
   */
  canceled_at: string | null;
  /**
   * The timestamp when the subscription started.
   */
  started_at: string;
  /**
   * The timestamp when the subscription will end.
   */
  ends_at: string | null;
  /**
   * The timestamp when the subscription ended.
   */
  ended_at: string | null;
  /**
   * The timestamp when the subscription entered `past_due` status.
   */
  past_due_at?: string | null;
  /**
   * Whether the subscription will be paused at the end of the current period.
   */
  pause_at_period_end: boolean;
  /**
   * The timestamp when the subscription was paused.
   */
  paused_at: string | null;
  /**
   * The timestamp when a paused subscription is scheduled to automatically resume, if set.
   */
  resumes_at: string | null;
  /**
   * The ID of the subscribed customer.
   */
  customer_id: string;
  /**
   * The ID of the subscribed product.
   */
  product_id: string;
  /**
   * The ID of the applied discount, if any.
   */
  discount_id: string | null;
  /**
   * checkout_id
   */
  checkout_id: string | null;
  /**
   * The number of seats for seat-based subscriptions. None for non-seat subscriptions.
   */
  seats?: number | null;
  /**
   * The number of units for unit-based subscriptions. None for non-unit subscriptions.
   */
  units: number | null;
  /**
   * customer_cancellation_reason
   */
  customer_cancellation_reason: CustomerCancellationReason | null;
  /**
   * customer_cancellation_comment
   */
  customer_cancellation_comment: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * Key-value object storing custom field values.
   */
  custom_field_data?: Record<string, string | number | boolean | null>;
  /**
   * customer
   */
  customer: SubscriptionCustomer;
  /**
   * product
   */
  product: Product;
  /**
   * discount
   */
  discount:
    | (
        | DiscountFixedOnceForeverDurationBase
        | DiscountFixedRepeatDurationBase
        | DiscountPercentageOnceForeverDurationBase
        | DiscountPercentageRepeatDurationBase
      )
    | null;
  /**
   * List of enabled prices for the subscription.
   */
  prices: ProductPrice[];
  /**
   * List of meters associated with the subscription.
   */
  meters: SubscriptionMeter[];
  /**
   * Pending subscription update that will be applied at the beginning of the next period. If `null`, there is no pending update.
   */
  pending_update: PendingSubscriptionUpdate | null;
}

/**
 * An event created by Polar when a subscription billing period is updated.
 */
export interface SubscriptionBillingPeriodUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.billing_period_updated";
  /**
   * metadata
   */
  metadata: SubscriptionBillingPeriodUpdatedMetadata;
}

/**
 * SubscriptionBillingPeriodUpdatedMetadata
 */
export interface SubscriptionBillingPeriodUpdatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * old_period_end
   */
  old_period_end: string;
  /**
   * new_period_end
   */
  new_period_end: string;
}

/**
 * SubscriptionCancel
 */
export interface SubscriptionCancel {
  /**
   * Customer reason for cancellation.

Helpful to monitor reasons behind churn for future improvements.

Only set this in case your own service is requesting the reason from the
customer. Or you know based on direct conversations, i.e support, with
the customer.

* `too_expensive`: Too expensive for the customer.
* `missing_features`: Customer is missing certain features.
* `switched_service`: Customer switched to another service.
* `unused`: Customer is not using it enough.
* `customer_service`: Customer is not satisfied with the customer service.
* `low_quality`: Customer is unhappy with the quality.
* `too_complex`: Customer considers the service too complicated.
* `other`: Other reason(s).
   */
  customer_cancellation_reason?: CustomerCancellationReason | null;
  /**
   * Customer feedback and why they decided to cancel.

**IMPORTANT:**
Do not use this to store internal notes! It's intended to be input
from the customer and is therefore also available in their Polar
purchases library.

Only set this in case your own service is requesting the reason from the
customer. Or you copy a message directly from a customer
conversation, i.e support.
   */
  customer_cancellation_comment?: string | null;
  /**
   * Cancel an active subscription once the current period ends.

Or uncancel a subscription currently set to be revoked at period end.
   */
  cancel_at_period_end: boolean;
}

/**
 * An event created by Polar when a subscription is canceled.
 */
export interface SubscriptionCanceledEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.canceled";
  /**
   * metadata
   */
  metadata: SubscriptionCanceledMetadata;
}

/**
 * SubscriptionCanceledMetadata
 */
export interface SubscriptionCanceledMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * recurring_interval
   */
  recurring_interval: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count: number;
  /**
   * customer_cancellation_reason
   */
  customer_cancellation_reason?: string;
  /**
   * customer_cancellation_comment
   */
  customer_cancellation_comment?: string;
  /**
   * canceled_at
   */
  canceled_at: string;
  /**
   * ends_at
   */
  ends_at?: string;
  /**
   * cancel_at_period_end
   */
  cancel_at_period_end?: boolean;
}

/**
 * Create a subscription for an existing customer.
 */
export interface SubscriptionCreateCustomer {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the recurring product to subscribe to. Must be a free product or have a trial with no upfront payment setup required. Otherwise, the customer should go through a checkout flow.
   */
  product_id: string;
  /**
   * The currency of the subscription. The product must have a free price in this currency or have a trial with no upfront payment setup required. If not set, the organization's default currency is used.
   */
  currency?: PresentmentCurrency;
  /**
   * The ID of the customer to create the subscription for. Can't be combined with `external_customer_id`.
   */
  customer_id: string;
}

/**
 * Create a subscription using external IDs for the customer and the product.
 */
export interface SubscriptionCreateExternal<R extends References = NoConfig> {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the customer in your system to create the subscription for. It must already exist in Polar. Can't be combined with `customer_id`.
   */
  external_customer_id: string;
  /**
   * The ID of the recurring product in your system to subscribe to. Resolves to the current version of the product. Must be a free product or have a trial with no upfront payment setup required. Otherwise, the customer should go through a checkout flow.
   */
  external_product_id: CatalogReference<R, "products">;
  /**
   * The ID of the organization owning the customer and product. **Required unless your credential identifies one organization.** Omit this field when using an organization token.
   */
  organization_id?: string | null;
  /**
   * The currency of the subscription. The product must have a free price in this currency or have a trial with no upfront payment setup required. If not set, the organization's default currency is used.
   */
  currency?: PresentmentCurrency;
}

/**
 * Create a subscription for an existing customer identified by an external ID.
 */
export interface SubscriptionCreateExternalCustomer {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * The ID of the recurring product to subscribe to. Must be a free product or have a trial with no upfront payment setup required. Otherwise, the customer should go through a checkout flow.
   */
  product_id: string;
  /**
   * The currency of the subscription. The product must have a free price in this currency or have a trial with no upfront payment setup required. If not set, the organization's default currency is used.
   */
  currency?: PresentmentCurrency;
  /**
   * The ID of the customer in your system to create the subscription for. It must already exist in Polar. Can't be combined with `customer_id`.
   */
  external_customer_id: string;
}

/**
 * An event created by Polar when a subscription is created.
 */
export interface SubscriptionCreatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.created";
  /**
   * metadata
   */
  metadata: SubscriptionCreatedMetadata;
}

/**
 * SubscriptionCreatedMetadata
 */
export interface SubscriptionCreatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * recurring_interval
   */
  recurring_interval: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count: number;
  /**
   * started_at
   */
  started_at: string;
}

/**
 * SubscriptionCustomer
 */
export interface SubscriptionCustomer {
  /**
   * The ID of the customer.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * metadata
   */
  metadata: MetadataOutputType;
  /**
   * The ID of the customer in your system. This must be unique within the organization. Once set, it can't be updated.
   */
  external_id?: string | null;
  /**
   * The email address of the customer. This must be unique within the organization.
   */
  email?: string | null;
  /**
   * Whether the customer email address is verified. The address is automatically verified when the customer accesses the customer portal using their email address.
   */
  email_verified: boolean;
  /**
   * The type of customer: 'individual' for single users, 'team' for customers with multiple members.
   */
  type: CustomerType;
  /**
   * The name of the customer.
   */
  name: string | null;
  /**
   * The name that should appear on the customer's invoices. Falls back to the customer name when not explicitly set.
   */
  billing_name: string | null;
  /**
   * billing_address
   */
  billing_address: Address | null;
  /**
   * tax_id
   */
  tax_id: unknown[] | null;
  /**
   * locale
   */
  locale?: string | null;
  /**
   * The ID of the organization owning the customer.
   */
  organization_id: string;
  /**
   * The ID of the customer's default payment method, if any. Use the payment methods endpoint to retrieve its details.
   */
  default_payment_method_id?: string | null;
  /**
   * Timestamp for when the customer was soft deleted.
   */
  deleted_at: string | null;
  /**
   * Timestamp of the first event ingested for this customer. Can predate `created_at`, and is null if no event was ever ingested.
   */
  first_user_event_at: string | null;
  /**
   * avatar_url
   */
  avatar_url: string | null;
}

/**
 * An event created by Polar when a subscription is cycled.
 */
export interface SubscriptionCycledEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.cycled";
  /**
   * metadata
   */
  metadata: SubscriptionCycledMetadata;
}

/**
 * SubscriptionCycledMetadata
 */
export interface SubscriptionCycledMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * SubscriptionLocked
 */
export interface SubscriptionLocked {
  /**
   * error
   */
  error: "SubscriptionLocked";
  /**
   * detail
   */
  detail: string;
}

/**
 * Current consumption and spending for a subscription meter.
 */
export interface SubscriptionMeter {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The number of consumed units so far in this billing period.
   */
  consumed_units: number;
  /**
   * The number of credited units so far in this billing period.
   */
  credited_units: number;
  /**
   * The amount due in cents so far in this billing period.
   */
  amount: number;
  /**
   * The ID of the meter.
   */
  meter_id: string;
  /**
   * The meter associated with this subscription.
   */
  meter: Meter;
}

/**
 * An event created by Polar when a subscription is migrated to Polar.
 */
export interface SubscriptionMigratedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.migrated";
  /**
   * metadata
   */
  metadata: SubscriptionMigratedMetadata;
}

/**
 * SubscriptionMigratedMetadata
 */
export interface SubscriptionMigratedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * provider
   */
  provider: string;
  /**
   * provider_subscription_id
   */
  provider_subscription_id: string;
  /**
   * product_id
   */
  product_id: string;
}

/**
 * SubscriptionNotScheduledToCancel
 */
export interface SubscriptionNotScheduledToCancel {
  /**
   * error
   */
  error: "SubscriptionNotScheduledToCancel";
  /**
   * detail
   */
  detail: string;
}

/**
 * An event created by Polar when a subscription becomes past due.
 */
export interface SubscriptionPastDueEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.past_due";
  /**
   * metadata
   */
  metadata: SubscriptionPastDueMetadata;
}

/**
 * SubscriptionPastDueMetadata
 */
export interface SubscriptionPastDueMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * past_due_at
   */
  past_due_at: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * SubscriptionPause
 */
export interface SubscriptionPause {
  /**
   * Pause an active subscription at the end of the current period.

Or cancel a scheduled pause on a subscription set to be paused at
period end.
   */
  pause_at_period_end: boolean;
  /**
   * Date at which the paused subscription should automatically resume.

If not set, the subscription stays paused until it is resumed manually.
Must be after the current period end.
   */
  resumes_at?: string | null;
}

/**
 * An event created by Polar when a subscription is paused.
 */
export interface SubscriptionPausedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.paused";
  /**
   * metadata
   */
  metadata: SubscriptionPausedMetadata;
}

/**
 * SubscriptionPausedMetadata
 */
export interface SubscriptionPausedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
  /**
   * paused_at
   */
  paused_at: string;
  /**
   * resumes_at
   */
  resumes_at?: string;
}

/**
 * An event created by Polar when a subscription changes the product.
 */
export interface SubscriptionProductUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.product_updated";
  /**
   * metadata
   */
  metadata: SubscriptionProductUpdatedMetadata;
}

/**
 * SubscriptionProductUpdatedMetadata
 */
export interface SubscriptionProductUpdatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * old_product_id
   */
  old_product_id: string;
  /**
   * new_product_id
   */
  new_product_id: string;
}

/**
 * An event created by Polar when a past due subscription is recovered.
 */
export interface SubscriptionReactivatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.reactivated";
  /**
   * metadata
   */
  metadata: SubscriptionReactivatedMetadata;
}

/**
 * SubscriptionReactivatedMetadata
 */
export interface SubscriptionReactivatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * An event created by Polar when a canceled subscription is reinstated.
 */
export interface SubscriptionReinstatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.reinstated";
  /**
   * metadata
   */
  metadata: SubscriptionReinstatedMetadata;
}

/**
 * SubscriptionReinstatedMetadata
 */
export interface SubscriptionReinstatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * SubscriptionResume
 */
export interface SubscriptionResume {
  /**
   * Resume a paused subscription immediately, starting a new billing period and charging the customer.
   */
  resume: true;
}

/**
 * An event created by Polar when a paused subscription is resumed.
 */
export interface SubscriptionResumedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.resumed";
  /**
   * metadata
   */
  metadata: SubscriptionResumedMetadata;
}

/**
 * SubscriptionResumedMetadata
 */
export interface SubscriptionResumedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * SubscriptionRevoke
 */
export interface SubscriptionRevoke {
  /**
   * Customer reason for cancellation.

Helpful to monitor reasons behind churn for future improvements.

Only set this in case your own service is requesting the reason from the
customer. Or you know based on direct conversations, i.e support, with
the customer.

* `too_expensive`: Too expensive for the customer.
* `missing_features`: Customer is missing certain features.
* `switched_service`: Customer switched to another service.
* `unused`: Customer is not using it enough.
* `customer_service`: Customer is not satisfied with the customer service.
* `low_quality`: Customer is unhappy with the quality.
* `too_complex`: Customer considers the service too complicated.
* `other`: Other reason(s).
   */
  customer_cancellation_reason?: CustomerCancellationReason | null;
  /**
   * Customer feedback and why they decided to cancel.

**IMPORTANT:**
Do not use this to store internal notes! It's intended to be input
from the customer and is therefore also available in their Polar
purchases library.

Only set this in case your own service is requesting the reason from the
customer. Or you copy a message directly from a customer
conversation, i.e support.
   */
  customer_cancellation_comment?: string | null;
  /**
   * Cancel and revoke an active subscription immediately
   */
  revoke: true;
}

/**
 * An event created by Polar when a subscription is revoked from a customer.
 */
export interface SubscriptionRevokedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.revoked";
  /**
   * metadata
   */
  metadata: SubscriptionRevokedMetadata;
}

/**
 * SubscriptionRevokedMetadata
 */
export interface SubscriptionRevokedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id?: string;
  /**
   * amount
   */
  amount?: number;
  /**
   * currency
   */
  currency?: string;
  /**
   * recurring_interval
   */
  recurring_interval?: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count?: number;
}

/**
 * An event created by Polar when a the seats on a subscription is changed.
 */
export interface SubscriptionSeatsUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.seats_updated";
  /**
   * metadata
   */
  metadata: SubscriptionSeatsUpdatedMetadata;
}

/**
 * SubscriptionSeatsUpdatedMetadata
 */
export interface SubscriptionSeatsUpdatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * old_seats
   */
  old_seats: number;
  /**
   * new_seats
   */
  new_seats: number;
  /**
   * proration_behavior
   */
  proration_behavior: string;
}

/**
 * An event created by Polar when a subscription cancellation is reversed.
 */
export interface SubscriptionUncanceledEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.uncanceled";
  /**
   * metadata
   */
  metadata: SubscriptionUncanceledMetadata;
}

/**
 * SubscriptionUncanceledMetadata
 */
export interface SubscriptionUncanceledMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * product_id
   */
  product_id: string;
  /**
   * amount
   */
  amount: number;
  /**
   * currency
   */
  currency: string;
  /**
   * recurring_interval
   */
  recurring_interval: string;
  /**
   * recurring_interval_count
   */
  recurring_interval_count: number;
}

/**
 * An event created by Polar when the units on a subscription are changed.
 */
export interface SubscriptionUnitsUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.units_updated";
  /**
   * metadata
   */
  metadata: SubscriptionUnitsUpdatedMetadata;
}

/**
 * SubscriptionUnitsUpdatedMetadata
 */
export interface SubscriptionUnitsUpdatedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
  /**
   * old_units
   */
  old_units: number;
  /**
   * new_units
   */
  new_units: number;
  /**
   * proration_behavior
   */
  proration_behavior: string;
}

/**
 * SubscriptionUpdateBase
 */
export interface SubscriptionUpdateBase<R extends References = NoConfig> {
  /**
   * Key-value object allowing you to store additional information.

The key must be a string with a maximum length of **40 characters**.
The value must be either:

* A string with a maximum length of **500 characters**
* An integer
* A floating-point number
* A boolean

You can store up to **50 key-value pairs**.
   */
  metadata?: Record<string, string | number | boolean>;
  /**
   * Update subscription to another product.
   */
  product_id?: string;
  /**
   * Update subscription to another product, referenced by its ID in your system. Resolves to the current version of the product. Can't be combined with `product_id`.
   */
  external_product_id?: CatalogReference<R, "products">;
  /**
   * Determine how to handle the proration billing. If not provided, will use the default organization setting.
   */
  proration_behavior?: SubscriptionProrationBehavior | "auto";
  /**
   * Update the subscription to apply a new discount. If set to `null`, the discount will be removed. The change will be applied on the next billing cycle.
   */
  discount_id?: string | null;
  /**
   * Set or extend the trial period of the subscription. If set to `now`, the trial will end immediately and the first billing cycle will be charged synchronously. The subscription remains trialing if the payment fails.
   */
  trial_end?: string | "now";
}

/**
 * SubscriptionUpdateBillingPeriod
 */
export interface SubscriptionUpdateBillingPeriod {
  /**
   * Set a new date for the end of the current billing period. The subscription will renew on this date. The new date can be earlier or later than the current period end, as long as it's in the future.

If the subscription is set to cancel at the end of the period, it'll end on this new date instead.

It is not possible to update the current billing period on a subscription that's already revoked or not active.
   */
  current_billing_period_end: string;
}

/**
 * SubscriptionUpdateClear
 */
export interface SubscriptionUpdateClear {
  /**
   * Clear the pending subscription update. Set to null to remove scheduled changes.
   */
  pending_update: null;
}

/**
 * An event created by Polar when a pending subscription update is cleared without being applied.
 */
export interface SubscriptionUpdateClearedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.update_cleared";
  /**
   * metadata
   */
  metadata: SubscriptionUpdateClearedMetadata;
}

/**
 * SubscriptionUpdateClearedMetadata
 */
export interface SubscriptionUpdateClearedMetadata {
  /**
   * subscription_id
   */
  subscription_id: string;
}

/**
 * SubscriptionUpdateSeats
 */
export interface SubscriptionUpdateSeats {
  /**
   * Update the number of seats for this subscription.
   */
  seats: number;
  /**
   * Determine how to handle the proration billing. If not provided, will use the default organization setting.
   */
  proration_behavior?: SubscriptionProrationBehavior | "auto";
}

/**
 * SubscriptionUpdateUnits
 */
export interface SubscriptionUpdateUnits {
  /**
   * Update the number of units for this subscription.
   */
  units: number;
  /**
   * Determine how to handle the proration billing. If not provided, will use the default organization setting.
   */
  proration_behavior?: SubscriptionProrationBehavior | "auto";
}

/**
 * An event created by Polar when a subscription is updated.
 */
export interface SubscriptionUpdatedEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "system";
  /**
   * The name of the event.
   */
  name: "subscription.updated";
  /**
   * metadata
   */
  metadata: SubscriptionUpdatedMetadata;
}

/**
 * SubscriptionUpdatedMetadata
 */
export interface SubscriptionUpdatedMetadata {
  /**
   * product_id
   */
  product_id?: string;
  /**
   * proration_behavior
   */
  proration_behavior?: SubscriptionProrationBehavior;
  /**
   * discount_id
   */
  discount_id?: string | null;
  /**
   * trial_end
   */
  trial_end?: string;
  /**
   * seats
   */
  seats?: number;
  /**
   * units
   */
  units?: number;
  /**
   * billing_period_end
   */
  billing_period_end?: string;
  /**
   * subscription_id
   */
  subscription_id: string;
}

/**
 * Schema to create a file attached to a support case.
 */
export interface SupportCaseAttachmentFileCreate {
  /**
   * organization_id
   */
  organization_id?: string | null;
  /**
   * name
   */
  name: string;
  /**
   * MIME type of the file. Images, videos, PDF, CSV, plain text, Word and Excel documents are supported.
   */
  mime_type: string;
  /**
   * Size of the file. A maximum of 250 MB is allowed for this type of file.
   */
  size: number;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64?: string | null;
  /**
   * upload
   */
  upload: S3FileCreateMultipart;
  /**
   * service
   */
  service: "support_case_attachment";
  /**
   * version
   */
  version?: string | null;
}

/**
 * File attached to a support case (private; fetched via presigned URL).
 */
export interface SupportCaseAttachmentFileRead {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * name
   */
  name: string;
  /**
   * path
   */
  path: string;
  /**
   * mime_type
   */
  mime_type: string;
  /**
   * size
   */
  size: number;
  /**
   * storage_version
   */
  storage_version: string | null;
  /**
   * checksum_etag
   */
  checksum_etag: string | null;
  /**
   * checksum_sha256_base64
   */
  checksum_sha256_base64: string | null;
  /**
   * checksum_sha256_hex
   */
  checksum_sha256_hex: string | null;
  /**
   * last_modified_at
   */
  last_modified_at: string | null;
  /**
   * version
   */
  version: string | null;
  /**
   * service
   */
  service: "support_case_attachment";
  /**
   * is_uploaded
   */
  is_uploaded: boolean;
  /**
   * created_at
   */
  created_at: string;
  /**
   * size_readable
   */
  size_readable: string;
}

/**
 * A per-unit rate up to and including `bound`.

Each tier starts where the previous one ended. The first starts at
zero. `bound` is None on the last tier if it's unbounded. Rates are
in cents and may be fractional.

Rates carry no precision bound: this schema reads stored rows, and a
bound tightened later would stop them loading. `TierInput` holds the
rules new rates must meet.
 */
export interface Tier {
  /**
   * bound
   */
  bound?: number | null;
  /**
   * unit_amount
   */
  unit_amount: string;
}

/**
 * A tier submitted through the API. Rates stop at the reach of the
BigInteger amount columns, with 12 decimal places.
 */
export interface TierInput {
  /**
   * bound
   */
  bound?: number | null;
  /**
   * unit_amount
   */
  unit_amount: number | string;
}

/**
 * The structure of the shared tiers JSONB column, used by every tiered
price type. Purchasable quantity bounds live in the `minimum_units` and
`maximum_units` columns, not here.
 */
export interface Tiers {
  /**
   * type
   */
  type: TierType;
  /**
   * tiers
   */
  tiers: Tier[];
}

/**
 * Tiers submitted through the API. Kept apart from `Tiers` so tightening
a rule here never stops a stored row from loading.
 */
export interface TiersInput {
  /**
   * type
   */
  type: TierType;
  /**
   * tiers
   */
  tiers: TierInput[];
}

/**
 * TokenResponse
 */
export interface TokenResponse {
  /**
   * access_token
   */
  access_token: string;
  /**
   * token_type
   */
  token_type: "Bearer";
  /**
   * expires_in
   */
  expires_in: number;
  /**
   * refresh_token
   */
  refresh_token?: string | null;
  /**
   * scope
   */
  scope: string;
  /**
   * id_token
   */
  id_token?: string | null;
}

/**
 * TrialAlreadyRedeemed
 */
export interface TrialAlreadyRedeemed {
  /**
   * error
   */
  error: "TrialAlreadyRedeemed";
  /**
   * detail
   */
  detail: string;
}

/**
 * Universal Commerce Protocol metadata.
 */
export interface UCP {
  /**
   * Version of the Universal Commerce Protocol.
   */
  version: string;
  /**
   * Payment handlers an agent can pay with, keyed by handler name.
   */
  payment_handlers: Record<string, UCPPaymentHandler[]>;
}

/**
 * UCPCardInstrument
 */
export interface UCPCardInstrument {
  /**
   * type
   */
  type?: "card";
}

/**
 * UCPLinkInstrument
 */
export interface UCPLinkInstrument {
  /**
   * type
   */
  type?: "link";
  /**
   * config
   */
  config: UCPStripeBusinessProfile;
}

/**
 * A payment handler, as defined by the Universal Commerce Protocol.
 */
export interface UCPPaymentHandler {
  /**
   * id
   */
  id: string;
  /**
   * version
   */
  version: string;
  /**
   * spec
   */
  spec: string;
  /**
   * schema
   */
  schema: string;
  /**
   * available_instruments
   */
  available_instruments: (UCPCardInstrument | UCPLinkInstrument)[];
  /**
   * config
   */
  config: UCPStripePaymentHandlerConfig;
}

/**
 * UCPStripeBusinessProfile
 */
export interface UCPStripeBusinessProfile {
  /**
   * ID of the Stripe business profile.
   */
  business_profile: string;
}

/**
 * UCPStripePaymentHandlerConfig
 */
export interface UCPStripePaymentHandlerConfig {
  /**
   * ID of the Stripe business profile.
   */
  business_profile: string;
  /**
   * environment
   */
  environment: Environment;
}

/**
 * Unauthorized
 */
export interface Unauthorized {
  /**
   * error
   */
  error: "Unauthorized";
  /**
   * detail
   */
  detail: string;
}

/**
 * UniqueAggregation
 */
export interface UniqueAggregation {
  /**
   * func
   */
  func?: "unique";
  /**
   * property
   */
  property: string;
}

/**
 * UpdateSubscriptionPlanNotAllowed
 */
export interface UpdateSubscriptionPlanNotAllowed {
  /**
   * error
   */
  error: "UpdateSubscriptionPlanNotAllowed";
  /**
   * detail
   */
  detail: string;
}

/**
 * UpdateSubscriptionSeatsNotAllowed
 */
export interface UpdateSubscriptionSeatsNotAllowed {
  /**
   * error
   */
  error: "UpdateSubscriptionSeatsNotAllowed";
  /**
   * detail
   */
  detail: string;
}

/**
 * UpdateSubscriptionUnitsNotAllowed
 */
export interface UpdateSubscriptionUnitsNotAllowed {
  /**
   * error
   */
  error: "UpdateSubscriptionUnitsNotAllowed";
  /**
   * detail
   */
  detail: string;
}

/**
 * An event you created through the ingestion API.
 */
export interface UserEvent {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The timestamp of the event.
   */
  timestamp: string;
  /**
   * The ID of the organization owning the event.
   */
  organization_id: string;
  /**
   * ID of the customer in your Polar organization associated with the event.
   */
  customer_id: string | null;
  /**
   * The customer associated with the event.
   */
  customer: Customer | null;
  /**
   * ID of the customer in your system associated with the event.
   */
  external_customer_id: string | null;
  /**
   * ID of the member within the customer's organization who performed the action inside B2B.
   */
  member_id?: string | null;
  /**
   * ID of the member in your system within the customer's organization who performed the action inside B2B.
   */
  external_member_id?: string | null;
  /**
   * Number of direct child events linked to this event.
   */
  child_count?: number;
  /**
   * The ID of the parent event.
   */
  parent_id?: string | null;
  /**
   * Human readable label of the event type.
   */
  label: string;
  /**
   * The name of the event.
   */
  name: string;
  /**
   * The source of the event. `system` events are created by Polar. `user` events are the one you create through our ingestion API.
   */
  source: "user";
  /**
   * metadata
   */
  metadata: EventMetadataOutput;
}

/**
 * UserInfoOrganization
 */
export interface UserInfoOrganization {
  /**
   * sub
   */
  sub: string;
  /**
   * name
   */
  name?: string | null;
}

/**
 * UserInfoUser
 */
export interface UserInfoUser {
  /**
   * sub
   */
  sub: string;
  /**
   * name
   */
  name?: string | null;
  /**
   * email
   */
  email?: string | null;
  /**
   * email_verified
   */
  email_verified?: boolean | null;
}

/**
 * ValidatedLicenseKey
 */
export interface ValidatedLicenseKey {
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * organization_id
   */
  organization_id: string;
  /**
   * customer_id
   */
  customer_id: string;
  /**
   * customer
   */
  customer: LicenseKeyCustomer;
  /**
   * The ID of the seat member holding this key, if any.
   */
  member_id: string | null;
  /**
   * The seat member holding this key. Set for keys granted through a seat-based product; `null` for keys granted to the customer directly.
   */
  member: LicenseKeyMember | null;
  /**
   * The benefit ID.
   */
  benefit_id: string;
  /**
   * key
   */
  key: string;
  /**
   * display_key
   */
  display_key: string;
  /**
   * status
   */
  status: "granted";
  /**
   * limit_activations
   */
  limit_activations: number | null;
  /**
   * usage
   */
  usage: number;
  /**
   * limit_usage
   */
  limit_usage: number | null;
  /**
   * validations
   */
  validations: number;
  /**
   * last_validated_at
   */
  last_validated_at: string | null;
  /**
   * expires_at
   */
  expires_at: string | null;
  /**
   * The ID of the subscription granting the license key.
   */
  subscription_id: string | null;
  /**
   * The subscription granting the license key, if any.
   */
  subscription: LicenseKeySubscription | null;
  /**
   * The ID of the one-time order granting the license key.
   */
  order_id: string | null;
  /**
   * The one-time order granting the license key, if any.
   */
  order: LicenseKeyOrder | null;
  /**
   * activation
   */
  activation?: LicenseKeyActivationBase | null;
}

/**
 * ValidationError
 */
export interface ValidationError {
  /**
   * loc
   */
  loc: (string | number)[];
  /**
   * msg
   */
  msg: string;
  /**
   * type
   */
  type: string;
  /**
   * input
   */
  input?: unknown;
  /**
   * ctx
   */
  ctx?: Context;
}

/**
 * A webhook delivery for a webhook event.
 */
export interface WebhookDelivery {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Whether the delivery was successful.
   */
  succeeded: boolean;
  /**
   * The HTTP code returned by the URL. `null` if the endpoint was unreachable.
   */
  http_code: number | null;
  /**
   * The response body returned by the URL, or the error message if the endpoint was unreachable.
   */
  response: string | null;
  /**
   * The webhook event sent by this delivery.
   */
  webhook_event: WebhookEvent;
}

/**
 * A webhook endpoint.
 */
export interface WebhookEndpoint {
  /**
   * An ID from your own system to reference this resource. It must be unique within the organization for this type of resource.
   */
  external_id: string | null;
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * The URL where the webhook events will be sent.
   */
  url: string;
  /**
   * An optional name for the webhook endpoint to help organize and identify it.
   */
  name?: string | null;
  /**
   * The API version that'll be used in event payloads.
   */
  api_version: string;
  /**
   * The format of the webhook payload.
   */
  format: WebhookFormat;
  /**
   * The secret used to sign the webhook events.
   */
  secret: string;
  /**
   * The organization ID associated with the webhook endpoint.
   */
  organization_id: string;
  /**
   * The events that will trigger the webhook.
   */
  events: WebhookEventType[];
  /**
   * Whether the webhook endpoint is enabled and will receive events.
   */
  enabled: boolean;
  /**
   * Whether Polar signs deliveries to this endpoint with Standard Webhooks. False means Polar's original HMAC over the UTF-8 bytes of the full secret.
   */
  uses_standard_webhook_signature: boolean;
}

/**
 * Schema to create a webhook endpoint.
 */
export interface WebhookEndpointCreate {
  /**
   * The URL where the webhook events will be sent.
   */
  url: string;
  /**
   * An optional name for the webhook endpoint to help organize and identify it.
   */
  name?: string | null;
  /**
   * The API version that'll be used in event payloads.
   */
  api_version?: ApiVersion;
  /**
   * The format of the webhook payload.
   */
  format: Format;
  /**
   * The events that will trigger the webhook.
   */
  events: WebhookEventType[];
  /**
   * The organization ID associated with the webhook endpoint. **Required unless you use an organization token.**
   */
  organization_id?: string | null;
}

/**
 * Schema to update a webhook endpoint.
 */
export interface WebhookEndpointUpdate {
  /**
   * The URL where the webhook events will be sent.
   */
  url?: string;
  /**
   * An optional name for the webhook endpoint. Set to `null` to clear it.
   */
  name?: string | null;
  /**
   * The API version that'll be used in event payloads.
   */
  api_version?: ApiVersion;
  /**
   * The format of the webhook payload.
   */
  format?: Format;
  /**
   * The events that will trigger the webhook.
   */
  events?: WebhookEventType[];
  /**
   * Whether the webhook endpoint is enabled.
   */
  enabled?: boolean;
}

/**
 * A webhook event.

An event represent something that happened in the system
that should be sent to the webhook endpoint.

It can be delivered multiple times until it's marked as succeeded,
each one creating a new delivery.
 */
export interface WebhookEvent {
  /**
   * Creation timestamp of the object.
   */
  created_at: string;
  /**
   * Last modification timestamp of the object.
   */
  modified_at: string | null;
  /**
   * The ID of the object.
   */
  id: string;
  /**
   * Last HTTP code returned by the URL. `null` if no delviery has been attempted or if the endpoint was unreachable.
   */
  last_http_code?: number | null;
  /**
   * Whether this event was successfully delivered. `null` if no delivery has been attempted.
   */
  succeeded?: boolean | null;
  /**
   * Whether this event was skipped because the webhook endpoint was disabled.
   */
  skipped: boolean;
  /**
   * The API version used in the payload of this event.
   */
  api_version: string;
  /**
   * The payload of the webhook event.
   */
  payload: string | null;
  /**
   * The type of the webhook event.
   */
  type: WebhookEventType;
  /**
   * Whether this event is archived. Archived events can't be redelivered, and the payload is not accessible anymore.
   */
  is_archived: boolean;
}

/**
 * Benefit
 */
export type Benefit =
  | BenefitCustom
  | BenefitDiscord
  | BenefitGitHubRepository
  | BenefitDownloadables
  | BenefitLicenseKeys
  | BenefitMeterCredit
  | BenefitFeatureFlag
  | BenefitSlackSharedChannel;
/**
 * BenefitCreate
 */
export type BenefitCreate =
  | BenefitCustomCreate
  | BenefitDiscordCreate
  | BenefitGitHubRepositoryCreate
  | BenefitDownloadablesCreate
  | BenefitLicenseKeysCreate
  | BenefitMeterCreditCreate
  | BenefitFeatureFlagCreate
  | BenefitSlackSharedChannelCreate;
/**
 * BenefitGrantWebhook
 */
export type BenefitGrantWebhook =
  | BenefitGrantDiscordWebhook
  | BenefitGrantCustomWebhook
  | BenefitGrantGitHubRepositoryWebhook
  | BenefitGrantDownloadablesWebhook
  | BenefitGrantLicenseKeysWebhook
  | BenefitGrantMeterCreditWebhook
  | BenefitGrantFeatureFlagWebhook
  | BenefitGrantSlackSharedChannelWebhook;
/**
 * BenefitPublic
 */
export type BenefitPublic =
  | BenefitCustomPublic
  | BenefitDiscordPublic
  | BenefitGitHubRepositoryPublic
  | BenefitDownloadablesPublic
  | BenefitLicenseKeysPublic
  | BenefitFeatureFlagPublic
  | BenefitSlackSharedChannelPublic
  | BenefitMeterCreditPublic;
/**
 * CheckoutConfirm
 */
export type CheckoutConfirm<R extends References = NoConfig> =
  | CheckoutConfirmStripe<R>
  | CheckoutConfirmSharedPaymentToken<R>;
/**
 * CheckoutCreate
 */
export type CheckoutCreate<R extends References = NoConfig> =
  | CheckoutProductsCreate<R>
  | CheckoutProductsExternalCreate<R>;
/**
 * CheckoutForbiddenError
 */
export type CheckoutForbiddenError =
  | AlreadyActiveSubscriptionError
  | NotOpenCheckout
  | NotPermitted
  | PaymentNotReady
  | TrialAlreadyRedeemed
  | DiscountRedemptionLimitReached;
/**
 * CheckoutPaymentError
 */
export type CheckoutPaymentError = PaymentError | SharedPaymentTokenError;
/**
 * CustomField
 */
export type CustomField =
  | CustomFieldText
  | CustomFieldNumber
  | CustomFieldDate
  | CustomFieldCheckbox
  | CustomFieldSelect;
/**
 * CustomFieldCreate
 */
export type CustomFieldCreate =
  | CustomFieldCreateText
  | CustomFieldCreateNumber
  | CustomFieldCreateDate
  | CustomFieldCreateCheckbox
  | CustomFieldCreateSelect;
/**
 * CustomFieldUpdate
 */
export type CustomFieldUpdate =
  | CustomFieldUpdateText
  | CustomFieldUpdateNumber
  | CustomFieldUpdateDate
  | CustomFieldUpdateCheckbox
  | CustomFieldUpdateSelect;
/**
 * Customer
 */
export type Customer = CustomerIndividual | CustomerTeam;
/**
 * CustomerBenefitGrant
 */
export type CustomerBenefitGrant =
  | CustomerBenefitGrantDiscord
  | CustomerBenefitGrantGitHubRepository
  | CustomerBenefitGrantDownloadables
  | CustomerBenefitGrantLicenseKeys
  | CustomerBenefitGrantCustom
  | CustomerBenefitGrantMeterCredit
  | CustomerBenefitGrantFeatureFlag
  | CustomerBenefitGrantSlackSharedChannel;
/**
 * CustomerBenefitGrantUpdate
 */
export type CustomerBenefitGrantUpdate =
  | CustomerBenefitGrantDiscordUpdate
  | CustomerBenefitGrantGitHubRepositoryUpdate
  | CustomerBenefitGrantDownloadablesUpdate
  | CustomerBenefitGrantLicenseKeysUpdate
  | CustomerBenefitGrantCustomUpdate
  | CustomerBenefitGrantMeterCreditUpdate
  | CustomerBenefitGrantFeatureFlagUpdate
  | CustomerBenefitGrantSlackSharedChannelUpdate;
/**
 * CustomerCreate
 */
export type CustomerCreate = CustomerIndividualCreate | CustomerTeamCreate;
/**
 * CustomerOrderPay
 */
export type CustomerOrderPay =
  | CustomerOrderPayPaymentMethod
  | CustomerOrderPayConfirmationToken
  | CustomerOrderPaySharedPaymentToken
  | CustomerOrderPayWithoutCredentials;
/**
 * CustomerPaymentMethod
 */
export type CustomerPaymentMethod = PaymentMethodCard | PaymentMethodKrCard | PaymentMethodGeneric;
/**
 * CustomerPaymentMethodCreateResponse
 */
export type CustomerPaymentMethodCreateResponse =
  | CustomerPaymentMethodCreateSucceededResponse
  | CustomerPaymentMethodCreateRequiresActionResponse;
/**
 * CustomerState
 */
export type CustomerState = CustomerStateIndividual | CustomerStateTeam;
/**
 * CustomerSubscriptionUpdate
 */
export type CustomerSubscriptionUpdate =
  | CustomerSubscriptionUpdateProduct
  | CustomerSubscriptionUpdateSeats
  | CustomerSubscriptionUpdateUnits
  | CustomerSubscriptionCancel
  | CustomerSubscriptionPause
  | CustomerSubscriptionResume
  | CustomerSubscriptionUpdateClear;
/**
 * Discount
 */
export type Discount =
  | DiscountFixedOnceForeverDuration
  | DiscountFixedRepeatDuration
  | DiscountPercentageOnceForeverDuration
  | DiscountPercentageRepeatDuration;
/**
 * DiscountCreate
 */
export type DiscountCreate = DiscountFixedCreate | DiscountPercentageCreate;
/**
 * Event
 */
export type Event = SystemEvent | UserEvent;
/**
 * FileCreate
 */
export type FileCreate =
  | DownloadableFileCreate
  | ProductMediaFileCreate
  | OrganizationAvatarFileCreate
  | SupportCaseAttachmentFileCreate;
/**
 * FileRead
 */
export type FileRead =
  | DownloadableFileRead
  | ProductMediaFileRead
  | OrganizationAvatarFileRead
  | SupportCaseAttachmentFileRead;
/**
 * MetadataQuery
 */
export type MetadataQuery = Record<
  string,
  string | number | boolean | string[] | number[] | boolean[]
> | null;
/**
 * Payment
 */
export type Payment = CardPayment | KrCardPayment | GenericPayment;
/**
 * PaymentMethod
 */
export type PaymentMethod =
  | CustomerPaymentMethodCard
  | CustomerPaymentMethodKrCard
  | CustomerPaymentMethodGeneric;
/**
 * ProductCreate
 */
export type ProductCreate = ProductCreateRecurring | ProductCreateOneTime;
/**
 * ProductPrice
 */
export type ProductPrice =
  | ProductPriceFixed
  | ProductPriceCustom
  | ProductPriceSeatBased
  | ProductPriceUnitBased
  | ProductPriceMeteredUnit
  | ProductPriceMeteredTiers;
/**
 * SubscriptionUpdate
 */
export type SubscriptionUpdate<R extends References = NoConfig> =
  | SubscriptionUpdateBase<R>
  | SubscriptionUpdateSeats
  | SubscriptionUpdateUnits
  | SubscriptionUpdateBillingPeriod
  | SubscriptionCancel
  | SubscriptionRevoke
  | SubscriptionPause
  | SubscriptionResume
  | SubscriptionUpdateClear;
/**
 * SystemEvent
 */
export type SystemEvent =
  | MeterCreditEvent
  | MeterResetEvent
  | BenefitGrantedEvent
  | BenefitCycledEvent
  | BenefitUpdatedEvent
  | BenefitRevokedEvent
  | BenefitManuallyGrantedEvent
  | BenefitManuallyRevokedEvent
  | BenefitUnrevokedEvent
  | SubscriptionCreatedEvent
  | SubscriptionUpdatedEvent
  | SubscriptionCycledEvent
  | SubscriptionCanceledEvent
  | SubscriptionRevokedEvent
  | SubscriptionPastDueEvent
  | SubscriptionReactivatedEvent
  | SubscriptionReinstatedEvent
  | SubscriptionPausedEvent
  | SubscriptionResumedEvent
  | SubscriptionMigratedEvent
  | SubscriptionUncanceledEvent
  | SubscriptionProductUpdatedEvent
  | SubscriptionSeatsUpdatedEvent
  | SubscriptionUnitsUpdatedEvent
  | SubscriptionBillingPeriodUpdatedEvent
  | SubscriptionUpdateClearedEvent
  | OrderPaidEvent
  | OrderRefundedEvent
  | OrderVoidedEvent
  | OrderUnvoidedEvent
  | CheckoutCreatedEvent
  | CustomerCreatedEvent
  | CustomerUpdatedEvent
  | CustomerDeletedEvent
  | BalanceOrderEvent
  | BalanceCreditOrderEvent
  | BalanceRefundEvent
  | BalanceRefundReversalEvent
  | BalanceDisputeEvent
  | BalanceDisputeReversalEvent;
