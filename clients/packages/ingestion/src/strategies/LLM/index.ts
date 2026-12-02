import * as Schema from 'effect/Schema'
import { type IngestionContext, LLMTotals, LLMUsage } from '../../ingestion'
import {
  IngestionStrategy,
  type IngestionStrategyCustomer,
  type IngestionStrategyExternalCustomer,
} from '../../strategy'
import type { models } from '@polar-sh/sdk/2027-01'
import { aiSdkMethods, type LLMStrategyAISDK } from './aiSdk'
import {
  anthropicClient,
  isAnthropic,
  type LLMStrategyAnthropic,
} from './anthropic'
import { isOpenAI, type LLMStrategyOpenAI, openAIClient } from './openai'
import {
  isTanStackAI,
  type LLMStrategyTanStackAI,
  tanStackAIMethods,
} from './tanstack'
import type { Identity, Usage } from './usage'

export type { LLMStrategyAISDK } from './aiSdk'
export type { LLMStrategyAnthropic } from './anthropic'
export type { LLMStrategyOpenAI } from './openai'
export type { LLMStrategyTanStackAI } from './tanstack'

export const LLMStrategyContext = Schema.toStandardSchemaV1(
  Schema.Struct({
    ...LLMTotals.fields,
    strategy: Schema.Literal('LLM'),
    _llm: LLMUsage,
    _cost: Schema.optionalKey(
      Schema.Struct({
        amount: Schema.Union([Schema.Finite, Schema.String]),
        currency: Schema.String,
      }),
    ),
  }),
)

export type LLMStrategyContext = IngestionContext<
  typeof LLMStrategyContext.Type
>

export type CostResolver = (
  context: LLMStrategyContext,
) => models.CostMetadataInput

const context = (identity: Identity, usage: Usage): LLMStrategyContext => {
  const inputTokens = usage.inputTokens ?? 0
  const outputTokens = usage.outputTokens ?? 0

  const llm = {
    ...identity,
    inputTokens,
    cachedInputTokens: usage.cachedInputTokens ?? 0,
    outputTokens,
    totalTokens: usage.totalTokens ?? inputTokens + outputTokens,
  }

  return {
    ...llm,
    strategy: 'LLM',
    _llm: { ...llm, ...tokenBreakdown(inputTokens, usage) },
    ...(usage.cost ? { _cost: { amount: usage.cost, currency: 'usd' } } : {}),
  }
}

// A count the provider doesn't report is left out rather than sent as 0
const tokenBreakdown = (
  inputTokens: number,
  {
    cachedInputTokens: cacheReadInputTokens,
    cacheWriteInputTokens,
    cacheWrite1hInputTokens,
    reasoningOutputTokens,
  }: Usage,
) => ({
  uncachedInputTokens: Math.max(
    0,
    inputTokens - (cacheReadInputTokens ?? 0) - (cacheWriteInputTokens ?? 0),
  ),
  ...(cacheReadInputTokens !== undefined && { cacheReadInputTokens }),
  ...(cacheWriteInputTokens !== undefined && { cacheWriteInputTokens }),
  ...(cacheWrite1hInputTokens !== undefined && { cacheWrite1hInputTokens }),
  ...(reasoningOutputTokens !== undefined && { reasoningOutputTokens }),
})

type LLMStrategyModel =
  | LLMStrategyAISDK
  | LLMStrategyTanStackAI
  | LLMStrategyOpenAI
  | LLMStrategyAnthropic

export class LLMStrategy<
  TModel extends LLMStrategyModel = LLMStrategyAISDK,
> extends IngestionStrategy<LLMStrategyContext, TModel> {
  private model: TModel

  constructor(model: TModel) {
    super()

    this.model = model
  }

  override client(
    customer: IngestionStrategyCustomer | IngestionStrategyExternalCustomer,
  ): TModel {
    const execute = this.createExecutionHandler()
    const ingest = async (identity: Identity, usage: Usage | undefined) => {
      if (usage) {
        await execute(context(identity, usage), customer)
      }
    }

    const model: LLMStrategyModel = this.model

    if (isOpenAI(model)) {
      return openAIClient(model, ingest) as TModel
    }

    if (isAnthropic(model)) {
      return anthropicClient(model, ingest) as TModel
    }

    const methods: Record<PropertyKey, unknown> = isTanStackAI(model)
      ? tanStackAIMethods(model, ingest)
      : aiSdkMethods(model, ingest)

    return new Proxy(this.model, {
      get: (model, property) => {
        if (Object.hasOwn(methods, property)) {
          return methods[property]
        }

        // Read with the model as receiver so getters and private fields work
        const value = Reflect.get(model, property, model)

        return typeof value === 'function' ? value.bind(model) : value
      },
    })
  }
}
