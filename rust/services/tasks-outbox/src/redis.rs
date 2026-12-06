#[derive(Debug, thiserror::Error)]
pub enum RedisBatchError {
    #[error("failed to communicate with Redis")]
    Redis(#[from] polar_redis::RedisError),

    #[error("failed to serialize message to JSON")]
    Serialize(#[from] serde_json::Error),
}

#[derive(serde::Serialize)]
struct DramatiqMessage<'a> {
    queue_name: &'a str,
    actor_name: &'a str,
    args: &'a [serde_json::Value],
    kwargs: &'a serde_json::Map<String, serde_json::Value>,
    options: serde_json::Map<String, serde_json::Value>,
    message_id: &'a uuid::Uuid,
    message_timestamp: u64,
}

pub struct RedisTransport {
    redis: polar_redis::RedisConnection,
}

impl RedisTransport {
    pub async fn new(redis_url: &str) -> Result<Self, polar_redis::ConnectError> {
        let redis = polar_redis::connect(redis_url).await?;
        Ok(Self { redis })
    }
}

impl crate::Transport for RedisTransport {
    type Error = RedisBatchError;

    async fn enqueue<'t>(
        &mut self,
        tasks: &'t [crate::Task],
    ) -> Result<Vec<&'t uuid::Uuid>, Self::Error> {
        let mut messages: std::collections::HashMap<&str, Vec<(uuid::Uuid, DramatiqMessage)>> =
            std::collections::HashMap::new();
        let empty_map = serde_json::Map::new();
        for task in tasks {
            let redis_message_id = uuid::Uuid::new_v4();
            let queue_name = task.queue_name.as_str();
            let message = DramatiqMessage {
                queue_name,
                actor_name: &task.actor,
                args: task
                    .payload
                    .get("args")
                    .and_then(serde_json::Value::as_array)
                    .map(Vec::as_slice)
                    .unwrap_or(&[]),
                kwargs: task
                    .payload
                    .get("kwargs")
                    .and_then(serde_json::Value::as_object)
                    .unwrap_or(&empty_map),
                options: serde_json::Map::from_iter([(
                    "redis_message_id".into(),
                    redis_message_id.to_string().into(),
                )]),
                message_id: &task.id,
                message_timestamp: task
                    .created_at
                    .duration_since(std::time::UNIX_EPOCH)
                    .unwrap_or_default()
                    .as_millis() as u64,
            };
            let queue_messages = messages.entry(queue_name).or_default();
            queue_messages.push((redis_message_id, message));
        }
        for (queue_name, queue_messages) in &messages {
            let mut hset_cmd = polar_redis::cmd("HSET");
            hset_cmd.arg(format!("dramatiq:{queue_name}.msgs"));

            let mut rpush_cmd = polar_redis::cmd("RPUSH");
            rpush_cmd.arg(format!("dramatiq:{queue_name}"));

            for (id, message) in queue_messages {
                let encoded = serde_json::to_vec(message)?;
                hset_cmd.arg(id.to_string()).arg(encoded.as_slice());
                rpush_cmd.arg(id.to_string());
            }

            hset_cmd.exec_async(&mut self.redis).await?;
            rpush_cmd.exec_async(&mut self.redis).await?;
        }
        Ok(tasks.iter().map(|task| &task.id).collect())
    }
}
