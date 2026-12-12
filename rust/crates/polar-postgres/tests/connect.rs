use polar_postgres::testing::TestDatabase;
use polar_postgres::{ConnectError, SslMode};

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
