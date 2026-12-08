import type { CatalogReferences, EventSchema, NoConfig, References } from "../references";
import type { Ingest } from "./queue/index";

import { PolarClientError, PolarNetworkError, PolarServerError, type ClientBase } from "../base";
import {
  IngestRejectedError,
  IngestRetryableError,
  InvalidEventError,
  retryAfterMs,
} from "./errors";

export interface CostMetadataInput {
  amount: number | string;
  currency: string;
}

export interface LLMMetadata {
  vendor: string;
  model: string;
  prompt?: string | null;
  response?: string | null;
  input_tokens: number;
  cached_input_tokens?: number;
  output_tokens: number;
  total_tokens: number;
}

export interface EventMetadataInput {
  _cost?: CostMetadataInput;
  _llm?: LLMMetadata;
  [key: string]: string | number | boolean | CostMetadataInput | LLMMetadata | undefined;
}

export interface ContextualEventInput {
  name: string;
  timestamp?: string;
  organization_id?: string | null;
  external_id?: string | null;
  parent_id?: string | null;
  metadata?: EventMetadataInput;
}

export interface EventCustomerInput extends ContextualEventInput {
  customer_id: string;
  member_id?: string | null;
}

export interface EventExternalCustomerInput extends ContextualEventInput {
  external_customer_id: string;
  external_member_id?: string | null;
}

export type EventInput = EventCustomerInput | EventExternalCustomerInput;

type MetadataArgument<Metadata> = [keyof Metadata] extends [never]
  ? { metadata?: Record<string, never> }
  : Record<never, never> extends Metadata
    ? { metadata?: Metadata }
    : { metadata: Metadata };

type DeclaredEvent<Events extends CatalogReferences["events"]> = {
  [Name in keyof Events & string]: { name: Name } & MetadataArgument<Events[Name]["metadata"]>;
}[keyof Events & string];

/**
 * An event an actor tracks. With a config that declares events, only those names
 * are accepted, with the metadata each event's schema takes.
 */
export type TrackedEvent<R extends References = NoConfig> = R extends CatalogReferences
  ? [keyof R["events"]] extends [never]
    ? ContextualEventInput
    : Omit<ContextualEventInput, "name" | "metadata"> & DeclaredEvent<R["events"]>
  : ContextualEventInput;

type CustomerIdentity =
  | Omit<EventCustomerInput, keyof ContextualEventInput>
  | Omit<EventExternalCustomerInput, keyof ContextualEventInput>;

/** An event tracked for a customer, typed by the config like `TrackedEvent`. */
export type TrackedEventInput<R extends References = NoConfig> = TrackedEvent<R> & CustomerIdentity;

// A copy of the plain objects and arrays in a value. Anything else, such as a class
// instance or a function a schema transforms, is kept as is.
const copyPlainData = (value: unknown): unknown => {
  if (Array.isArray(value)) return value.map(copyPlainData);
  if (typeof value !== "object" || value === null) return value;
  const prototype = Object.getPrototypeOf(value);
  if (prototype !== Object.prototype && prototype !== null) return value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, copyPlainData(item)]));
};

/**
 * The event with the metadata its schema in the config outputs. An event the config
 * doesn't declare is returned as is.
 *
 * @throws InvalidEventError if the metadata doesn't match the event's schema.
 */
export const parseEventMetadata = async (
  schemas: Readonly<Record<string, EventSchema>>,
  event: EventInput,
): Promise<EventInput> => {
  if (!Object.hasOwn(schemas, event.name)) return event;
  const result = await schemas[event.name]["~standard"].validate(
    copyPlainData(event.metadata ?? {}),
  );
  if (result.issues !== undefined) throw new InvalidEventError(event.name, result.issues);
  return { ...event, metadata: result.value as EventMetadataInput };
};

// The indexes of the events Polar's validation refuses, when each of its errors names one.
const refusedIndexes = (error: PolarClientError, batchSize: number): Set<number> | undefined => {
  if (error.statusCode !== 422) return undefined;
  let detail: unknown;
  try {
    // The client keeps the body of an error it has no class for as text.
    detail = (JSON.parse(String(error.error)) as { detail?: unknown } | null)?.detail;
  } catch {
    return undefined;
  }
  if (!Array.isArray(detail)) return undefined;
  const indexes = new Set<number>();
  for (const error of detail as ({ loc?: unknown } | null)[]) {
    const loc = error?.loc;
    if (
      !Array.isArray(loc) ||
      loc[0] !== "body" ||
      loc[1] !== "events" ||
      !Number.isInteger(loc[2])
    )
      return undefined;
    const index = loc[2] as number;
    if (index < 0 || index >= batchSize) return undefined;
    indexes.add(index);
  }
  return indexes.size ? indexes : undefined;
};

export const createIngest =
  (client: ClientBase): Ingest =>
  async (events, options) => {
    try {
      const response = await client.sendRequest(
        client.buildRequest("POST", "/v1/events/ingest", undefined, undefined, { events }),
        options,
      );
      try {
        if (!response.ok) {
          if (response.status < 400)
            throw new IngestRetryableError({
              cause: new Error(`Polar answered ${response.status}`),
            });
          await client.parseResponse(response, "none");
        }
      } finally {
        if (!response.bodyUsed) await response.body?.cancel().catch(() => {});
      }
    } catch (error) {
      if (error instanceof PolarClientError && ![401, 403, 408, 429].includes(error.statusCode)) {
        throw new IngestRejectedError({
          rejectedIndexes: refusedIndexes(error, events.length),
          cause: error,
        });
      }
      if (
        error instanceof PolarClientError ||
        error instanceof PolarNetworkError ||
        error instanceof PolarServerError
      ) {
        throw new IngestRetryableError({
          retryAfterMs: retryAfterMs(error) ?? undefined,
          cause: error,
        });
      }
      throw error;
    }
  };
