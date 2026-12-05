use std::collections::HashMap;
use std::time::SystemTime;

use crate::Transport;
use crate::redis::RedisTransport;

fn redis_url() -> String {
    std::env::var("REDIS_URL").unwrap_or_else(|_| "redis://localhost:6379/1".to_owned())
}

#[tokio::test]
async fn enqueues_messages() -> Result<(), Box<dyn std::error::Error>> {
    let mut redis = polar_redis::connect(&redis_url()).await?;
    // Clear the Redis keys used in the test to ensure a clean state
    polar_redis::cmd("DEL")
        .arg("dramatiq:#TODO#")
        .arg("dramatiq:#TODO#.msgs")
        .exec_async(&mut redis)
        .await?;

    let mut transport = RedisTransport::new(&redis_url()).await?;
    let tasks = vec![
        crate::Task {
            id: uuid::Uuid::new_v4(),
            created_at: SystemTime::now(),
            actor: "test_actor".to_string(),
            payload: serde_json::json!({"key": "value"}),
            debounce_key: None,
            delay_milliseconds: None,
        },
        crate::Task {
            id: uuid::Uuid::new_v4(),
            created_at: SystemTime::now(),
            actor: "test_actor".to_string(),
            payload: serde_json::json!({"key": "value"}),
            debounce_key: None,
            delay_milliseconds: None,
        },
    ];
    let result = transport.enqueue(&tasks).await?;
    assert_eq!(result.len(), tasks.len());

    let mut hget_cmd = polar_redis::cmd("HGETALL");
    hget_cmd.arg("dramatiq:#TODO#.msgs");
    let hget_result: HashMap<String, String> = hget_cmd.query_async(&mut redis).await?;
    assert_eq!(hget_result.len(), tasks.len());

    let mut lrange_cmd = polar_redis::cmd("LRANGE");
    lrange_cmd.arg("dramatiq:#TODO#").arg(0).arg(-1);
    let lrange_result: Vec<String> = lrange_cmd.query_async(&mut redis).await?;
    assert_eq!(lrange_result.len(), tasks.len());

    Ok(())
}
