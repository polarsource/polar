---
'@polar-sh/ingestion': minor
---

The Stream strategy now gives you a meter that you pipe a stream through. It is built on web streams, so it works with `fetch` and `Response` bodies on Node, Bun, Deno and Cloudflare Workers. Set it up once and call `client()` for each stream.

```typescript
const streamIngestion = Ingestion(polar)
  .strategy(new StreamStrategy())
  .ingest('video_streamed')

export async function GET() {
  const video = await fetch('https://storage.example.com/video.mp4')

  if (!video.ok || !video.body) {
    await video.body?.cancel()
    return new Response(null, { status: 502 })
  }

  const meter = streamIngestion.client({ external_customer_id: 'user_123' })

  after(() => meter.done.then(() => polar.flush()))

  return new Response(video.body.pipeThrough(meter), {
    headers: { 'Content-Type': 'video/mp4' },
  })
}
```

This is a breaking change: `new StreamStrategy(stream)` now throws. Pipe the stream through `client()` instead. For a Node stream, use `pipeline(source, meter, destination)`.

What gets ingested also changed:

- A stream that is cut short, because the client disconnected or the source failed, now sends the bytes that passed through until then. It used to send nothing.
- Writing to the stream is counted. A Node `Writable` used to send nothing.
- A stream that carried no bytes sends no event. It used to send `bytes: 0`.

`meter.done` resolves once the stream has ended and its event has been handed to Polar. Use it with `after()` or `ctx.waitUntil()`.

On Cloudflare Workers, use a compatibility date of `2025-01-01` or later. With an older date the whole stream is counted when the client disconnects.
