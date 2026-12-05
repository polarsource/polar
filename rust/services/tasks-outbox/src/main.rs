use std::sync::atomic::{AtomicBool, Ordering};

mod redis;

#[cfg(test)]
mod tests;

#[derive(Clone, serde::Deserialize)]
struct AppSettings {
    postgres_host: String,
    postgres_user: String,
    postgres_pwd: String,
    postgres_database: String,
    postgres_port: u16,
    postgres_ssl_mode: polar_postgres::SslMode,
    redis_url: Option<String>,
    #[serde(default = "default_batch_size")]
    batch_size: i64,
    #[serde(default = "default_idle_delay_ms")]
    idle_delay: u64,
    #[serde(default = "default_error_delay_ms")]
    error_delay: u64,
}

fn default_batch_size() -> i64 {
    1000
}

fn default_idle_delay_ms() -> u64 {
    100
}

fn default_error_delay_ms() -> u64 {
    5000
}

struct Task {
    id: uuid::Uuid,
    created_at: std::time::SystemTime,
    actor: String,
    payload: serde_json::Value,
    delay_milliseconds: Option<i64>,
    debounce_key: Option<String>,
}

impl Task {
    fn from_row(row: &tokio_postgres::Row) -> Result<Self, tokio_postgres::Error> {
        Ok(Self {
            id: row.try_get("id")?,
            created_at: row.try_get("created_at")?,
            actor: row.try_get("actor")?,
            payload: row.try_get("payload")?,
            delay_milliseconds: row.try_get("delay_milliseconds")?,
            debounce_key: row.try_get("debounce_key")?,
        })
    }
}

trait Transport {
    type Error;

    async fn enqueue<'a>(&mut self, tasks: &'a [Task]) -> Result<Vec<&'a uuid::Uuid>, Self::Error>;
}

#[derive(Debug, thiserror::Error)]
enum BatchError<E> {
    #[error(transparent)]
    Postgres(#[from] polar_postgres::TransactionError),

    #[error("error while enqueueing batch")]
    TransportError(#[source] E),
}

impl<E> From<tokio_postgres::Error> for BatchError<E> {
    fn from(error: tokio_postgres::Error) -> Self {
        Self::Postgres(error.into())
    }
}

async fn process_batch<T: Transport>(
    transaction: &polar_postgres::Transaction<'_>,
    batch_size: i64,
    transport: &mut T,
) -> Result<u64, BatchError<T::Error>> {
    let rows = transaction
        .query(
            "
              SELECT id, created_at, actor, payload, delay_milliseconds, debounce_key
              FROM tasks
              ORDER BY created_at ASC
              LIMIT $1
              FOR UPDATE SKIP LOCKED
              ",
            &[&batch_size],
        )
        .await?;
    let tasks = rows
        .iter()
        .map(Task::from_row)
        .collect::<Result<Vec<Task>, _>>()?;
    let ids = transport
        .enqueue(&tasks)
        .await
        .map_err(BatchError::TransportError)?;
    let deleted = transaction
        .execute(
            "
                DELETE FROM tasks
                WHERE id = ANY($1)
                ",
            &[&ids],
        )
        .await?;
    Ok(deleted)
}

async fn batch<T: Transport>(
    pool: &polar_postgres::Pool,
    batch_size: i64,
    transport: &mut T,
) -> Result<u64, BatchError<T::Error>> {
    polar_postgres::with_transaction(pool, async |tx| {
        process_batch(tx, batch_size, transport).await
    })
    .await
}

static SHUTDOWN: AtomicBool = AtomicBool::new(false);

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()),
        )
        .init();

    let settings = polar_config::load_settings::<AppSettings>()?;
    let pool = polar_postgres::connect(
        &settings.postgres_host,
        &settings.postgres_user,
        &settings.postgres_pwd,
        &settings.postgres_database,
        settings.postgres_port,
        "tasks-outbox",
        settings.postgres_ssl_mode,
    )
    .await?;

    let redis_url = settings.redis_url.as_deref().ok_or("Missing Redis")?;
    let mut transport = redis::RedisTransport::new(redis_url).await?;

    ctrlc::set_handler(|| SHUTDOWN.store(true, Ordering::Relaxed))?;

    while !SHUTDOWN.load(Ordering::Relaxed) {
        let delay = match batch(&pool, settings.batch_size, &mut transport).await {
            Ok(0) => settings.idle_delay,
            Ok(deleted_count) => {
                tracing::info!(deleted_count, "Deleted tasks");
                0
            }
            Err(error) => {
                tracing::error!(error=?error, "Failed to proces batch");
                settings.error_delay
            }
        };
        if delay > 0 {
            tokio::time::sleep(std::time::Duration::from_millis(delay)).await
        }
    }

    Ok(())
}
