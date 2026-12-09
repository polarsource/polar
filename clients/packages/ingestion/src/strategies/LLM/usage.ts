export type Usage = {
  inputTokens?: number | undefined
  outputTokens?: number | undefined
  totalTokens?: number | undefined
  cacheReadInputTokens?: number | undefined
  cacheWriteInputTokens?: number | undefined
  cacheWrite1hInputTokens?: number | undefined
  reasoningOutputTokens?: number | undefined
  // What the provider reports the call cost, in cents
  cost?: number | undefined
}

export type Identity = { vendor: string; model: string }

export type Ingest = (
  identity: Identity,
  usage: Usage | undefined,
) => Promise<void>
