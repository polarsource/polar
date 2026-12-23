import dataclasses
import hashlib
import string
import time
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

import sqlalchemy as sa
from alembic_utils.pg_function import PGFunction
from alembic_utils.pg_trigger import PGTrigger
from alembic_utils.replaceable_entity import register_entities
from sqlalchemy import (
    TIMESTAMP,
    Boolean,
    Column,
    ColumnElement,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from polar.config import settings
from polar.kit.address import Address, AddressType
from polar.kit.db.models import RecordModel
from polar.kit.encryption import EncryptedString
from polar.kit.metadata import MetadataMixin
from polar.models.email_lookup import email_lookup_index
from polar.tax.tax_id import TaxID, TaxIDType

if TYPE_CHECKING:
    from .benefit_grant import BenefitGrant
    from .customer_meter import CustomerMeter
    from .member import Member
    from .organization import Organization
    from .payment_method import PaymentMethod
    from .subscription import Subscription


def short_id_to_base26(short_id: int) -> str:
    """Convert a numeric short_id to an 8-character base-26 string (A-Z)."""
    chars = string.ascii_uppercase
    result = ""
    num = short_id

    # Convert to base-26
    while num > 0:
        result = chars[num % 26] + result
        num = num // 26

    # Pad with 'A' to ensure 8 characters
    return result.rjust(8, "A")


class CustomerOAuthPlatform(StrEnum):
    github = "github"
    discord = "discord"

    def get_account_key(self, account_id: str) -> str:
        return f"{self.value}:{account_id}"

    @classmethod
    def parse_account_key(cls, account_key: str) -> tuple["CustomerOAuthPlatform", str]:
        platform, account_id = account_key.split(":", 1)
        return cls(platform), account_id

    def get_account_id(self, data: dict[str, Any]) -> str:
        if self == CustomerOAuthPlatform.github:
            return str(data["id"])
        if self == CustomerOAuthPlatform.discord:
            return str(data["id"])
        raise NotImplementedError()

    def get_account_username(self, data: dict[str, Any]) -> str:
        if self == CustomerOAuthPlatform.github:
            return data["login"]
        if self == CustomerOAuthPlatform.discord:
            return data["username"]
        raise NotImplementedError()

    @property
    def keeps_tokens(self) -> bool:
        return self == CustomerOAuthPlatform.discord


@dataclasses.dataclass
class CustomerOAuthAccount:
    account_id: str
    access_token: str | None = None
    account_username: str | None = None
    expires_at: int | None = None
    refresh_token: str | None = None
    refresh_token_expires_at: int | None = None

    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return time.time() > self.expires_at


OAUTH_ACCOUNT_TOKEN_FIELDS = ("access_token", "refresh_token")


def _oauth_account_token_context(
    table: str, account_key: str, field: str
) -> dict[str, str]:
    return {"table": table, "column": f"oauth_accounts.{field}", "account": account_key}


async def encrypt_oauth_account(
    table: str,
    owner_id: UUID,
    oauth_account: CustomerOAuthAccount,
    platform: CustomerOAuthPlatform,
) -> dict[str, Any]:
    data = dataclasses.asdict(oauth_account)
    tokens = {field: data.pop(field) for field in OAUTH_ACCOUNT_TOKEN_FIELDS}
    if not platform.keeps_tokens:
        return data
    account_key = platform.get_account_key(oauth_account.account_id)
    for field, token in tokens.items():
        if token is None:
            continue
        encrypted = await EncryptedString.encrypt(
            token,
            context={
                **_oauth_account_token_context(table, account_key, field),
                "id": str(owner_id),
            },
        )
        data[f"{field}_encrypted"] = encrypted.encrypted_value
    return data


async def decrypt_oauth_account(
    table: str, owner_id: UUID, account_key: str, data: dict[str, Any]
) -> CustomerOAuthAccount:
    data = dict(data)
    for field in OAUTH_ACCOUNT_TOKEN_FIELDS:
        data.pop(field, None)
        encrypted = data.pop(f"{field}_encrypted", None)
        if encrypted is None:
            continue
        data[field] = await EncryptedString(
            encrypted, _oauth_account_token_context(table, account_key, field)
        ).decrypt(id=str(owner_id))
    return CustomerOAuthAccount(**data)


class CustomerType(StrEnum):
    individual = "individual"
    team = "team"


EXTERNAL_ID_METADATA_KEY = "__external_id"  # Metadata key holding the original external ID of a deleted customer


def _avatar_url_for_email(email: str) -> str:
    domain = email.split("@")[-1].lower()

    if (
        not settings.LOGO_DEV_PUBLISHABLE_KEY
        or domain in settings.PERSONAL_EMAIL_DOMAINS
    ):
        email_hash = hashlib.sha256(email.lower().encode()).hexdigest()
        return f"https://www.gravatar.com/avatar/{email_hash}?d=404"

    return f"https://img.logo.dev/{domain}?size=64&retina=true&token={settings.LOGO_DEV_PUBLISHABLE_KEY}&fallback=404"


class Customer(MetadataMixin, RecordModel):
    __tablename__ = "customers"
    __table_args__ = (
        email_lookup_index("ix_customers_email_lookup", "email"),
        Index(
            "ix_customers_email_not_null",
            func.lower(Column("email")),
            "deleted_at",
            postgresql_where=text("email IS NOT NULL"),
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_customers_organization_id_email_not_null",
            "organization_id",
            func.lower(Column("email")),
            "deleted_at",
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
            postgresql_nulls_not_distinct=True,
        ),
        Index(
            "ix_customers_external_id_pattern",
            "external_id",
            postgresql_ops={"external_id": "text_pattern_ops"},
        ),
        Index(
            "ix_customers_search_vector",
            "search_vector",
            postgresql_using="gin",
        ),
        Index(
            "ix_customers_email_trgm",
            "email",
            postgresql_using="gin",
            postgresql_ops={"email": "gin_trgm_ops"},
        ),
        Index(
            "ix_customers_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index(
            "ix_customers_billing_name_trgm",
            "billing_name",
            postgresql_using="gin",
            postgresql_ops={"billing_name": "gin_trgm_ops"},
        ),
        Index(
            "ix_customers_external_id_trgm",
            "external_id",
            postgresql_using="gin",
            postgresql_ops={"external_id": "gin_trgm_ops"},
        ),
        Index(
            "ix_customers_deleted_at_id",
            "deleted_at",
            "id",
            postgresql_where=text("deleted_at IS NOT NULL"),
        ),
        UniqueConstraint("organization_id", "external_id"),
        UniqueConstraint("organization_id", "short_id"),
    )
    short_id_sequence = sa.Sequence("customer_short_id_seq", start=1)

    search_vector: Mapped[str] = mapped_column(TSVECTOR, nullable=True, deferred=True)

    external_id: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    short_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        nullable=False,
        index=True,
        server_default=sa.text("generate_customer_short_id()"),
    )
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stripe_customer_id: Mapped[str | None] = mapped_column(
        String, nullable=True, default=None, unique=False
    )

    name: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    locale: Mapped[str | None] = mapped_column(String, nullable=True)
    _billing_name: Mapped[str | None] = mapped_column(
        "billing_name", String, nullable=True, default=None
    )
    billing_address: Mapped[Address | None] = mapped_column(
        AddressType, nullable=True, default=None
    )
    tax_id: Mapped[TaxID | None] = mapped_column(TaxIDType, nullable=True, default=None)

    _oauth_accounts: Mapped[dict[str, dict[str, Any]]] = mapped_column(
        "oauth_accounts", JSONB, nullable=False, default=dict
    )

    _legacy_user_id: Mapped[UUID | None] = mapped_column(
        "legacy_user_id",
        Uuid,
        ForeignKey("users.id", ondelete="set null"),
        nullable=True,
    )
    """
    Before implementing customers, every customer was a user. This field is used to
    keep track of the user that originated this customer.

    It helps us keep backwards compatibility with integrations that used the user ID as
    reference to the customer.

    For new customers, this field will be null.
    """

    first_user_event_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None
    )
    """
    Timestamp of the earliest `user` event attributed to this customer.

    Events can carry an `external_customer_id` before the customer exists, so this can
    predate `created_at`. Null when the organization never ingested an event for them.
    """

    meters_dirtied_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None, index=True, deferred=True
    )
    meters_updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True, default=None, index=True, deferred=True
    )

    invoice_next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    receipt_next_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    credit_note_next_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("organizations.id", ondelete="cascade"),
        nullable=False,
        index=True,
    )

    """
    This field is used to differentiate between individual and team customers. Individual
    are those who have purchased only B2C products. Team are those who have purchased
    a seat-based product. Individual customers can transition to a team customer by
    purchasing a seat-based product. This transition is only one-way.
    """
    type: Mapped[CustomerType] = mapped_column(
        String,
        nullable=False,
        default=CustomerType.individual,
    )

    @declared_attr
    def organization(cls) -> Mapped["Organization"]:
        return relationship("Organization", lazy="raise")

    @declared_attr
    def payment_methods(cls) -> Mapped[list["PaymentMethod"]]:
        return relationship(
            "PaymentMethod",
            lazy="raise",
            back_populates="customer",
            cascade="all, delete-orphan",
            foreign_keys="[PaymentMethod.customer_id]",
        )

    @declared_attr
    def members(cls) -> Mapped[list["Member"]]:
        return relationship(
            "Member",
            lazy="raise",
            back_populates="customer",
            cascade="all, delete-orphan",
        )

    @declared_attr
    def owner(cls) -> Mapped["Member | None"]:
        # Always loaded: the owner member is needed wherever we resolve a team
        # customer's billing identity. `viewonly` + `overlaps="members"` because
        # this re-maps the same `Member.customer_id` rows the writable `members`
        # relationship owns (which carries the delete-orphan cascade — `owner`
        # must never touch it). Filtered to a single active owner via `uselist`.
        return relationship(
            "Member",
            lazy="selectin",
            viewonly=True,
            uselist=False,
            primaryjoin=(
                "and_("
                "Customer.id == Member.customer_id, "
                "Member.role == 'owner', "
                "Member.deleted_at.is_(None)"
                ")"
            ),
            overlaps="members",
        )

    default_payment_method_id: Mapped[UUID | None] = mapped_column(
        "default_payment_method_id",
        Uuid,
        ForeignKey("payment_methods.id", ondelete="set null"),
        nullable=True,
        index=True,
    )

    @declared_attr
    def default_payment_method(cls) -> Mapped["PaymentMethod | None"]:
        return relationship(
            "PaymentMethod",
            lazy="raise",
            uselist=False,
            foreign_keys=[cls.default_payment_method_id],  # type: ignore
        )

    @hybrid_property
    def can_authenticate(self) -> bool:
        return not self.is_deleted

    @can_authenticate.inplace.expression
    @classmethod
    def _can_authenticate_expression(cls) -> ColumnElement[bool]:
        return ~cls.is_deleted

    async def get_oauth_account(
        self, account_id: str, platform: CustomerOAuthPlatform
    ) -> CustomerOAuthAccount | None:
        account_key = platform.get_account_key(account_id)
        oauth_account_data = self._oauth_accounts.get(account_key)
        if oauth_account_data is None:
            return None

        return await decrypt_oauth_account(
            self.__tablename__, self.id, account_key, oauth_account_data
        )

    async def set_oauth_account(
        self, oauth_account: CustomerOAuthAccount, platform: CustomerOAuthPlatform
    ) -> None:
        if self.id is None:
            self.id = self.generate_id()
        account_key = platform.get_account_key(oauth_account.account_id)
        self._oauth_accounts = {
            **self._oauth_accounts,
            account_key: await encrypt_oauth_account(
                self.__tablename__, self.id, oauth_account, platform
            ),
        }

    def remove_oauth_account(
        self, account_id: str, platform: CustomerOAuthPlatform
    ) -> None:
        account_key = platform.get_account_key(account_id)
        self._oauth_accounts = {
            k: v for k, v in self._oauth_accounts.items() if k != account_key
        }

    @property
    def oauth_accounts(self) -> dict[str, Any]:
        return self._oauth_accounts

    @property
    def short_id_str(self) -> str:
        """Get the base-26 string representation of the short_id."""
        return short_id_to_base26(self.short_id)

    @property
    def legacy_user_id(self) -> UUID:
        return self._legacy_user_id or self.id

    @property
    def avatar_url(self) -> str | None:
        email = self.email or (self.owner.email if self.owner else None)
        return _avatar_url_for_email(email) if email else None

    @property
    def display_name(self) -> str:
        """Human-readable display name: name, email, or 'Team Customer'."""
        return self.name or self.email or "Team Customer"

    @property
    def display_email(self) -> str:
        """Email for display purposes: email, name, or 'Team Customer'."""
        return self.email or self.name or "Team Customer"

    @property
    def legacy_user_public_name(self) -> str:
        if self.name:
            return self.name[0]
        if self.email:
            return self.email[0]
        return "?"

    @property
    def active_subscriptions(self) -> Sequence["Subscription"] | None:
        return getattr(self, "_active_subscriptions", None)

    @active_subscriptions.setter
    def active_subscriptions(self, value: Sequence["Subscription"]) -> None:
        self._active_subscriptions = value

    @property
    def granted_benefits(self) -> Sequence["BenefitGrant"] | None:
        return getattr(self, "_granted_benefits", None)

    @granted_benefits.setter
    def granted_benefits(self, value: Sequence["BenefitGrant"]) -> None:
        self._granted_benefits = value

    @property
    def active_meters(self) -> Sequence["CustomerMeter"] | None:
        return getattr(self, "_active_meters", None)

    @active_meters.setter
    def active_meters(self, value: Sequence["CustomerMeter"]) -> None:
        self._active_meters = value

    @property
    def billing_name(self) -> str | None:
        return self._billing_name or self.name

    @billing_name.setter
    def billing_name(self, value: str | None) -> None:
        self._billing_name = value

    @property
    def actual_billing_name(self) -> str | None:
        return self._billing_name

    @property
    def saved_external_id(self) -> str | None:
        if self.external_id is not None:
            return self.external_id
        # We clear the external ID for soft-deleted customers,
        # but keep it in metadata
        return self.user_metadata.get(EXTERNAL_ID_METADATA_KEY)


