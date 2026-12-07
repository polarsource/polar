import type { ActorInput, models } from '@polar-sh/sdk/2027-01'
import type { ContextualEventInput } from '@polar-sh/sdk/metering'
import { type IngestionContext, PolarIngestion } from './ingestion'

// Who the usage is for: the identity polar.actor() takes, or the actor it returns
export type IngestionCustomer =
  | ActorInput
  | { track(event: ContextualEventInput): Promise<void> }

export type IngestionExecutionHandler<TUsageContext extends IngestionContext> =
  (ctx: TUsageContext, customer: IngestionCustomer) => Promise<void>

export type IngestionStrategyContext = IngestionContext & {
  strategy: 'S3' | 'LLM' | 'DeltaTime' | 'Stream' | (string & {})
}

export abstract class IngestionStrategy<
  TUsageContext extends IngestionStrategyContext,
  TStrategyClient,
> extends PolarIngestion<TUsageContext> {
  public createExecutionHandler(): IngestionExecutionHandler<TUsageContext> {
    return async (context: TUsageContext, customer: IngestionCustomer) => {
      try {
        await this.execute(context, customer)
      } catch (error) {
        // The metered work is already done and most callers don't await this
        console.error('[@polar-sh/ingestion] Failed to ingest event', error)
      }
    }
  }

  public ingest(
    eventName: string,
    metadataResolver?: (
      ctx: TUsageContext,
    ) => Record<string, number | string | boolean>,
  ) {
    this.schedule(eventName, metadataResolver)

    return this
  }

  public cost(
    costResolver: (ctx: TUsageContext) => models.CostMetadataInput,
  ): IngestionStrategy<TUsageContext, TStrategyClient> {
    this.costResolver = costResolver
    return this
  }

  public abstract client(customer: IngestionCustomer): TStrategyClient
}
