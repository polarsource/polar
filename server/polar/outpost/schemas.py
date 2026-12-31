import base64
import typing
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from pydantic import (
    UUID4,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    model_validator,
)

from polar.kit.metadata import MetadataOutputMixin
from polar.kit.schemas import Schema
from polar.meter.aggregation import Aggregation
from polar.meter.filter import Filter
from polar.models.reducer import ReducerKind


def encode_unique_hashes(hashes: Sequence[uuid.UUID]) -> str:
    return base64.b64encode(b"".join(h.bytes for h in hashes)).decode("ascii")


def to_epoch_microseconds(value: datetime) -> int:
    # round absorbs the float error of timestamp()
    return round(value.timestamp() * 1_000_000)


def from_epoch_microseconds(value: typing.Any) -> typing.Any:
    if isinstance(value, int):
        try:
            return datetime.fromtimestamp(value / 1_000_000, UTC)
        except (OverflowError, OSError) as e:
            raise ValueError("Timestamp out of range") from e
    return value


# Microseconds since the Unix epoch, so clients compare integers.
type EpochMicroseconds = typing.Annotated[
    datetime,
    BeforeValidator(from_epoch_microseconds),
    PlainSerializer(to_epoch_microseconds, return_type=int),
]

CONFIRM_MAX_IDS = 1000
CONFIRM_MAX_BUCKETS = 100
METER_USAGE_MAX_IDENTITIES = 500


class MeterUsageIdentityBase(Schema):
    reducer_id: UUID4


class CustomerMeterUsageIdentity(MeterUsageIdentityBase):
    customer_id: UUID4


class ExternalCustomerMeterUsageIdentity(MeterUsageIdentityBase):
    external_customer_id: str


type MeterUsageIdentity = (
    CustomerMeterUsageIdentity | ExternalCustomerMeterUsageIdentity
)


class MeterUsageRequest(Schema):
    identities: list[MeterUsageIdentity] = Field(
        min_length=1, max_length=METER_USAGE_MAX_IDENTITIES
    )


class CustomerBenefitGrantsIdentity(Schema):
    customer_id: UUID4


class ExternalCustomerBenefitGrantsIdentity(Schema):
    external_customer_id: str


type BenefitGrantsIdentity = (
    CustomerBenefitGrantsIdentity | ExternalCustomerBenefitGrantsIdentity
)


class BenefitGrantsRequest(Schema):
    identities: list[BenefitGrantsIdentity] = Field(
        min_length=1, max_length=METER_USAGE_MAX_IDENTITIES
    )


class ConfirmRequestBase(Schema):
    reducer_id: UUID4
    bucket_start: EpochMicroseconds
    ids: list[str] = Field(max_length=CONFIRM_MAX_IDS)


class CustomerConfirmRequest(ConfirmRequestBase):
    customer_id: UUID4


class ExternalCustomerConfirmRequest(ConfirmRequestBase):
    external_customer_id: str


class ConfirmBucket(Schema):
    bucket_start: EpochMicroseconds
    ids: list[str]


class ConfirmBucketRequest(Schema):
    bucket_start: EpochMicroseconds
    ids: list[str] = Field(min_length=1, max_length=CONFIRM_MAX_IDS)


class BucketsConfirmRequestBase(Schema):
    reducer_id: UUID4
    buckets: list[ConfirmBucketRequest] = Field(
        min_length=1, max_length=CONFIRM_MAX_BUCKETS
    )

    @model_validator(mode="after")
    def validate_total_ids(self) -> typing.Self:
        if sum(len(bucket.ids) for bucket in self.buckets) > CONFIRM_MAX_IDS:
            raise ValueError(f"At most {CONFIRM_MAX_IDS} ids can be confirmed at once")
        return self


class CustomerBucketsConfirmRequest(BucketsConfirmRequestBase):
    customer_id: UUID4


class ExternalCustomerBucketsConfirmRequest(BucketsConfirmRequestBase):
    external_customer_id: str


type ConfirmRequest = CustomerConfirmRequest | ExternalCustomerConfirmRequest
type AnyConfirmRequest = (
    ConfirmRequest
    | CustomerBucketsConfirmRequest
    | ExternalCustomerBucketsConfirmRequest
)


class ConfigurationMeter(Schema):
    id: UUID4
    external_id: str | None
    # The meter's versions share its external ID: one only is current.
    is_current: bool


class ConfigurationReducer(Schema):
    id: UUID4
    kind: ReducerKind
    filter: Filter
    aggregation: Aggregation
    meters: list[ConfigurationMeter]


class ConfigurationBenefit(MetadataOutputMixin, Schema):
    id: UUID4
    # Shared by every version of the benefit.
    external_id: str | None


class Configuration(Schema):
    organization_id: UUID4
    reducers: list[ConfigurationReducer]
    # Every version: a customer can hold an older one.
    benefits: list[ConfigurationBenefit]


class Snapshot(Schema):
    reducer_id: UUID4
    # The bucket identity as events carry it: a customer can have several.
    customer_id: UUID4 | None
    external_customer_id: str | None
    customer_exists: bool
    # The reducer's meter is the version of its external ID the customer is billed
    # on. None billed: the current version counts.
    is_billed: bool
    # Database time of the read: keep the payload with the highest version.
    version: EpochMicroseconds
    # Usage before this is Polar's; Outpost counts its own from there on.
    cold_until: EpochMicroseconds
    count: int
    sum: float
    min: float | None
    max: float | None
    # Base64-encoded concatenated sorted 16-byte hashes for unique reducers, null otherwise.
    unique_hashes: str | None
    # The latest value and its event's timestamp for last reducers, null otherwise.
    last: float | None
    last_at: EpochMicroseconds | None


class GrantedBenefit(Schema):
    id: UUID4
    # Shared by every version of the benefit.
    external_id: str | None
    # The seat holder the benefit is granted to; null for the whole customer.
    member_id: UUID4 | None
    external_member_id: str | None


class GrantsSnapshot(Schema):
    customer_id: UUID4 | None
    external_customer_id: str | None
    customer_exists: bool
    # Database time of the read: keep the payload with the highest version.
    version: EpochMicroseconds
    # Every benefit granted to the customer, never a delta.
    benefits: list[GrantedBenefit]


class Confirmation(Schema):
    reducer_id: UUID4
    customer_id: UUID4 | None
    external_customer_id: str | None
    bucket_start: EpochMicroseconds
    # The requested ids the snapshot counts; the rest stay pending.
    ids: list[str]
    # Read in the same transaction as the ids, so the two agree.
    snapshot: Snapshot


class BucketsConfirmation(Schema):
    reducer_id: UUID4
    customer_id: UUID4 | None
    external_customer_id: str | None
    buckets: list[ConfirmBucket]
    # Read in the same transaction as the ids, so the two agree.
    snapshot: Snapshot


class Changes(Schema):
    model_config = ConfigDict(use_attribute_docstrings=True)

    changes: list[Snapshot]
    """A snapshot of each customer and reducer that changed since the cursor."""
    grants: list[GrantsSnapshot]
    """The granted benefits of each customer whose grants changed since the cursor."""
    cursor: str
    """Pull the next changes after this one."""
    has_more: bool
    """The page is full: pull again from the cursor right away."""
    reset: bool
    """Changes were missed: every snapshot the client holds may be stale. The client
    keeps serving them, and fetches each customer again at its next read."""
    configuration_changed: bool
    """The organization's reducers changed: fetch the configuration again."""
    next_poll_in: int
    """Seconds until the next pull."""
