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
async fn batch_flushes_due_tasks_in_eta_order() -> TestResult<()> {
    with_tasks_database(async |pool| {
        let client = pool.get().await?;
        let earliest = uuid::Uuid::new_v4();
        client
            .execute(
                "
                INSERT INTO tasks (id, created_at, actor, payload, queue_name, eta)
                VALUES ($1, now(), 'test_actor', '{}', 'test', now() - interval '1 minute'),
                       ($2, now() - interval '1 hour', 'test_actor', '{}', 'test', now()),
                       ($3, now(), 'test_actor', '{}', 'test', now() + interval '1 hour')
            ",
                &[&earliest, &uuid::Uuid::new_v4(), &uuid::Uuid::new_v4()],
            )
            .await?;
        assert_eq!(crate::batch(pool, 1, &mut NoopTransport).await?, 1);
        assert!(
            client
                .query_opt("SELECT id FROM tasks WHERE id = $1", &[&earliest])
                .await?
                .is_none()
        );
        assert_eq!(crate::batch(pool, 1000, &mut NoopTransport).await?, 1);
        assert_eq!(crate::batch(pool, 1000, &mut NoopTransport).await?, 0);
        Ok(())
    })
    .await
}
