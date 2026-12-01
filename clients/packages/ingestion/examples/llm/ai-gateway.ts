import { Ingestion } from '@polar-sh/ingestion'
import { LLMStrategy } from '@polar-sh/ingestion/strategies/LLM'
import { createPolar } from '@polar-sh/sdk/2026-10'
import { gateway, generateText } from 'ai'
import { after } from 'next/server'

const polar = createPolar({ accessToken: process.env.POLAR_ACCESS_TOKEN! })

// The gateway reports what each call cost, so there's no cost() to write
const llmIngestion = Ingestion(polar)
  .strategy(new LLMStrategy(gateway('openai/gpt-4o')))
  .ingest('ai_usage')

export async function POST(req: Request) {
  const { prompt } = await req.json()

  const model = llmIngestion.client({ external_customer_id: 'user_123' })

  const { text } = await generateText({ model, prompt })

  after(() => polar.flush())

  return Response.json({ text })
}
