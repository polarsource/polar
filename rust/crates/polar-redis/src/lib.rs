/// An error while connecting to Redis.
#[derive(Debug, thiserror::Error)]
#[error("failed to connect to Redis")]
pub struct ConnectError(#[from] redis::RedisError);

/// Creates a Redis connection manager.
///
/// # Errors
///
/// Returns [`ConnectError`] if the connection cannot be established.
pub async fn connect(url: &str) -> Result<redis::aio::ConnectionManager, ConnectError> {
    let client = redis::Client::open(url)?;
    let connection = redis::aio::ConnectionManager::new(client).await?;
    Ok(connection)
}

pub use redis::AsyncTypedCommands;
pub use redis::RedisError;
pub use redis::aio::ConnectionManager as RedisConnection;
pub use redis::cmd;
