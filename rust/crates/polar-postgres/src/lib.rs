//! Polar helpers to work with PostgreSQL.

pub mod testing;

pub use deadpool_postgres::Pool;
pub use deadpool_postgres::SslMode;
pub use deadpool_postgres::Transaction;

/// An error while setting up the PostgreSQL pool.
#[derive(Debug, thiserror::Error)]
pub enum ConnectError {
    /// The TLS connector could not be initialized.
    #[error("failed to initialize the TLS connector")]
    TlsSetup(#[from] native_tls::Error),

    /// Deadpool could not create the pool from the supplied configuration.
    #[error("failed to create the PostgreSQL pool")]
    Create(#[from] deadpool_postgres::CreatePoolError),

    /// The PostgreSQL connection could not be established.
    #[error("failed to connect to PostgreSQL")]
    Connect(#[from] deadpool_postgres::PoolError),
}

/// A PostgreSQL transaction error.
#[derive(Debug, thiserror::Error)]
pub enum TransactionError {
    /// An error while acquiring a PostgreSQL connection from the pool.
    #[error("failed to acquire PostgreSQL connection from the pool")]
    Acquire(#[from] deadpool_postgres::PoolError),

    /// An error while executing a PostgreSQL query.
    #[error("failed to execute PostgreSQL query")]
    Query(#[from] tokio_postgres::Error),
}

/// Creates a PostgreSQL connection pool that requires TLS.
///
/// A first connection is established to verify that the database is reachable and the credentials are valid.
///
/// # Errors
///
/// Returns [`ConnectError`] if TLS setup, pool creation fails or the first connection cannot be established.
pub async fn connect(
    host: &str,
    user: &str,
    password: &str,
    dbname: &str,
    port: u16,
    application_name: &str,
    ssl_mode: SslMode,
) -> Result<deadpool_postgres::Pool, ConnectError> {
    let mut config = deadpool_postgres::Config::new();
    config.host = Some(host.to_owned());
    config.user = Some(user.to_owned());
    config.password = Some(password.to_owned());
    config.dbname = Some(dbname.to_owned());
    config.port = Some(port);
    config.application_name = Some(application_name.to_owned());
    config.ssl_mode = Some(ssl_mode);
    config.pool = Some(deadpool_postgres::PoolConfig {
        max_size: 16,
        timeouts: deadpool_postgres::Timeouts {
            wait: Some(std::time::Duration::from_secs(30)),
            create: Some(std::time::Duration::from_secs(30)),
            recycle: Some(std::time::Duration::from_secs(30)),
        },
        queue_mode: deadpool_postgres::QueueMode::Fifo,
    });

    let runtime = Some(deadpool_postgres::Runtime::Tokio1);
    let pool = if ssl_mode == SslMode::Disable {
        config.create_pool(runtime, tokio_postgres::NoTls)
    } else {
        let tls = native_tls::TlsConnector::new()?;
        let connector = postgres_native_tls::MakeTlsConnector::new(tls);
        config.create_pool(runtime, connector)
    }?;

    tracing::info!("Created PostgreSQL pool");

    tracing::debug!("Acquiring PostgreSQL connection");
    drop(pool.get().await?);
    tracing::debug!("Successfully connected to PostgreSQL");

    Ok(pool)
}

pub async fn with_transaction<T, E>(
    pool: &Pool,
    work: impl AsyncFnOnce(&deadpool_postgres::Transaction<'_>) -> Result<T, E>,
) -> Result<T, E>
where
    E: From<TransactionError>,
{
    let mut client = pool.get().await.map_err(TransactionError::from)?;
    let tx = client.transaction().await.map_err(TransactionError::from)?;

    match work(&tx).await {
        Ok(value) => {
            tx.commit().await.map_err(TransactionError::from)?;
            tracing::debug!("Transaction committed successfully");
            Ok(value)
        }
        Err(err) => {
            tracing::debug!("Transaction failed, rolling back");
            if let Err(rollback_err) = tx.rollback().await {
                tracing::warn!(%rollback_err, "Failed to rollback transaction");
            }
            Err(err)
        }
    }
}
