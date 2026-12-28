import { Ingestion } from '@polar-sh/ingestion'
import { StreamStrategy } from '@polar-sh/ingestion/strategies/Stream'
import { createPolar } from '@polar-sh/sdk/2026-10'
import { after } from 'next/server'

const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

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

  // The event is ingested when the stream ends, which is after this function returns
  after(() => meter.done.then(() => polar.flush()))

  return new Response(video.body.pipeThrough(meter), {
    headers: { 'Content-Type': 'video/mp4' },
  })
}
