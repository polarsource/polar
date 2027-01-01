pub struct NoopTransport;

impl crate::Transport for NoopTransport {
    type Error = std::convert::Infallible;

    async fn enqueue<'t>(
        &mut self,
        tasks: &'t [crate::Task],
    ) -> Result<Vec<&'t uuid::Uuid>, Self::Error> {
        Ok(tasks.iter().map(|task| &task.id).collect())
    }
}
