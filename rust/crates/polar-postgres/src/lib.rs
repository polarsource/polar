//! Polar helpers to work with PostgreSQL.

pub use deadpool_postgres::Pool;
pub use deadpool_postgres::SslMode;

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
