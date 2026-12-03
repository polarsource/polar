import type {
  BenefitKey,
  ConfigLike,
  MeterKey,
  RegisteredResources,
  Resources,
  RuntimeResources,
} from "../resources";
import type { CustomerMeter, MeterInput } from "./meter";
import type { EventQueue, EventQueueHooks, EventQueueStartOptions } from "./queue/index";
import type { RedisEventQueue } from "./queue/redis";

import { PolarClientError, PolarError, type ClientBase } from "../base";
import { isRedisConnectionError } from "../outpost/errors";
import {
  validateActor,
  type Actor,
  type ActorInput,
  type BenefitAccess,
  type GrantOptions,
  type MeterBalance,
} from "./actor";
import {
  EventValidationError,
  MeteringTimeoutError,
  UnknownBenefitError,
  UnknownMeterError,
  deliveryTimeout,
  waitForDelivery,
  type DeliveryOptions,
  type DropReason,
} from "./errors";
import {
  createIngest,
  type EventInput,
  type EventMetadataInput,
  type TrackedEventInput,
} from "./event";
import { MemoryEventQueue } from "./queue/memory";

interface OutpostBackend {
  start(): Promise<unknown>;
  close(): Promise<void>;
  track(event: EventInput): Promise<void>;
  actor(input: MeterInput): Promise<void>;
  meter(input: Record<string, string | undefined>): Promise<CustomerMeter | null>;
  flush(): Promise<void>;
  onAck(events: EventInput[]): Promise<void>;
  onRejected(events: EventInput[], reason: DropReason): Promise<void>;
  redisForUrl(url: string | undefined): object | undefined;
}

// What Outpost or its queue throws while Redis or Polar is out of reach, startup included: a read
// goes to Polar's API instead, and a warmup does nothing.
const isUnavailable = (error: unknown): boolean =>
  error instanceof PolarError || isRedisConnectionError(error);

export type OutpostFactory = (client: ClientBase) => OutpostBackend;

export interface PolarEventOptions {
  /** Queue used to deliver events. Defaults to a memory queue. Pass null to disable delivery. */
  eventQueue?: EventQueue | null;
  /** Configure local meter state with `outpost()` from `@polar-sh/sdk/outpost`. */
  outpost?: OutpostFactory;
  onEventAck?: EventQueueHooks["onAck"];
  onEventRejected?: EventQueueHooks["onRejected"];
}

export interface PolarEventContext {
  /** Polar API version the client sends. Looking up meters and benefits by key needs 2027-01 or later. */
  apiVersion: string;
  /** Billing config to validate events, meters, and benefits against. */
  config?: ConfigLike;
}

const MAX_GRANT_UNITS = 1_000_000_000;
const FIRST_VERSION_WITH_KEY_LOOKUPS = "2027-01";

type CustomerIdentity = { customer_id: string } | { external_customer_id: string };

export class PolarEventClient<
  R extends Resources = RegisteredResources,
  MeterSelector extends Record<string, string | undefined> = { meter_id: string },
