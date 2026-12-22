import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from polar.config import settings
from polar.models import Model

# Columns removed from the models but still in the database until dropped by hand.
UNMAPPED_COLUMNS: set[tuple[str, str]] = {
    ("authentication_sessions", "authentication_method_references"),
    ("authentication_sessions", "step"),
    ("authentication_sessions", "used_factors"),
    ("backoffice_authentication_sessions", "authentication_method_references"),
    ("backoffice_authentication_sessions", "step"),
    ("backoffice_authentication_sessions", "used_factors"),
    ("customer_session_authentication_sessions", "authentication_method_references"),
    ("customer_session_authentication_sessions", "step"),
    ("customer_session_authentication_sessions", "used_factors"),
    ("discounts", "external_id"),
    ("member_sessions", "proof_nonce"),
    ("member_sessions", "proof_expires_at"),
}
# Tables whose model is gone but which are dropped in a later migration, once
# no running code uses them.
UNMAPPED_TABLES: set[str] = {"subscription_bulk_updates"}


def include_object(object, name, type_, reflected, compare_to):
    if type_ == "table" and name in UNMAPPED_TABLES:
        return False
    if type_ == "index" and object.table.name in UNMAPPED_TABLES:
        return False
    if type_ == "column" and (object.table.name, name) in UNMAPPED_COLUMNS:
        return False
    if (
        type_ == "index"
        and reflected
        and compare_to is None
        and any(
            (object.table.name, column.name) in UNMAPPED_COLUMNS
            for column in object.columns
        )
    ):
        return False
    if (
        type_ == "index"
        and reflected
        and compare_to is None
        and object.table.name == "events"
        and name.startswith("ix_events_meter_")
    ):
        return False
    # Exclude tables/indexes marked with skip_autogenerate
    return not (
        type_ in ("table", "index")
        and hasattr(object, "info")
        and object.info.get("skip_autogenerate")
    )


# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = Model.metadata

config.set_main_option(
    "sqlalchemy.url",
    # config.attributes["sqlalchemy.url"] is set by the test suite to target the worker
    # database; fall back to the settings URL for normal CLI usage.
    # Escape %-encoding signs to avoid Alembic treating them as interpolation markers.
    config.attributes.get(
        "sqlalchemy.url", settings.get_postgres_migration_dsn("asyncpg")
    ).replace("%", "%%"),
)

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    configuration = config.get_section(config.config_ini_section)
    if not configuration:
        raise ValueError("No Alembic config found")

    sslmode = settings.postgres_sslmode
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
        connect_args={"ssl": sslmode} if sslmode else {},
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