# ID generation algorithm based on https://instagram-engineering.com/sharding-ids-at-instagram-1cf5a71e5a5c
generate_customer_short_id_function = PGFunction(
    schema="public",
    signature="generate_customer_short_id(creation_timestamp TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp())",
    definition="""
    RETURNS bigint AS $$
    DECLARE
        our_epoch bigint := 1672531200000; -- 2023-01-01 in milliseconds
        seq_id bigint;
        now_millis bigint;
        result bigint;
    BEGIN
        -- Get sequence number modulo 1024 (10 bits)
        SELECT nextval('customer_short_id_seq') % 1024 INTO seq_id;

        -- Use provided timestamp (defaults to clock_timestamp())
        SELECT FLOOR(EXTRACT(EPOCH FROM creation_timestamp) * 1000) INTO now_millis;

        -- 42 bits timestamp (milliseconds) | 10 bits sequence = 52 bits total
        -- Capacity: 1,024 IDs per millisecond (over 1 million per second)
        -- Combine: (timestamp - epoch) << 10 | sequence
        result := (now_millis - our_epoch) << 10;
        result := result | seq_id;

        RETURN result;
    END;
    $$ LANGUAGE plpgsql;
    """,
)


customers_search_vector_update_function = PGFunction(
    schema="public",
    signature="customers_search_vector_update()",
    definition="""
    RETURNS trigger AS $$
    BEGIN
        NEW.search_vector :=
            setweight(to_tsvector('simple', coalesce(NEW.name, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(NEW.email, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(
                regexp_replace(NEW.email, '[@._-]', ' ', 'g'), ''
            )), 'B');
        RETURN NEW;
    END
    $$ LANGUAGE plpgsql;
    """,
)

customers_search_vector_trigger = PGTrigger(
    schema="public",
    signature="customers_search_vector_trigger",
    on_entity="customers",
    definition="""
    BEFORE INSERT OR UPDATE ON customers
    FOR EACH ROW EXECUTE FUNCTION customers_search_vector_update();
    """,
)

register_entities(
    (
        generate_customer_short_id_function,
        customers_search_vector_update_function,
        customers_search_vector_trigger,
    )
)
