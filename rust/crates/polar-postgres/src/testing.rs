use crate::{ConnectError, SslMode, connect};

pub struct TestDatabase {
    host: String,
    user: String,
    password: String,
    database: String,
    port: u16,
}

impl TestDatabase {
    pub fn from_env() -> Result<Self, std::env::VarError> {
        Ok(Self {
            host: std::env::var("POSTGRES_HOST").unwrap_or_else(|_| "localhost".to_owned()),
            user: std::env::var("POSTGRES_USER").unwrap_or_else(|_| "polar".to_owned()),
            password: std::env::var("POSTGRES_PASSWORD").unwrap_or_else(|_| "polar".to_owned()),
            database: std::env::var("POSTGRES_DB").unwrap_or_else(|_| "polar".to_owned()),
            port: std::env::var("POSTGRES_PORT")
                .ok()
                .and_then(|port| port.parse().ok())
                .unwrap_or(5432),
        })
    }

    pub async fn connect(
        &self,
        ssl_mode: SslMode,
    ) -> Result<deadpool_postgres::Pool, ConnectError> {
        self.connect_to(&self.database, ssl_mode).await
    }

    pub async fn connect_to(
        &self,
        database: &str,
        ssl_mode: SslMode,
    ) -> Result<deadpool_postgres::Pool, ConnectError> {
        connect(
            &self.host,
            &self.user,
            &self.password,
            database,
            self.port,
            "polar-postgres-test",
            ssl_mode,
        )
        .await
    }
}
