use polar_postgres::{ConnectError, SslMode, connect};

struct TestDatabase {
    host: String,
    user: String,
    password: String,
    database: String,
    port: u16,
}

impl TestDatabase {
    fn from_env() -> Result<Self, std::env::VarError> {
        Ok(Self {
            host: std::env::var("POSTGRES_HOST").unwrap_or_else(|_| "localhost".to_owned()),
            user: std::env::var("POSTGRES_USER")?,
            password: std::env::var("POSTGRES_PASSWORD")?,
            database: std::env::var("POSTGRES_DB")?,
            port: std::env::var("POSTGRES_PORT")
                .ok()
                .and_then(|port| port.parse().ok())
                .unwrap_or(5432),
        })
    }

    async fn connect(&self, ssl_mode: SslMode) -> Result<deadpool_postgres::Pool, ConnectError> {
        connect(
            &self.host,
            &self.user,
            &self.password,
            &self.database,
            self.port,
            "polar-postgres-test",
            ssl_mode,
        )
        .await
    }
}

#[tokio::test]
async fn connects_and_runs_a_query() -> Result<(), Box<dyn std::error::Error>> {
    let database = TestDatabase::from_env()?;
    let pool = database.connect(SslMode::Disable).await?;
    assert_eq!(pool.status().size, 1);

    let client = pool.get().await?;
    let row = client.query_one("SELECT 1", &[]).await?;
    assert_eq!(row.get::<_, i32>(0), 1);

    Ok(())
}

#[tokio::test]
async fn fails_on_missing_tls() -> Result<(), Box<dyn std::error::Error>> {
    let database = TestDatabase::from_env()?;
    let result = database.connect(SslMode::Require).await;
    assert!(matches!(result, Err(ConnectError::Connect(_))));

    Ok(())
}
