import type { GrantedBenefit } from "../benefit";
import type { EventSchema } from "../references";
import type { CustomerMeter, MeterInput } from "./meter";
import type { EventQueue, EventQueueHooks, EventQueueStartOptions } from "./queue/index";
import type { RedisEventQueue } from "./queue/redis";

import { PolarError, type ClientBase } from "../base";
import { isRedisConnectionError } from "../outpost/errors";
import {
  validateActor,
  validateBenefit,
  type Actor,
  type ActorInput,
  type BenefitSelector,
} from "./actor";
import {
  MeteringTimeoutError,
  deliveryTimeout,
  waitForDelivery,
  type DeliveryOptions,
  type DropReason,
} from "./errors";
import { createIngest, parseEventMetadata, type EventInput } from "./event";
import { MemoryEventQueue } from "./queue/memory";

interface OutpostBackend {
  start(): Promise<unknown>;
  close(): Promise<void>;
  track(event: EventInput): Promise<void>;
  actor(input: MeterInput): Promise<void>;
  meter(input: Record<string, string | undefined>): Promise<CustomerMeter | null>;
  benefit(input: ActorInput & BenefitSelector): Promise<GrantedBenefit | null>;
  apply(event: { type: string }): Promise<void>;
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

interface GrantsPage {
  items: {
    benefit: GrantedBenefit;
    member_id: string | null;
    member: { external_id?: string | null } | null;
    manually_revoked_at: string | null;
  }[];
  pagination: { max_page: number };
}

const GRANTS_PAGE_SIZE = 100;

export interface PolarEventOptions {
  /** Queue used to deliver events. Defaults to a memory queue. Pass null to disable delivery. */
  eventQueue?: EventQueue | null;
  /** Configure local meter state with `outpost()` from `@polar-sh/sdk/outpost`. */
  outpost?: OutpostFactory;
  onEventAck?: EventQueueHooks["onAck"];
  onEventRejected?: EventQueueHooks["onRejected"];
}

export class PolarEventClient<MeterSelector extends Record<string, string | undefined>> {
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
  constructor(
    private readonly client: ClientBase,
    private readonly options: PolarEventOptions,
    private readonly eventSchemas: Readonly<Record<string, EventSchema>> = {},
  ) {
    this.queue = options.eventQueue === undefined ? new MemoryEventQueue() : options.eventQueue;
  }

  /**
   * Enqueue an event and apply it to Outpost when enabled.
   *
   * An event the config declares is sent with the metadata its schema outputs.
   *
   * @param event Event fields with exactly one customer_id or external_customer_id.
   * Member IDs must match the identifier kind. An event without a timestamp is dated now,
   * once, before the queue sees it. A missing external ID is also assigned here.
   * @throws TypeError if customer or member identifiers are inconsistent.
   * @throws InvalidEventError if the metadata doesn't match the event's schema.
   */
  async track(event: EventInput): Promise<void> {
    validateActor(event);
    const queue = this.requireQueue();
    this.begin();
    try {
      const queued = await parseEventMetadata(this.eventSchemas, {
        ...event,
        timestamp: event.timestamp ?? new Date().toISOString(),
        external_id: event.external_id || crypto.randomUUID(),
      });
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
  actor(input: ActorInput): Actor<MeterSelector> {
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
      track: (event) => this.track({ ...event, ...identity }),
      meter: (selector) => this.meter({ ...selector, ...customer }),
      benefit: (selector) => this.benefit({ ...selector, ...identity }),
    };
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
    validateActor(input);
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

  /**
   * Check whether a customer holds a benefit. With a member, a grant to that member or to the
   * customer counts.
   *
   * If enabled, Outpost answers. Otherwise, the customer's grants come from the Polar API.
   *
   * @param input Customer, optional member, and benefit identifiers.
   * @returns The granted benefit with its metadata, or null if the customer does not hold it.
   * @throws TypeError if customer, member or benefit identifiers are inconsistent.
   */
  async benefit(input: ActorInput & BenefitSelector): Promise<GrantedBenefit | null> {
    validateActor(input);
    validateBenefit(input);
    this.begin();
    try {
      try {
        const outpost = await this.startOutpostForRead();
        if (outpost) return await outpost.benefit(input);
      } catch (error) {
        if (!isUnavailable(error)) throw error;
      }
      return await this.grantedBenefit(input);
    } finally {
      if (--this.activeOperations === 0) this.onDrained?.();
    }
  }

  /**
   * Apply a webhook event Polar sent, already checked with `validateWebhook`, to Outpost: a
   * `customer.state_changed` updates the customer's benefits before the next pull.
   *
   * Without Outpost, or while Redis is out of reach, it does nothing: the pull catches up.
   *
   * @throws TypeError if a `customer.state_changed` comes from an API version before 2027-01.
   *
   * @internal
   */
  async apply(event: { type: string }): Promise<void> {
    if (event.type !== "customer.state_changed") return;
    this.begin();
    try {
      const outpost = await this.startOutpost();
      await outpost?.apply(event);
    } catch (error) {
      if (!isUnavailable(error)) throw error;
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

  // The API filters grants by customer and benefit: the member is matched here, so that a grant
  // to the customer counts for each member.
  private async grantedBenefit(
    input: ActorInput & BenefitSelector,
  ): Promise<GrantedBenefit | null> {
    const customer =
      input.customer_id != null
        ? { customer_id: input.customer_id }
        : { external_customer_id: input.external_customer_id };
    for (let page = 1; ; page++) {
      const request = this.client.buildRequest(
        "GET",
        "/v1/benefit-grants/",
        {},
        {
          ...customer,
          benefit_id: input.benefit_id,
          external_benefit_id: input.external_benefit_id,
          is_granted: true,
          limit: GRANTS_PAGE_SIZE,
          page: page > 1 ? page : undefined,
        },
      );
      const response = await this.client.sendRequest(request);
      const { items, pagination } = await this.client.parseResponse<GrantsPage>(response, "json");
      const held = items.find(
        (grant) =>
          grant.manually_revoked_at === null &&
          (grant.member_id === null ||
            (input.member_id != null
              ? grant.member_id === input.member_id
              : input.external_member_id != null
                ? grant.member?.external_id === input.external_member_id
                : true)),
      );
      if (held)
        return {
          id: held.benefit.id,
          external_id: held.benefit.external_id,
          metadata: held.benefit.metadata,
        };
      if (page >= pagination.max_page) return null;
    }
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
