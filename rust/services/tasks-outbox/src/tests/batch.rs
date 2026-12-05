use polar_postgres::testing::TestDatabase;
use polar_postgres::{Pool, SslMode};

struct NoopTransport;

impl crate::Transport for NoopTransport {
    type Error = std::convert::Infallible;

    async fn enqueue<'t>(
        &mut self,
        tasks: &'t [crate::Task],
    ) -> Result<Vec<&'t uuid::Uuid>, Self::Error> {
        Ok(tasks.iter().map(|task| &task.id).collect())
    }
}

type TestResult<T> = Result<T, Box<dyn std::error::Error>>;

async fn with_tasks_database<T>(work: impl AsyncFnOnce(&Pool) -> TestResult<T>) -> TestResult<T> {
    let database = TestDatabase::from_env()?;
    let admin_pool = database.connect(SslMode::Disable).await?;
    let admin = admin_pool.get().await?;
    let name = format!("tasks_outbox_{}", uuid::Uuid::new_v4().simple());
    admin
        .batch_execute(&format!("CREATE DATABASE {name} TEMPLATE template0"))
        .await?;
    let result = async {
        let pool = database.connect_to(&name, SslMode::Disable).await?;
        pool.get()
            .await?
            .batch_execute(include_str!("tasks.sql"))
            .await?;
        work(&pool).await
    }
    .await;
    admin
        .batch_execute(&format!("DROP DATABASE {name}"))
        .await?;
    result
}

#[tokio::test]
async fn empty_batch_returns_zero() -> TestResult<()> {
    let count =
        with_tasks_database(async |pool| Ok(crate::batch(pool, 1000, &mut NoopTransport).await?))
            .await?;
    assert_eq!(count, 0);
    Ok(())
}

#[tokio::test]
async fn batch_deletes_tasks() -> TestResult<()> {
    let count = with_tasks_database(async |pool| {
        let client = pool.get().await?;
        client
            .execute(
                "
                INSERT INTO tasks (id, created_at, actor, payload, debounce_key)
                VALUES ($1, NOW(), 'test_actor', '{}'::jsonb, NULL)
            ",
                &[&uuid::Uuid::new_v4()],
            )
            .await?;
        Ok(crate::batch(pool, 1000, &mut NoopTransport).await?)
    })
    .await?;
    assert_eq!(count, 1);
    Ok(())
}