> {
  private readonly running: Pick<EventQueue, "close">[] = [];
  private startingOutpost?: Promise<OutpostBackend>;
  private startingQueue?: Promise<void>;
  private queueNeedsRetry = false;
  private outpost?: OutpostBackend;
  private readonly queue: EventQueue | null;
  private closing?: Promise<void>;
  private shutdownDeadline?: number;
  private shutdownTimedOut = false;
  private activeOperations = 0;
  private onDrained?: () => void;
  private runtimeResources?: RuntimeResources;
  private readonly deployedMeters = new Map<string, Promise<string>>();
  constructor(
    private readonly client: ClientBase,
    private readonly options: PolarEventOptions,
    private readonly context: PolarEventContext = { apiVersion: "" },
  ) {
    this.queue = options.eventQueue === undefined ? new MemoryEventQueue() : options.eventQueue;
  }

  /**
   * Enqueue an event and apply it to Outpost when enabled.
   *
   * @param event Event fields with exactly one customer_id or external_customer_id.
   * Member IDs must match the identifier kind. An event without a timestamp is dated now,
   * once, before the queue sees it. A missing external ID is also assigned here.
   * @throws TypeError if customer or member identifiers are inconsistent.
   * @throws EventValidationError if the billing config doesn't declare the event or refuses its metadata.
   */
  async track(event: TrackedEventInput<R>): Promise<void> {
    validateActor(event);
    const queue = this.requireQueue();
    this.begin();
    try {
      const queued = this.stamp(event, await this.validateMetadata(event));
      await this.startQueue(queue);
      await queue.enqueue(queued);
      try {
        await this.outpost?.track(queued);
      } catch (error) {
        console.warn(
          "Outpost failed to reduce an enqueued event",
          error instanceof Error ? error.constructor.name : typeof error,
        );
      }
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  /**
   * Create customer-bound helper.
   *
   * @param input Customer identity and optional matching member identity.
   * @returns A helper that attaches this identity to events and reads customer meters.
   * @throws TypeError if customer or member identifiers are inconsistent.
   */
  actor(input: ActorInput): Actor<R, MeterSelector> {
    validateActor(input);
    const identity: ActorInput =
      input.customer_id != null
        ? { customer_id: input.customer_id, member_id: input.member_id }
        : {
            external_customer_id: input.external_customer_id,
            external_member_id: input.external_member_id,
          };
    const customer: MeterInput =
      identity.customer_id != null
        ? { customer_id: identity.customer_id }
        : { external_customer_id: identity.external_customer_id };
    return {
      warmup: () => this.warmup(customer),
      track: (event) => this.track({ ...event, ...identity } as TrackedEventInput<R>),
      ingest: (events) =>
        this.ingest(events.map((event) => ({ ...event, ...identity }) as TrackedEventInput<R>)),
      meter: (selector) => this.meter({ ...selector, ...customer }),
      access: (benefit) => this.access(benefit, identity),
      balance: (meter) => this.balance(meter, customer),
      grant: (meter, units, options) => this.grant(meter, units, customer, options),
    };
  }

  /**
   * Send events in one request and wait for Polar to accept them, bypassing the queue.
   *
   * @param events Events with exactly one customer identity each.
   * @throws TypeError if customer or member identifiers are inconsistent.
   * @throws EventValidationError before sending anything if the billing config refuses any event.
   * @throws IngestRejectedError or IngestRetryableError if Polar doesn't accept the batch.
   */
  async ingest(events: readonly TrackedEventInput<R>[]): Promise<void> {
    for (const event of events) validateActor(event);
    this.begin();
    try {
      const validated = await Promise.all(events.map((event) => this.validateMetadata(event)));
      if (events.length === 0) return;
      const now = new Date().toISOString();
      const stamped = events.map((event, index) => this.stamp(event, validated[index], now));
      const outpost = this.outpost;
      for (const event of stamped) {
        try {
          await outpost?.track(event);
        } catch (error) {
          console.warn(
            "Outpost failed to reduce an ingested event",
            error instanceof Error ? error.constructor.name : typeof error,
          );
        }
      }
      try {
        await createIngest(this.client)(stamped);
      } catch (error) {
        await outpost?.onRejected(stamped, "permanent_error").catch(() => {});
        throw error;
      }
      await outpost?.onAck(stamped).catch(() => {});
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  /**
   * Read a meter value.
   *
   * If enabled, the local value from Outpost will be read. Otherwise, it'll
   * fall back to the Polar API.
   *
   * @param input Customer and meter identifiers.
   * @returns Consumption, credits, and balance, or null if no meter is found.
   */
  async meter(input: Record<string, string | undefined>): Promise<CustomerMeter | null> {
    this.begin();
    try {
      try {
        const outpost = await this.startOutpostForRead();
        if (outpost) return await outpost.meter(input);
      } catch (error) {
        if (!isUnavailable(error)) throw error;
      }
      const request = this.client.buildRequest(
        "GET",
        "/v1/customer-meters/",
        {},
        {
          ...input,
          limit: 1,
        },
      );
      const response = await this.client.sendRequest(request);
      const result = await this.client.parseResponse<{ items: CustomerMeter[] }>(response, "json");
      return result.items[0] ?? null;
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  private async access<K extends BenefitKey<R>>(
    benefit: K,
    identity: ActorInput,
  ): Promise<BenefitAccess<R["benefits"][K]> | { granted: false }> {
    this.requireKeyLookups("access");
    const declared = this.runtime()?.benefits;
    if (declared && !declared.includes(benefit)) {
      throw new UnknownBenefitError(
        `Benefit ${JSON.stringify(benefit)} is not in the billing config`,
      );
    }
    this.begin();
    try {
      const { items } = await this.get<{ items: { benefit: { metadata: unknown } }[] }>(
        "/v1/benefit-grants/",
        {
          ...identity,
          external_benefit_id: benefit,
          is_granted: true,
          limit: 1,
        },
      );
      const grant = items[0];
      return grant
        ? { granted: true, metadata: grant.benefit.metadata as R["benefits"][K] }
        : { granted: false };
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  private async balance(meter: MeterKey<R>, customer: CustomerIdentity): Promise<MeterBalance> {
    this.requireKeyLookups("balance");
    this.requireDeclaredMeter(meter);
    this.begin();
    try {
      const { items } = await this.get<{ items: CustomerMeter[] }>("/v1/customer-meters/", {
        ...customer,
        external_meter_id: meter,
        limit: 2,
      });
      if (items.length > 1) throw ambiguousMeterError(meter);
      const customerMeter = items[0];
      // Polar creates a customer meter on the first matching event or credit, so a deployed
      // meter without one has a balance of 0.
      if (!customerMeter) await this.deployedMeterId(meter);
      return { balance: customerMeter?.balance ?? 0 };
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  private async grant(
    meter: MeterKey<R>,
    units: number,
    customer: CustomerIdentity,
    { rollover = false, idempotencyKey }: GrantOptions = {},
  ): Promise<void> {
    this.requireKeyLookups("grant");
    this.requireDeclaredMeter(meter);
    if (!Number.isInteger(units) || units < 1 || units > MAX_GRANT_UNITS) {
      throw new RangeError(
        `Units must be a whole number from 1 to ${MAX_GRANT_UNITS}, got ${units}`,
      );
    }
    this.begin();
    try {
      // Polar IDs and external IDs can't be mixed in one credit request.
      const target =
        "customer_id" in customer
          ? { customer_id: customer.customer_id, meter_id: await this.deployedMeterId(meter) }
          : { external_customer_id: customer.external_customer_id, external_meter_id: meter };
      const response = await this.client.sendRequest(
        this.client.buildRequest("POST", "/v1/customer-meters/credits", undefined, undefined, {
          ...target,
          units,
          rollover,
          ...(idempotencyKey !== undefined ? { external_id: idempotencyKey } : {}),
        }),
      );
      await this.client.parseResponse(response, "none");
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  /** Wait for earlier events; rejects if delivery cannot be confirmed. */
  async flush(options?: DeliveryOptions): Promise<void> {
    const timeout = deliveryTimeout(options);
    const deadline = Date.now() + timeout;
    const queue = this.requireQueue();
    this.begin();
    try {
      await waitForDelivery(this.startQueue(queue), timeout);
      const remaining = Math.max(0, deadline - Date.now());
      await waitForDelivery(queue.flush({ timeoutMs: remaining }), remaining);
      if (this.outpost)
        await waitForDelivery(this.outpost.flush(), Math.max(0, deadline - Date.now()));
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  /** Stop accepting work, drain pending events, and release resources. */
  async close(options?: DeliveryOptions): Promise<void> {
    const timeout = deliveryTimeout(options);
    if (!this.closing) {
      this.shutdownDeadline = Date.now() + timeout;
      this.closing = this.drain(this.shutdownDeadline);
    }
    await this.closing;
  }

  private async warmup(customer: MeterInput): Promise<void> {
    this.begin();
    try {
      try {
        const outpost = await this.startOutpostForRead();
        await outpost?.actor(customer);
      } catch (error) {
        if (!isUnavailable(error)) throw error;
      }
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  private runtime(): RuntimeResources | undefined {
    if (!this.context.config) return undefined;
    this.runtimeResources ??= this.context.config["~runtime"]();
    return this.runtimeResources;
  }

  private async validateMetadata(event: {
    name: string;
    metadata?: unknown;
  }): Promise<EventMetadataInput | undefined> {
    const events = this.runtime()?.events;
    if (!events) return event.metadata as EventMetadataInput | undefined;
    if (!Object.hasOwn(events, event.name)) throw new EventValidationError(event.name);
    const schema = events[event.name];
    if (!schema) return event.metadata as EventMetadataInput | undefined;
    const result = await schema["~standard"].validate(event.metadata ?? {});
    if (result.issues) throw new EventValidationError(event.name, result.issues);
    return result.value as EventMetadataInput;
  }

  private stamp(
    event: TrackedEventInput<R>,
    metadata: EventMetadataInput | undefined,
    timestamp = new Date().toISOString(),
  ): EventInput {
    const { metadata: _, ...fields } = event as EventInput;
    return {
      ...fields,
      ...(metadata !== undefined ? { metadata } : {}),
      timestamp: event.timestamp ?? timestamp,
      external_id: event.external_id || crypto.randomUUID(),
    };
  }

  private requireKeyLookups(method: string): void {
    if (this.context.apiVersion < FIRST_VERSION_WITH_KEY_LOOKUPS) {
      throw new Error(
        `actor.${method}() needs Polar API version ${FIRST_VERSION_WITH_KEY_LOOKUPS} or later`,
      );
    }
  }

  private requireDeclaredMeter(meter: string): void {
    const declared = this.runtime()?.meters;
    if (declared && !declared.includes(meter)) {
      throw new UnknownMeterError(`Meter ${JSON.stringify(meter)} is not in the billing config`);
    }
  }

  private async get<T>(
    path: string,
    query: Record<string, string | number | boolean | null | undefined>,
  ): Promise<T> {
    const response = await this.client.sendRequest(
      this.client.buildRequest("GET", path, {}, query),
    );
    return this.client.parseResponse<T>(response, "json");
  }

  private deployedMeterId(meter: string): Promise<string> {
    let id = this.deployedMeters.get(meter);
    if (!id) {
      id = this.fetchDeployedMeterId(meter);
      this.deployedMeters.set(meter, id);
      id.catch(() => this.deployedMeters.delete(meter));
    }
    return id;
  }

  private async fetchDeployedMeterId(meter: string): Promise<string> {
    let deployed: { id: string; archived_at?: string | null } | undefined;
    try {
      const response = await this.client.sendRequest(
        this.client.buildRequest("GET", "/v1/meters/external/{external_id}", {
          external_id: meter,
        }),
      );
      deployed = await this.client.parseResponse(response, "json");
    } catch (error) {
      if (error instanceof PolarClientError && error.statusCode === 409) {
        throw ambiguousMeterError(meter);
      }
      if (!(error instanceof PolarClientError && error.statusCode === 404)) throw error;
    }
    if (!deployed || deployed.archived_at != null) {
      throw new UnknownMeterError(
        `Meter ${JSON.stringify(meter)} is not deployed in this environment`,
      );
    }
    return deployed.id;
  }

  private requireQueue(): EventQueue {
    if (!this.queue)
      throw new Error("Configure an eventQueue on the Polar client to track or flush events");
    return this.queue;
  }

  private begin(): void {
    if (this.closing) throw new Error("Polar client is closed");
    this.activeOperations++;
  }

  private async startOutpostForRead(): Promise<OutpostBackend | undefined> {
    if (this.queueNeedsRetry && this.queue) await this.startQueue(this.queue);
    return this.startOutpost();
  }

  private startOutpost(): Promise<OutpostBackend> | undefined {
    if (!this.options.outpost) return;
    this.startingOutpost ??= this.openOutpost(this.options.outpost).catch((error: unknown) => {
      this.startingOutpost = undefined;
      throw error;
    });
    return this.startingOutpost;
  }

  private async openOutpost(createOutpost: OutpostFactory): Promise<OutpostBackend> {
    this.checkShutdownDeadline();
    const outpost = createOutpost(this.client);
    await outpost.start();
    await this.registerResource(outpost);
    this.outpost = outpost;
    return outpost;
  }

  private startQueue(queue: EventQueue): Promise<void> {
    this.startingQueue ??= this.openQueue(queue).catch((error: unknown) => {
      this.startingQueue = undefined;
      throw error;
    });
    return this.startingQueue;
  }

  private async openQueue(
    queue: EventQueue & Partial<Pick<RedisEventQueue, "redisUrl" | "startWithRedis">>,
  ): Promise<void> {
    const outpost = await this.startOutpost();
    this.checkShutdownDeadline();
    const options: EventQueueStartOptions = {
      ingest: createIngest(this.client),
      onAck: outpost || this.options.onEventAck ? this.onAck.bind(this) : undefined,
      onRejected: outpost || this.options.onEventRejected ? this.onRejected.bind(this) : undefined,
    };
    try {
      const redis = outpost?.redisForUrl(queue.redisUrl) as
        | Parameters<RedisEventQueue["startWithRedis"]>[1]
        | undefined;
      if (redis && queue.startWithRedis) await queue.startWithRedis(options, redis);
      else await queue.start(options);
    } catch (error) {
      this.queueNeedsRetry = true;
      if (!outpost) throw error;
      this.outpost = undefined;
      const timeout =
        this.shutdownDeadline === undefined
          ? deliveryTimeout()
          : Math.max(0, this.shutdownDeadline - Date.now());
      try {
        await this.closeResources(timeout);
      } catch (cleanupError) {
        throw new AggregateError([error, cleanupError], "Polar client startup and cleanup failed");
      } finally {
        this.startingOutpost = undefined;
      }
      throw error;
    }
    await this.registerResource(queue);
    this.queueNeedsRetry = false;
  }

  private checkShutdownDeadline(): void {
    if (
      this.shutdownTimedOut ||
      (this.shutdownDeadline !== undefined && Date.now() >= this.shutdownDeadline)
    )
      throw new MeteringTimeoutError(0);
  }

  private async registerResource(resource: Pick<EventQueue, "close">): Promise<void> {
    try {
      this.checkShutdownDeadline();
    } catch (error) {
      try {
        await waitForDelivery(resource.close({ timeoutMs: 0 }), 0);
      } catch (cleanupError) {
        throw new AggregateError([error, cleanupError], "Polar client startup and cleanup failed");
      }
      throw error;
    }
    this.running.push(resource);
  }

  private async onAck(events: EventInput[]): Promise<void> {
    await this.outpost?.onAck(events);
    try {
      await this.options.onEventAck?.(events);
    } catch (error) {
      console.warn(
        "Event acknowledgement hook failed",
        error instanceof Error ? error.constructor.name : typeof error,
      );
    }
  }

  private async onRejected(events: EventInput[], reason: DropReason): Promise<void> {
    await this.outpost?.onRejected(events, reason);
    try {
      await this.options.onEventRejected?.(events, reason);
    } catch (error) {
      console.warn(
        "Event rejection hook failed",
        error instanceof Error ? error.constructor.name : typeof error,
      );
    }
  }

  private async drain(deadline: number): Promise<void> {
    const errors: unknown[] = [];
    try {
      await waitForDelivery(
        Promise.allSettled([this.startingOutpost, this.startingQueue]),
        Math.max(0, deadline - Date.now()),
      );
      if (this.activeOperations > 0) {
        await waitForDelivery(
          new Promise<void>((resolve) => {
            this.onDrained = resolve;
          }),
          Math.max(0, deadline - Date.now()),
        );
      }
    } catch (error) {
      if (error instanceof MeteringTimeoutError) this.shutdownTimedOut = true;
      errors.push(error);
    }
    try {
      await this.closeResources(Math.max(0, deadline - Date.now()));
    } catch (error) {
      errors.push(error);
    }
    if (errors.length === 1) throw errors[0];
    if (errors.length) throw new AggregateError(errors, "Polar client close failed");
  }

  private async closeResources(timeout: number): Promise<void> {
    const deadline = Date.now() + timeout;
    const errors: unknown[] = [];
    for (const resource of this.running.splice(0).reverse()) {
      try {
        const remaining = Math.max(0, deadline - Date.now());
        await waitForDelivery(resource.close({ timeoutMs: remaining }), remaining);
      } catch (error) {
        errors.push(error);
      }
    }
    if (errors.length === 1) throw errors[0];
    if (errors.length) throw new AggregateError(errors, "Polar client close failed");
  }
}

const ambiguousMeterError = (meter: string): Error =>
  new Error(
    `Meter ${JSON.stringify(meter)} matches meters in several organizations. Use an organization-scoped token.`,
  );
