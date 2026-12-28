from typing import Any, Literal

import pytest
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.engine import make_url

from polar.config import Settings, settings


def build_dsn(
    driver: Literal["asyncpg", "psycopg"],
    *,
    fallback_host: str | None = "fallback.example.com",
    fallback_port: int | None = 5432,
) -> str:
    return settings._build_postgres_dsn(
        driver,
        username="polar",
        password="s3cret",
        host="primary.example.com",
        port=6432,
        database="polar",
        fallback_host=fallback_host,
        fallback_port=fallback_port,
    )


def get_connect_args(dsn: str) -> dict[str, Any]:
    url = make_url(dsn)
    dialect = (
        PGDialect_asyncpg()
        if url.drivername.endswith("asyncpg")
        else PGDialect_psycopg()
    )
    _, connect_args = dialect.create_connect_args(url)
    return connect_args


class TestBuildPostgresDsn:
    def test_no_fallback(self) -> None:
        dsn = build_dsn("asyncpg", fallback_host=None, fallback_port=None)

        assert dsn == "postgresql+asyncpg://polar:s3cret@primary.example.com:6432/polar"

    @pytest.mark.parametrize(
        "password",
        ["abc/123XYZ", "p@ss/w0rd"],
    )
    @pytest.mark.parametrize("driver", ["asyncpg", "psycopg"])
    def test_no_fallback_password_with_reserved_chars(
        self, driver: Literal["asyncpg", "psycopg"], password: str
    ) -> None:
        dsn = settings._build_postgres_dsn(
            driver,
            username="polar",
            password=password,
            host="primary.example.com",
            port=6432,
            database="polar",
            fallback_host=None,
            fallback_port=None,
        )
        connect_args = get_connect_args(dsn)

        assert connect_args["password"] == password
        assert connect_args["host"] == "primary.example.com"
        database_key = "database" if driver == "asyncpg" else "dbname"
        assert connect_args[database_key] == "polar"

    def test_fallback_asyncpg(self) -> None:
        connect_args = get_connect_args(build_dsn("asyncpg"))

        assert connect_args["host"] == ["primary.example.com", "fallback.example.com"]
        assert connect_args["port"] == [6432, 5432]
        assert connect_args["password"] == "s3cret"

    def test_fallback_psycopg(self) -> None:
        connect_args = get_connect_args(build_dsn("psycopg"))

        assert connect_args["host"] == "primary.example.com,fallback.example.com"
        assert connect_args["port"] == "6432,5432"
        assert connect_args["password"] == "s3cret"

    def test_fallback_port_defaults_to_primary_port(self) -> None:
        connect_args = get_connect_args(build_dsn("asyncpg", fallback_port=None))

        assert connect_args["port"] == [6432, 6432]


class TestPostgresSSLMode:
    def test_url_sslmode_is_kept(self) -> None:
        url_settings = Settings(
            POSTGRES_URL_NON_POOLING="postgres://u:p@db.example.com/polar?sslmode=verify-full"
        )

        assert url_settings.postgres_sslmode == "verify-full"

    def test_url_unknown_sslmode(self) -> None:
        with pytest.raises(ValueError, match="unknown sslmode"):
            Settings(
                POSTGRES_URL_NON_POOLING="postgres://u:p@db.example.com/polar?sslmode=verify"
            )

    def test_ssl_flag_requires_tls(self) -> None:
        assert Settings(POSTGRES_SSL=True).postgres_sslmode == "require"

    def test_sslmode_wins_over_ssl_flag(self) -> None:
        assert (
            Settings(POSTGRES_SSL=True, POSTGRES_SSLMODE="verify-full").postgres_sslmode
            == "verify-full"
        )


class TestGetPostgresMigrationDsn:
    def test_defaults_to_app_role(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "POSTGRES_MIGRATION_USER", None)

        assert settings.get_postgres_migration_dsn(
            "asyncpg"
        ) == settings.get_postgres_dsn("asyncpg")

    def test_migration_role(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "POSTGRES_MIGRATION_USER", "migrator")
        monkeypatch.setattr(settings, "POSTGRES_MIGRATION_PWD", "m1grat0r")

        url = make_url(settings.get_postgres_migration_dsn("asyncpg"))

        assert url.username == "migrator"
        assert url.password == "m1grat0r"
        assert url.host == settings.POSTGRES_HOST
        assert url.database == settings.POSTGRES_DATABASE


class TestGetCustomerPortalUrlOverride:
    def test_no_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "CUSTOMER_PORTAL_URL_OVERRIDES", {})

        assert settings.get_customer_portal_url_override("org_id", "product_id") is None

    def test_organization_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            settings,
            "CUSTOMER_PORTAL_URL_OVERRIDES",
            {"org_id": "https://example.com/portal"},
        )

        assert (
            settings.get_customer_portal_url_override("org_id", "product_id")
            == "https://example.com/portal"
        )

    def test_product_override(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            settings,
            "CUSTOMER_PORTAL_URL_OVERRIDES",
            {"org_id": {"product_id": "https://example.com/product-portal"}},
        )

        assert (
            settings.get_customer_portal_url_override("org_id", "product_id")
            == "https://example.com/product-portal"
        )

    def test_product_not_in_organization_override(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            settings,
            "CUSTOMER_PORTAL_URL_OVERRIDES",
            {"org_id": {"product_id": "https://example.com/product-portal"}},
        )

        assert (
            settings.get_customer_portal_url_override("org_id", "other_product_id")
            is None
        )
