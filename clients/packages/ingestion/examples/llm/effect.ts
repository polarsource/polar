import { OpenAiClient, OpenAiLanguageModel } from '@effect/ai-openai'
import { PolarMetering } from '@polar-sh/ingestion/effect'
import { createPolar } from '@polar-sh/sdk/2026-10'
import { Config, Layer, ManagedRuntime } from 'effect'
import { LanguageModel } from 'effect/ai'
import { FetchHttpClient } from 'effect/http'
import { after } from 'next/server'

const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

const OpenAi = OpenAiClient.layerConfig({
  apiKey: Config.Redacted('OPENAI_API_KEY'),
}).pipe(Layer.provide(FetchHttpClient.layer))

// No layer eventName: only calls inside withEvent are ingested
const runtime = ManagedRuntime.make(
  Layer.mergeAll(
    OpenAiLanguageModel.model('gpt-5'),
    PolarMetering.layer({ polar }),
  ).pipe(Layer.provide(OpenAi)),
)

export async function POST(req: Request) {
  const { prompt } = await req.json()

  const response = await runtime.runPromise(
    LanguageModel.generateText({ prompt }).pipe(
      PolarMetering.withEvent('ai_chat'),
      PolarMetering.withCustomer({ external_customer_id: 'user_123' }),
    ),
  )

  // The runtime outlives the request, so flush its events once they're queued
  after(() => runtime.runPromise(PolarMetering.flush))

  return Response.json({ text: response.text })
}
