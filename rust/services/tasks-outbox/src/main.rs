use std::sync::atomic::{AtomicBool, Ordering};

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
    #[serde(default = "default_idle_delay_ms")]
    idle_delay: u64,
    #[serde(default = "default_error_delay_ms")]
    error_delay: u64,
}

fn default_idle_delay_ms() -> u64 {
    100
}

fn default_error_delay_ms() -> u64 {
    5000
}

async fn process_batch(
    transaction: &polar_postgres::Transaction<'_>,
) -> Result<u64, polar_postgres::TransactionError> {
    let tasks = transaction
        .query(
            "
              SELECT id, created_at, actor, payload, debounce_key
              FROM tasks
              ORDER BY created_at ASC
              LIMIT 1000
              FOR UPDATE SKIP LOCKED
              ",
            &[],
        )
        .await?;
    let mut ids: Vec<uuid::Uuid> = Vec::new();
    for task in tasks {
        let id = task.try_get::<_, uuid::Uuid>("id")?;
        tracing::info!(task_id = %id, "Processing task");
        ids.push(id);
    }
    if ids.is_empty() {
        return Ok(0);
    }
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

async fn batch(pool: &polar_postgres::Pool) -> Result<u64, polar_postgres::TransactionError> {
    polar_postgres::with_transaction(pool, process_batch).await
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

    ctrlc::set_handler(|| SHUTDOWN.store(true, Ordering::Relaxed))?;

    while !SHUTDOWN.load(Ordering::Relaxed) {
        let delay = match batch(&pool).await {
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
