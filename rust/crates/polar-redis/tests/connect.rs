use redis::AsyncTypedCommands;

fn redis_url() -> String {
    std::env::var("REDIS_URL").unwrap_or_else(|_| "redis://localhost:6379".to_owned())
}

#[tokio::test]
async fn connects_and_runs_a_command() -> Result<(), Box<dyn std::error::Error>> {
    let mut redis = polar_redis::connect(&redis_url()).await?;
    let r = redis.ping().await?;
    assert_eq!(r, "PONG");
    Ok(())
}
