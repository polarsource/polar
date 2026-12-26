import type { MeterProvider } from "@opentelemetry/sdk-metrics";
import type { TracerProvider } from "@opentelemetry/sdk-trace";

import type {
  Attributes,
  Counter,
  Gauge,
  Histogram,
  Span,
  SpanContext,
  Tracer,
} from "@opentelemetry/api";
import type { Redis, ChainableCommander } from "ioredis";
import { createHash, randomUUID } from "node:crypto";
import { once } from "node:events";
import { setTimeout as sleep } from "node:timers/promises";

import { DEFAULT_TIMEOUT, backOff, connectRedis, createRedis, extendLock, releaseLock, takeLock } from "../redis";
import type { OutpostFactory } from "../metering/client";
import { type DropReason, UnknownMeterError, retryAfterMs } from "../metering/errors";
import type { EventInput } from "../metering/event";
import type { GrantedBenefit } from "../benefit";
import type { CustomerMeter, MeterSelector } from "../metering/meter";

import { ClientBase, PolarClientError, PolarError, PolarRateLimitError } from "../base";
import { customerKey, parseEvent, parseTimestamp } from "./event";
import {
  NotReadyError,
  PolarOutpostError,
  RefusedError,
  UnavailableRedisError,
  isRedisConnectionError,
  redisUnavailable,
} from "./errors";
import {
  COLD_PREFIX,
  consumedUnits,
  decodeState,
  isReady,
  setStatistic,
  statisticsOf,
  type Read,
  type State,
} from "./state";
import {
  matchEvent,
  withMatchers,
  isReducible,
  getBucketStart,
  BUCKET_SIZE,
  type Reducer,
  type ReducerMeter,
  type ReducerMatchers,
  type BucketStatistics,
  emptyStatistics,
  addStatistics,
  lastEntry,
  uniqueValues,
} from "./reducer";
import {
  READ_STATES_SCRIPT,
  PREPARE_SNAPSHOT_SCRIPT,
  PUSH_TELEMETRY_SCRIPT,
  WRITE_BUCKET_SCRIPT,
  APPLY_SNAPSHOT_SCRIPT,
  COMMIT_PULL_SCRIPT,
  CONFIRM_SCRIPT,
  APPLY_GRANTS_SCRIPT,
  READ_GRANTS_SCRIPT,
} from "./scripts";
import type { TelemetryBuffer } from "./telemetry";

// Shared by every Outpost SDK: sdk/generator/redis/constants.toml says what each one means.
const KEY_VERSION = "{{ redis_constants.outpost_key_version }}";
const TIMEOUT = DEFAULT_TIMEOUT;
const SNAPSHOT_TIMEOUT = {{ redis_constants.outpost_snapshot_timeout }};
const CONFIRM_TIMEOUT = {{ redis_constants.outpost_confirm_timeout }};
const CONFIRM_BATCH = {{ redis_constants.outpost_confirm_batch }};
const REPORT_INTERVAL = {{ redis_constants.outpost_report_interval }};
const SPAN_SAMPLE_RATE = {{ redis_constants.outpost_span_sample_rate }};
const TELEMETRY_CAP = {{ redis_constants.outpost_telemetry_cap }};
const RELAY_LOCK_TTL = {{ redis_constants.outpost_relay_lock_ttl }};
const POLL_INTERVAL = {{ redis_constants.outpost_poll_interval }};
const PULL_INTERVAL = {{ redis_constants.outpost_pull_interval }};
const PULL_LOCK_TTL = {{ redis_constants.outpost_pull_lock_ttl }};
const PULL_RETRY_DELAY = {{ redis_constants.outpost_pull_retry_delay }};
const MAX_PULL_RETRY_DELAY = {{ redis_constants.outpost_max_pull_retry_delay }};
const PULL_LIMIT = {{ redis_constants.outpost_pull_limit }};
const PULL_CONCURRENCY = {{ redis_constants.outpost_pull_concurrency }};
const SNAPSHOT_BATCH = {{ redis_constants.outpost_snapshot_batch }};
const FETCH_BATCH_WINDOW = {{ redis_constants.outpost_fetch_batch_window }};
const FETCH_CONCURRENCY = {{ redis_constants.outpost_fetch_concurrency }};
const FETCH_RETRY_DELAY = {{ redis_constants.outpost_fetch_retry_delay }};
const PULL_CHECK_INTERVAL = {{ redis_constants.outpost_pull_check_interval }};
type Customer = Parameters<typeof customerKey>[0];
interface MeterVersion {
  meter: ReducerMeter;
  usage: Reducer;
  credit?: Reducer;
}
interface Snapshot {
  reducer_id: string;
  customer_id: string | null;
  external_customer_id: string | null;
  customer_exists: boolean;
  // The customer is billed on the reducer's meter version.
  is_billed?: boolean;
  cold_until: number;
  version: number;
  count: number;
  sum: number;
  min: number | null;
  max: number | null;
  // A unique reducer's values: their 16-byte hashes in base64.
  unique_hashes?: string | null;
  // A last reducer's latest value, and its event's timestamp in microseconds.
  last?: number | null;
  last_at?: number | null;
}
interface ConfirmBucket {
  bucket_start: number;
  ids: string[];
}
interface Confirmed {
  buckets: ConfirmBucket[];
  // Read with the ids: it counts exactly those.
  snapshot: Snapshot;
}
interface SnapshotBenefit {
  id: string;
  external_id: string | null;
  // Both null for a grant to the customer, which counts for each of its members.
  member_id: string | null;
  external_member_id: string | null;
}
interface GrantsSnapshot {
  customer_id: string | null;
  external_customer_id: string | null;
  customer_exists: boolean;
  version: number;
  benefits: SnapshotBenefit[];
}
// The fields of `customer.state_changed` Outpost applies, in API version 2027-01 or later.
interface CustomerStateChanged {
  timestamp: string;
  data: {
    id: string;
    external_id: string | null;
    deleted_at: string | null;
    granted_benefits: {
      benefit_id: string;
      external_benefit_id: string | null;
      member_id?: string | null;
      external_member_id?: string | null;
    }[];
    active_meters: { meter_id: string; credited_units: number }[];
  };
}

/** The grants snapshots of a customer's state webhook: one for each of its IDs. */
export const grantsSnapshots = (event: CustomerStateChanged): GrantsSnapshot[] => {
  const { id, external_id, deleted_at, granted_benefits } = event.data;
  const benefits = granted_benefits.map(({ member_id, external_member_id, ...grant }) => {
    if (member_id === undefined || external_member_id === undefined)
      throw new TypeError("customer.state_changed lists each grant's member from API version 2027-01");
    return { id: grant.benefit_id, external_id: grant.external_benefit_id, member_id, external_member_id };
  });
  // The webhook's timestamp, on Polar's database clock like a pulled snapshot's version.
  const version = parseTimestamp(event.timestamp);
  const identities: Pick<GrantsSnapshot, "customer_id" | "external_customer_id">[] = [
    { customer_id: id, external_customer_id: null },
  ];
  if (external_id !== null) identities.push({ customer_id: null, external_customer_id: external_id });
  return identities.map((identity) => ({
    ...identity,
    customer_exists: deleted_at === null,
    version,
    benefits,
  }));
};
interface Changes {
  changes: Snapshot[];
  grants?: GrantsSnapshot[];
  cursor: string;
  has_more: boolean;
  // Changes were missed: every snapshot may be stale.
  reset: boolean;
  configuration_changed: boolean;
  // Seconds.
  next_poll_in: number;
}
// What Polar said of the pending events a snapshot seals.
interface Confirmation {
  snapshot: Snapshot;
  started: number;
  age: number;
  messages: number;
  asked: number;
  askedIds: Map<number, string[]>;
  confirmed: Map<number, string[]>;
}
interface OutpostRedis extends Redis {
  outpostReadStates(numberOfKeys: number, ...args: string[]): Promise<unknown[]>;
  outpostPrepareSnapshot(
    key: string,
    missingKey: string,
    pulled: string,
    coldUntil: number,
  ): Promise<string[] | null>;
  outpostPushTelemetry(
    spansKey: string,
    metricsKey: string,
    ...args: (string | number | Buffer)[]
  ): Promise<number>;
  outpostConfirm(numberOfKeys: number, ...args: (string | number)[]): Promise<number[]>;
  outpostApplySnapshot(numberOfKeys: number, ...args: (string | number)[]): Promise<string[] | null>;
  outpostCommitPull(
    key: string,
    lockKey: string,
    ...args: (string | number)[]
  ): Promise<number>;
  outpostApplyGrants(
    key: string,
    missingKey: string,
    ...args: (string | number)[]
  ): Promise<number>;
  outpostReadGrants(numberOfKeys: number, ...args: string[]): Promise<unknown[]>;
}
interface OutpostPipeline extends ChainableCommander {
  outpostWriteBucket(
    key: string,
    pendingKey: string,
    settledKey: string,
    ...args: (string | number)[]
  ): this;
  outpostConfirm(numberOfKeys: number, ...args: (string | number)[]): this;
  outpostApplySnapshot(key: string, ...args: (string | number)[]): this;
}

interface Settlement {
  identity: string;
  bucketStart: number;
  ids: string[];
}

// The arguments of one CONFIRM call settling every group, with its number of keys first.
const confirmArguments = (
  prefix: string,
  mode: "" | "ack" | "reject" | "confirm",
  settlements: Settlement[],
): [number, ...(string | number)[]] => [
  settlements.length * (mode === "" ? 2 : 3),
  ...settlements.flatMap(({ identity, bucketStart }) => [
    `${prefix}:state:${identity}`,
    `${prefix}:pending:${identity}:${bucketStart}`,
    ...(mode === "" ? [] : [`${prefix}:settled:${identity}:${bucketStart}`]),
  ]),
  mode,
  ...settlements.flatMap(({ bucketStart, ids }) => [bucketStart, ids.length, ...ids]),
];

const eachAtMost = async <T>(
  items: T[],
  limit: number,
  work: (item: T) => Promise<void>,
): Promise<void> => {
  let next = 0;
  // Every worker ends before a failure goes up: the caller's cleanup must not run under them.
  const workers = await Promise.allSettled(
    Array.from({ length: Math.min(limit, items.length) }, async () => {
      while (next < items.length) await work(items[next++]);
    }),
  );
  const failed = workers.find((worker) => worker.status === "rejected");
  if (failed) throw failed.reason;
};
const waitAtMost = async (promise: Promise<unknown>, milliseconds: number): Promise<void> => {
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([
    promise,
    new Promise((resolve) => {
      timer = setTimeout(resolve, milliseconds);
    }),
  ]);
  clearTimeout(timer);
};
// Extends a lock at most once per quarter of its time to live: it stays held, and a page of
// snapshots does not cost a command each.
const throttled = (extend: () => Promise<unknown>, ttl: number): (() => Promise<unknown>) => {
  let extended = Date.now();
  return async () => {
    if (Date.now() - extended < ttl / 4) return;
    extended = Date.now();
    await extend();
  };
};

const isClose = (a: number, b: number): boolean =>
  Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b));

const reportLocalValue = (
  span: Span,
  snapshot: Snapshot,
  replaced: string[],
  // The state before the transaction settled confirmed events out of the pending part.
  before?: Record<string, string>,
): void => {
  const fields: Record<string, string> = {};
  for (let index = 0; index < replaced.length; index += 2)
    fields[replaced[index]] = replaced[index + 1];
  if (fields.cold_until === undefined) return;
  const previous = Number(fields.cold_until);
  const local = emptyStatistics();
  const buckets = new Map<string, BucketStatistics>();
  const pending = new Map<string, BucketStatistics>();
  for (const [field, value] of Object.entries(before ?? fields)) {
    if (field.startsWith(COLD_PREFIX)) {
      setStatistic(local, field.slice(COLD_PREFIX.length), value);
      continue;
    }
    const [kind, start, statistic] = field.split(":");
    if ((kind !== "bucket" && kind !== "pending") || Number(start) >= snapshot.cold_until) continue;
    const group = kind === "bucket" ? buckets : pending;
    const statistics = group.get(start) ?? emptyStatistics();
    setStatistic(statistics, statistic, value);
    group.set(start, statistics);
  }
  // A bucket already cold before this snapshot was read by its pending part only.
  for (const [start, bucket] of buckets)
    addStatistics(
      local,
      Number(start) < previous ? (pending.get(start) ?? emptyStatistics()) : bucket,
    );
  span.setAttributes({
    "outpost.local.cold_until": previous,
    "outpost.local.count": local.count,
    "outpost.local.sum": local.sum,
    "outpost.snapshot.count": snapshot.count,
    "outpost.snapshot.sum": snapshot.sum,
    "outpost.snapshot.delta":
      local.count !== snapshot.count ||
      !isClose(local.sum, snapshot.sum) ||
      local.min !== snapshot.min ||
      local.max !== snapshot.max ||
      (local.last?.at ?? null) !== (snapshot.last_at ?? null) ||
      (local.last?.value ?? null) !== (snapshot.last ?? null),
  });
  for (const statistic of ["min", "max"] as const) {
    const localValue = local[statistic];
    if (localValue !== null) span.setAttribute(`outpost.local.${statistic}`, localValue);
    const snapshotValue = snapshot[statistic];
    if (snapshotValue !== null) span.setAttribute(`outpost.snapshot.${statistic}`, snapshotValue);
  }
};

// The reset count of a state whose snapshot Polar did not confirm.
const UNCONFIRMED = -1;
const MAX_CONFIRM_ATTEMPTS = 5;

export const TELEMETRY_ENV = "POLAR_OUTPOST_TELEMETRY";

const isTelemetryEnabled = (): boolean => process.env[TELEMETRY_ENV] !== "0";

// Loaded once, by the first instance that sends telemetry: the others in the process share it.
let telemetryModule: Promise<typeof import("./telemetry")> | undefined;
const loadTelemetry = () => (telemetryModule ??= import("./telemetry"));

// What a span is without telemetry: OpenTelemetry is an optional peer dependency.
const NO_SPAN_CONTEXT: SpanContext = {
  traceId: "00000000000000000000000000000000",
  spanId: "0000000000000000",
  traceFlags: 0,
};
const NO_SPAN: Span = {
  spanContext: () => NO_SPAN_CONTEXT,
  setAttribute: () => NO_SPAN,
  setAttributes: () => NO_SPAN,
  addEvent: () => NO_SPAN,
  addLink: () => NO_SPAN,
  addLinks: () => NO_SPAN,
  setStatus: () => NO_SPAN,
  updateName: () => NO_SPAN,
  end: () => {},
  isRecording: () => false,
  recordException: () => {},
};

export const isSampled = (traceId: string): boolean =>
  Number.parseInt(traceId.slice(-8), 16) % SPAN_SAMPLE_RATE === 0;

const customerArguments = (customer: string): Customer => {
  const separator = customer.indexOf(":");
  return {
    [customer.startsWith("customer:") ? "customer_id" : "external_customer_id"]: customer.slice(
      separator + 1,
    ),
  };
};

export interface OutpostOptions {
  client: Pick<ClientBase, "buildRequest" | "sendRequest" | "parseResponse" | "workloadIdentityResource">;
  /** How long a read of a cold customer waits for its first snapshot, in milliseconds. */
  snapshotTimeout?: number;
  /**
   * How long a confirm request waits for Polar, in milliseconds. Defaults to 2000; the snapshot
   * then applies with the events still pending.
   */
  confirmTimeout?: number;
}
export class Outpost {
  private redis?: OutpostRedis;
  private readonly onRedisClose = () => {
    this.event("outpost.redis.disconnect", new Error("Redis connection closed"));
  };
  private _connectionId?: string;
  private tracerProvider?: TracerProvider;
  private tracer?: Tracer;
  private meterProvider?: MeterProvider;
  private ingestDuration?: Histogram;
  private ingestBuckets?: Counter;
  private readDuration?: Histogram;
  private redisMemory?: Gauge;
  private redisKeys?: Gauge;
  private reducers: Reducer[] = [];
  private matchers: ReducerMatchers = [];
  // Every version of the organization's benefits, by ID.
  private benefits = new Map<string, GrantedBenefit>();
  private readonly requesting = new Map<string, Promise<void>>();
  private telemetry?: typeof import("./telemetry");
  private readonly telemetryBuffer: TelemetryBuffer = { spans: [], metrics: [] };
  private queued: { identity: string; done: () => void }[] = [];
  private fetchTimer?: ReturnType<typeof setTimeout>;
  private fetchedPoll?: Promise<string | null>;
  private isConfigured = false;
  private prefix = KEY_VERSION;
  private telemetryTimer?: ReturnType<typeof setInterval>;
  private pullTimer?: ReturnType<typeof setInterval>;
  private pulledAt = 0;
  private pullInterval = PULL_INTERVAL;
  private pulling?: Promise<void>;
  private relaying?: Promise<void>;
  private releaseFlush?: () => void;
  private pullRetryAt = 0;
  // The configuration's revision in the pull hash, as of the configuration this instance runs.
  private configurationRevision: number | null = null;
  // How many times Polar's changes went past their retention, as of the last read of the pull hash.
  private resets: number | null = null;
  private failure?: PolarOutpostError;
  private failedAt = 0;
  private applying: Promise<unknown> = Promise.resolve();

  constructor(
    private readonly redisSource: string | Redis,
    private readonly options: OutpostOptions,
  ) {}

  get redisUrl(): string | undefined {
    return typeof this.redisSource === "string" ? this.redisSource : undefined;
  }

  /** @internal */
  redisForUrl(url: string | undefined): Redis | undefined {
    if (url !== undefined && url === this.redisUrl) return this.redis;
    return undefined;
  }

  get connectionId(): string | undefined {
    return this._connectionId;
  }

  get connected(): boolean {
    return (
      !this.failure &&
      this.redis?.status === "ready" &&
      this.isConfigured
    );
  }

  async start(): Promise<this> {
    // Loaded before the guard: from it to this.redis, start runs without yielding, so a start that
    // overlaps this one finds this.redis set.
    const telemetry = isTelemetryEnabled() ? (this.telemetry ??= await loadTelemetry()) : undefined;
    if (this.redis) throw new Error("Outpost is already connected");
    this.failure = undefined;
    this.pullRetryAt = 0;
    this.configurationRevision = null;
    this.resets = null;
    this.isConfigured = false;
    this.applying = Promise.resolve();
    if (telemetry) {
      this.tracerProvider = telemetry.createTracerProvider(this.telemetryBuffer);
      this.tracer = this.tracerProvider.getTracer("polar.outpost");
      this.meterProvider = telemetry.createMeterProvider(this.telemetryBuffer);
      const meter = this.meterProvider.getMeter("polar.outpost");
      this.ingestDuration = meter.createHistogram("outpost.ingest.duration", { unit: "s" });
      this.ingestBuckets = meter.createCounter("outpost.ingest.buckets");
      this.readDuration = meter.createHistogram("outpost.read.duration", { unit: "s" });
      this.redisMemory = meter.createGauge("outpost.redis.memory", { unit: "By" });
      this.redisKeys = meter.createGauge("outpost.redis.keys");
    }
    try {
      const source = this.redisSource;
      this.redis = (typeof source === "string" ? createRedis(source) : source) as OutpostRedis;
      this.redis.defineCommand("outpostReadStates", { lua: READ_STATES_SCRIPT });
      this.redis.defineCommand("outpostPrepareSnapshot", {
        numberOfKeys: 2,
        lua: PREPARE_SNAPSHOT_SCRIPT,
      });
      this.redis.defineCommand("outpostPushTelemetry", {
        numberOfKeys: 2,
        lua: PUSH_TELEMETRY_SCRIPT,
      });
      this.redis.defineCommand("outpostWriteBucket", {
        numberOfKeys: 3,
        lua: WRITE_BUCKET_SCRIPT,
      });
      this.redis.defineCommand("outpostConfirm", { lua: CONFIRM_SCRIPT });
      this.redis.defineCommand("outpostApplySnapshot", { lua: APPLY_SNAPSHOT_SCRIPT });
      this.redis.defineCommand("outpostCommitPull", { numberOfKeys: 2, lua: COMMIT_PULL_SCRIPT });
      this.redis.defineCommand("outpostApplyGrants", {
        numberOfKeys: 2,
        lua: APPLY_GRANTS_SCRIPT,
      });
      this.redis.defineCommand("outpostReadGrants", { lua: READ_GRANTS_SCRIPT });
      const redis = this.redis;
      redis.on("close", this.onRedisClose);
      if (typeof source === "string") {
        await this.trace(
          "outpost.redis.connect",
          () => connectRedis(redis),
          { "outpost.redis.connection": "primary" },
        ).catch((error: unknown) => {
          throw redisUnavailable(error);
        });
      }
      // Keys carry the organization: organizations can share a Redis.
      await this.configure();
      this._connectionId = randomUUID();
      await this.loadPull().catch((error: unknown) => {
        throw redisUnavailable(error);
      });
      // A long-running process pulls on time, reads or not.
      this.pullTimer = setInterval(() => void this.refresh().catch(() => {}), PULL_CHECK_INTERVAL);
      this.telemetryTimer = setInterval(() => void this.flushTelemetry(), REPORT_INTERVAL);
      this.requireRunning();
      return this;
    } catch (error) {
      await this.close();
      throw error;
    }
  }

  async close(): Promise<void> {
    clearInterval(this.telemetryTimer);
    clearInterval(this.pullTimer);
    await this.inFlight();
    const redis = this.redis;
    const owned = typeof this.redisSource === "string" ? redis : undefined;
    if (owned) this.event("outpost.redis.disconnect");
    const tracerProvider = this.tracerProvider;
    const meterProvider = this.meterProvider;
    this.tracerProvider = undefined;
    this.tracer = undefined;
    this.meterProvider = undefined;
    this.ingestDuration = undefined;
    this.ingestBuckets = undefined;
    this.readDuration = undefined;
    this.redisMemory = undefined;
    this.redisKeys = undefined;
    // Their last exports land in the buffer, which the shared Redis takes before it closes.
    await Promise.all([tracerProvider?.shutdown(), meterProvider?.shutdown()]);
    await this.pushTelemetry();
    this._connectionId = undefined;
    this.redis = undefined;
    redis?.off("close", this.onRedisClose);
    // disconnect() stops a connection that is not up without ever emitting "end".
    const closed =
      !owned || ["end", "reconnecting", "wait"].includes(owned.status)
        ? Promise.resolve()
        : once(owned, "end");
    owned?.disconnect();
    await Promise.allSettled([closed, this.applying, ...this.requesting.values()]);
    this.requesting.clear();
    this.reducers = [];
    this.matchers = [];
    this.benefits.clear();
  }

  async [Symbol.asyncDispose](): Promise<void> {
    await this.close();
  }

  /**
   * Reject an event Outpost cannot reconcile with Polar.
   *
   * @throws TypeError when the event has no external_id.
   */
  validate(event: EventInput): void {
    if (!event.external_id) throw new TypeError("Outpost needs an external_id on every event");
  }

  async track(event: EventInput): Promise<void> {
    const redis = this.requireRunning();
    const started = performance.now();
    let outcome = "ok";
    try {
      this.validate(event);
      const parsed = parseEvent(event);
      const bucketStart = getBucketStart(parsed.timestamp);
      const matches = matchEvent(this.matchers, parsed);
      this.ingestBuckets?.add(matches.length);
      if (!matches.length) return;
      const pipeline = redis.pipeline() as OutpostPipeline;
      for (const match of matches) {
        const identity = `${parsed.customer}:${match.reducer}`;
        pipeline.outpostWriteBucket(
          `${this.prefix}:state:${identity}`,
          `${this.prefix}:pending:${identity}:${bucketStart}`,
          `${this.prefix}:settled:${identity}:${bucketStart}`,
          bucketStart,
          match.value ?? "",
          event.external_id!,
        );
      }
      const results = await pipeline.exec().catch((error: unknown) => {
        throw redisUnavailable(error);
      });
      if (results === null) throw new UnavailableRedisError();
      const failed = results.find(([error]) => error)?.[0];
      if (failed) throw redisUnavailable(failed);
    } catch (error) {
      outcome = "error";
      throw error;
    } finally {
      const attributes = { "outpost.outcome": outcome };
      this.ingestDuration?.record((performance.now() - started) / 1000, attributes);
    }
  }

  async meter(input: Customer & MeterSelector): Promise<CustomerMeter | null> {
    return this.measureRead("meter", async (read) => {
      const customer = customerKey(input);
      this.requireRunning();
      await this.refresh();
      const versions = this.findVersions(input);
      if (!versions.length) {
        read.outcome = "unknown_meter";
        throw new UnknownMeterError(
          `Outpost reduces no meter ${input.meter_id ?? input.external_meter_id}`,
        );
      }
      const reducers = versions.flatMap(({ usage, credit }) => (credit ? [usage, credit] : [usage]));
      const reads = await this.read(customer, reducers, reducers.map(statisticsOf));
      if (reads.includes("missing")) {
        read.outcome = "unknown_customer";
        return null;
      }
      const states = reads as State[];
      // A balance without its credits would read as overdrawn.
      if (states.some((state) => state.coldUntil === undefined))
        throw new NotReadyError("Customer snapshot is not ready");
      read.outcome = "ready";
      const stateOf = (reducer: Reducer) => states[reducers.indexOf(reducer)];
      const billed = versions.filter(({ usage }) => stateOf(usage).is_billed);
      // A customer moving to another version can be billed on both until Polar's snapshots
      // of the move all arrive: the current version wins. Billed on none: the current one too.
      const candidates = billed.length ? billed : versions;
      const { meter, usage, credit } = candidates.find(({ meter }) => meter.is_current) ?? candidates[0];
      const consumed = consumedUnits(stateOf(usage), usage.aggregation.func);
      const credited = credit ? consumedUnits(stateOf(credit), credit.aggregation.func) : 0;
      return {
        ...(input.customer_id !== undefined
          ? { customer_id: input.customer_id }
          : { external_customer_id: input.external_customer_id }),
        meter_id: meter.id,
        consumed_units: consumed,
        credited_units: credited,
        balance: credited - consumed,
      };
    });
  }

  async actor(input: Customer): Promise<void> {
    return this.measureRead("actor", async (read) => {
      this.requireRunning();
      await this.refresh();
      // Readiness alone: no statistic of any state.
      const reads = await this.read(
        customerKey(input),
        this.reducers,
        this.reducers.map(() => ""),
      );
      read.outcome = !reads.every(isReady)
        ? "not_ready"
        : reads.includes("missing")
          ? "unknown_customer"
          : "ready";
    });
  }

  /**
   * The benefit the customer holds, with its metadata, or null. With a member, a grant to that
   * member or to the customer counts.
   */
  async benefit(
    input: Customer &
      ({ member_id?: string | null; external_member_id?: never } | { member_id?: never; external_member_id?: string | null }) &
      ({ benefit_id: string; external_benefit_id?: never } | { benefit_id?: never; external_benefit_id: string }),
  ): Promise<GrantedBenefit | null> {
    return this.measureRead("benefit", async (read) => {
      const customer = customerKey(input);
      this.requireRunning();
      await this.refresh();
      const base =
        input.benefit_id !== undefined ? `id:${input.benefit_id}` : `external:${input.external_benefit_id}`;
      const fields =
        input.member_id != null
          ? [`${base}:`, `${base}:m:${input.member_id}`]
          : input.external_member_id != null
            ? [`${base}:`, `${base}:x:${input.external_member_id}`]
            : [base];
      const held = await this.readGrants(customer, fields);
      read.outcome = held === "missing" ? "unknown_customer" : "ready";
      if (held === null || held === "missing") return null;
      // A benefit created since the configuration was read: its metadata comes with the next one.
      return this.benefits.get(held) ?? { id: held, external_id: input.external_benefit_id ?? null, metadata: {} };
    });
  }

  /**
   * Applies a webhook event Polar sent, already checked with `validateWebhook`. A
   * `customer.state_changed` replaces the grants and credits of a customer Outpost holds, so
   * `benefit()` and `meter()` answer them before the next pull. Any other event is ignored.
   *
   * @internal
   */
  async apply(event: { type: string }): Promise<void> {
    if (event.type !== "customer.state_changed") return;
    const stateChanged = event as unknown as CustomerStateChanged;
    const snapshots = grantsSnapshots(stateChanged);
    this.requireRunning();
    const credits = stateChanged.data.active_meters.flatMap(({ meter_id, credited_units }) => {
      const reducer = this.findReducer("credit", meter_id);
      return reducer ? [{ reducer_id: reducer.id, sum: credited_units }] : [];
    });
    // Polar counts every credit, so their sum alone replaces the credit reducer's state.
    const creditSnapshots = snapshots.flatMap(
      ({ customer_id, external_customer_id, customer_exists, version }) =>
        credits.map((credit) => ({
          ...credit,
          customer_id,
          external_customer_id,
          customer_exists,
          version,
          cold_until: version,
          count: 0,
          min: null,
          max: null,
        })),
    );
    await Promise.all([
      ...snapshots.map((snapshot) => this.receiveGrants(snapshot, true, null)),
      ...creditSnapshots.map((snapshot) => this.receiveSnapshot(snapshot, true, null)),
    ]);
  }

  /** Wait for in-flight snapshot and customer fetch work. */
  async flush(): Promise<void> {
    this.releaseFlush?.();
    const released = new Promise<void>((resolve) => (this.releaseFlush = resolve));
    await Promise.race([this.inFlight(), released]);
  }

  async onAck(events: EventInput[]): Promise<void> {
    const groups = this.settlements(events);
    if (!groups.length) return;
    const waiting = await this.requireRedis().outpostConfirm(
      ...confirmArguments(this.prefix, "ack", groups),
    );
    // Polar holds these events, but no snapshot counts them yet: ask for one now rather than at
    // the customer's next change, which may never come.
    for (const position of waiting) void this.fetch(groups[position - 1].identity);
  }

  async onRejected(events: EventInput[], reason: DropReason): Promise<void> {
    if (reason !== "permanent_error") return;
    const groups = this.settlements(events);
    if (groups.length)
      await this.requireRedis().outpostConfirm(...confirmArguments(this.prefix, "reject", groups));
  }

  // Hands this instance's telemetry to the shared Redis, where the next pull sends it to Polar.
  async flushTelemetry(): Promise<void> {
    await Promise.all([this.tracerProvider?.forceFlush(), this.meterProvider?.forceFlush()]);
    await this.pushTelemetry();
  }

  private requireRedis(): OutpostRedis {
    if (!this.redis) throw new Error("Call Outpost.start() before using Outpost");
    return this.redis;
  }

  // What the merchant calls fails while the instance is stopped. The pull goes on behind it,
  // at its backoff: one that succeeds ends the failure.
  private requireRunning(): OutpostRedis {
    if (this.failure) {
      void this.refresh().catch(() => {});
      throw this.failure;
    }
    return this.requireRedis();
  }

  // A pull that succeeded since the failure, on this instance or another, ends it.
  private pulled(at: number): void {
    this.pulledAt = at;
    if (this.failure && at > this.failedAt) this.failure = undefined;
  }

  private failUnlessTransient(error: unknown): void {
    if (error instanceof RefusedError || !(error instanceof PolarError || isRedisConnectionError(error)))
      this.fail(error);
  }

  private fail(error: unknown): void {
    this.failure =
      error instanceof PolarOutpostError ? error : new PolarOutpostError("Outpost stopped", { cause: error });
    this.failedAt = Date.now();
  }

  private get pullKey(): string {
    return `${this.prefix}:pull`;
  }

  private get pullLockKey(): string {
    return `${this.prefix}:pull:lock`;
  }

  private get coldKey(): string {
    return `${this.prefix}:cold`;
  }

  private get coldLockKey(): string {
    return `${this.prefix}:cold:lock`;
  }

  // Share configuration across instances using the same token or WIF resource.
  private get configurationKey(): string {
    const [url, { headers }] = this.options.client.buildRequest("GET", "/v1/outpost/configuration");
    const sent = new Headers(headers);
    const identity = createHash("sha256")
      .update(JSON.stringify([url, this.options.client.workloadIdentityResource ?? sent.get("authorization"), sent.get("polar-organization")]))
      .digest("hex");
    return `${KEY_VERSION}:configuration:${identity}`;
  }

  private telemetryKey(kind: "spans" | "metrics"): string {
    return `${this.prefix}:telemetry:${kind}`;
  }

  private missingKey(identity: string): string {
    return `${this.prefix}:missing:${identity}`;
  }

  private fetchKey(identity: string): string {
    return `${this.prefix}:fetch:${identity}`;
  }

  private async request<T>(
    method: string,
    path: string,
    { query, body, timeout }: { query?: Record<string, string | number>; body?: unknown; timeout?: number } = {},
  ): Promise<T> {
    const { client } = this.options;
    const response = await client.sendRequest(
      client.buildRequest(method, path, undefined, query, body),
      timeout === undefined ? undefined : { timeout: timeout / 1000 },
    );
    if (response.status === 401 || response.status === 403) throw new RefusedError();
    // Only a 2xx carries Polar's answer: a redirect is a failure that may pass.
    if (response.status >= 300 && response.status < 400)
      throw new PolarError(`Polar answered ${response.status}`);
    return client.parseResponse<T>(response, "json");
  }

  // From "redis", the organization's copy: every token of the organization reloads it once the
  // pull hash says the configuration changed. False when Redis holds none.
  private async configure(from: "redis" | "polar" | "either" = "either"): Promise<boolean> {
    const redis = this.requireRedis();
    const unavailable = (error: unknown) => {
      throw redisUnavailable(error);
    };
    const key = from === "redis" ? `${this.prefix}:configuration` : this.configurationKey;
    const stored = from === "polar" ? null : await redis.get(key).catch(unavailable);
    if (!stored && from === "redis") return false;
    const configuration: { organization_id: string; reducers: Reducer[]; benefits?: GrantedBenefit[] } = stored
      ? JSON.parse(stored)
      : await this.request("GET", "/v1/outpost/configuration");
    const { organization_id, reducers, benefits = [] } = configuration;
    if (!stored) {
      const json = JSON.stringify(configuration);
      await redis.set(this.configurationKey, json).catch(unavailable);
      // Only the pull writes the organization's copy: a fetch at start may be older than it.
      if (from === "polar")
        await redis
          .set(`${KEY_VERSION}:${organization_id}:configuration`, json)
          .catch(unavailable);
    }
    this.prefix = `${KEY_VERSION}:${organization_id}`;
    this.reducers = reducers.filter(isReducible);
    this.matchers = withMatchers(this.reducers);
    this.benefits = new Map(benefits.map((benefit) => [benefit.id, benefit]));
    this.isConfigured = true;
    return true;
  }

  private findReducer(kind: Reducer["kind"], meterId: string): Reducer | undefined {
    return this.reducers.find(
      (reducer) => reducer.kind === kind && reducer.meters?.some((meter) => meter.id === meterId),
    );
  }

  private findVersions(selector: MeterSelector): MeterVersion[] {
    return this.reducers.flatMap((usage) =>
      usage.kind !== "usage"
        ? []
        : (usage.meters ?? [])
            .filter((meter) =>
              selector.meter_id !== undefined
                ? meter.id === selector.meter_id
                : meter.external_id === selector.external_meter_id,
            )
            .map((meter) => ({ meter, usage, credit: this.findReducer("credit", meter.id) })),
    );
  }

  // Reads the customer's states from Redis. One Polar has no snapshot of yet is asked for once,
  // then read again each time the fleet ends a fetch.
  private async read(customer: string, reducers: Reducer[], statistics: string[]): Promise<Read[]> {
    const deadline = Date.now() + (this.options.snapshotTimeout ?? SNAPSHOT_TIMEOUT);
    let { reads, fetched } = await this.load(customer, reducers, statistics);
    // Polar sends no snapshot without a connection.
    if (!this.connected) return reads;
    // A state confirmed before the last reset serves the read while Polar confirms it again.
    reducers.forEach((reducer, index) => {
      if (!isReady(reads[index]) || this.isStale(reads[index])) void this.fetch(`${customer}:${reducer.id}`);
    });
    for (;;) {
      if (reads.every(isReady) || Date.now() >= deadline) return reads;
      let count = fetched;
      while (count === fetched && Date.now() < deadline) count = await this.nextFetchedCount();
      ({ reads, fetched } = await this.load(customer, reducers, statistics));
    }
  }

  // The fleet counts the batches of cold customers it fetched. One look every POLL_INTERVAL,
  // whatever the number of reads waiting on this instance.
  private nextFetchedCount(): Promise<string | null> {
    this.fetchedPoll ??= sleep(POLL_INTERVAL)
      .then(() =>
        this.requireRunning()
          .hget(this.pullKey, "fetched")
          .catch((error: unknown) => {
            throw redisUnavailable(error);
          }),
      )
      .finally(() => (this.fetchedPoll = undefined));
    return this.fetchedPoll;
  }

  // One command: each reducer's state, with only the statistics the read adds up, unless Polar
  // does not know the customer, and the fleet's fetch count.
  private async load(
    customer: string,
    reducers: Reducer[],
    statistics: string[],
  ): Promise<{ reads: Read[]; fetched: string | null }> {
    const keys = reducers.flatMap((reducer) => {
      const identity = `${customer}:${reducer.id}`;
      return [`${this.prefix}:state:${identity}`, this.missingKey(identity)];
    });
    const results = await this.requireRunning()
      .outpostReadStates(keys.length + 1, ...keys, this.pullKey, ...statistics)
      .catch((error: unknown) => {
        throw redisUnavailable(error);
      });
    const resets = results[reducers.length] as string | null;
    this.resets = resets === null ? null : Number(resets);
    const reads = reducers.map((_, index): Read => {
      const [retryAt, state] = results[index] as [string | null, string[]];
      return Number(retryAt) > Date.now() ? "missing" : decodeState(state);
    });
    return { reads, fetched: results[reducers.length + 1] as string | null };
  }

  // Reads the customer's grants like its states: asked for once, then read again each time the
  // fleet ends a fetch. The granted benefit's ID, null when none is held.
  private async readGrants(customer: string, fields: string[]): Promise<string | null | "missing"> {
    const deadline = Date.now() + (this.options.snapshotTimeout ?? SNAPSHOT_TIMEOUT);
    const identity = `${customer}:grants`;
    const keys = [`${this.prefix}:grants:${customer}`, this.missingKey(identity), this.pullKey];
    let asked = false;
    for (;;) {
      const [retryAt, version, reset, held, resets, fetched] = await this.requireRunning()
        .outpostReadGrants(keys.length, ...keys, ...fields)
        .catch((error: unknown) => {
          throw redisUnavailable(error);
        });
      this.resets = resets === null ? null : Number(resets);
      if (Number(retryAt) > Date.now()) return "missing";
      const ready = version !== null;
      // Grants confirmed before the last reset serve the check while Polar confirms them again.
      if (!asked && this.connected && (!ready || (reset === null ? null : Number(reset)) !== this.resets)) {
        asked = true;
        void this.fetch(`${customer}:grants`);
      }
      if (ready) return held as string | null;
      if (!this.connected || Date.now() >= deadline)
        throw new NotReadyError("Customer snapshot is not ready");
      let count = fetched;
      while (count === fetched && Date.now() < deadline) count = await this.nextFetchedCount();
    }
  }

  private isStale(read: Read): boolean {
    return read !== "missing" && (read.confirmedAfterResets ?? null) !== this.resets;
  }

  private async measureRead<T>(
    operation: "meter" | "actor" | "benefit",
    run: (read: { outcome: string }) => Promise<T>,
  ): Promise<T> {
    const started = performance.now();
    const read = { outcome: "not_ready" };
    try {
      return await run(read);
    } catch (error) {
      if (error instanceof UnavailableRedisError) read.outcome = "redis_unavailable";
      else if (!(error instanceof NotReadyError || error instanceof UnknownMeterError))
        read.outcome = "error";
      throw error;
    } finally {
      this.readDuration?.record((performance.now() - started) / 1000, {
        "outpost.read.operation": operation,
        "outpost.read.outcome": read.outcome,
      });
    }
  }

  // Queues the identity once. The instance holding the cold lock asks Polar for the fleet's cold
  // customers together and applies their states and grants.
  private fetch(identity: string): Promise<void> {
    let fetching = this.requesting.get(identity);
    if (!fetching) {
      fetching = new Promise<void>((done) => this.queued.push({ identity, done })).finally(() =>
        this.requesting.delete(identity),
      );
      this.requesting.set(identity, fetching);
      this.fetchTimer ??= setTimeout(() => void this.fetchQueued());
    }
    return fetching;
  }

  private async fetchQueued(): Promise<void> {
    this.fetchTimer = undefined;
    const queued = this.queued.splice(0);
    try {
      const redis = this.requireRedis();
      // A customer already queued or asked for stays out of the queue until Polar answers.
      const marking = redis.pipeline();
      for (const { identity } of queued)
        marking.set(this.fetchKey(identity), "1", "PX", TIMEOUT, "NX");
      const marked = await marking.exec().catch((error: unknown) => {
        throw redisUnavailable(error);
      });
      if (marked === null) throw new UnavailableRedisError();
      const failed = marked.find(([error]) => error)?.[0];
      if (failed) throw redisUnavailable(failed);
      const identities = queued
        .filter((_, index) => marked[index]?.[1] === "OK")
        .map(({ identity }) => identity);
      if (identities.length)
        await redis.sadd(this.coldKey, ...identities).catch((error: unknown) => {
          throw redisUnavailable(error);
        });
      await this.drainCold();
    } catch (error) {
      this.failUnlessTransient(error);
    } finally {
      for (const { done } of queued) done();
    }
  }

  // Once it lets go of the lock, the instance looks again: a customer queued while it held the
  // lock is not left behind.
  private async drainCold(): Promise<void> {
    const redis = this.requireRedis();
    for (;;) {
      const token = await takeLock(redis, this.coldLockKey, TIMEOUT);
      if (!token) return;
      try {
        await sleep(FETCH_BATCH_WINDOW);
        const renew = () => extendLock(redis, this.coldLockKey, token, TIMEOUT);
        for (;;) {
          const batches: string[][] = [];
          while (batches.length < FETCH_CONCURRENCY) {
            const identities = await redis.spop(this.coldKey, SNAPSHOT_BATCH);
            if (!identities.length) break;
            batches.push(identities);
          }
          if (!batches.length) break;
          await renew();
          // A few batches at once: the cold start lasts as long as the slowest, not their sum.
          await eachAtMost(batches, FETCH_CONCURRENCY, (identities) =>
            this.fetchBatch(identities, renew),
          );
        }
      } finally {
        // Past its TTL, the lock may be another instance's.
        await releaseLock(redis, this.coldLockKey, token);
      }
      if (!(await redis.scard(this.coldKey))) return;
    }
  }

  private async fetchBatch(identities: string[], renew: () => Promise<unknown>): Promise<void> {
    try {
      // Its clock starts with the batch: a slow fetch does not push back the first extension.
      const renewed = throttled(renew, TIMEOUT);
      const resets = this.resets;
      const states: Record<string, string>[] = [];
      const grants: Customer[] = [];
      for (const identity of identities) {
        const separator = identity.lastIndexOf(":");
        const customer = customerArguments(identity.slice(0, separator));
        const of = identity.slice(separator + 1);
        if (of === "grants") grants.push(customer);
        else states.push({ ...customer, reducer_id: of } as Record<string, string>);
      }
      const deadline = Date.now() + (this.options.snapshotTimeout ?? SNAPSHOT_TIMEOUT);
      // Its reads still wait: a failure that may pass is asked for again until they give up.
      const ask = async <T>(path: string, body: unknown, delay: number): Promise<T[]> => {
        try {
          return await this.request<T[]>("POST", path, { body });
        } catch (error) {
          const wait = retryAfterMs(error) ?? delay;
          if (
            error instanceof RefusedError ||
            (error instanceof PolarClientError && !(error instanceof PolarRateLimitError)) ||
            Date.now() + wait >= deadline
          )
            throw error;
          await sleep(wait);
          await renew();
          return ask<T>(path, body, delay * 2);
        }
      };
      const [snapshots, granted] = await Promise.all([
        states.length
          ? ask<Snapshot>("/v1/outpost/meter-usage", { identities: states }, FETCH_RETRY_DELAY)
          : [],
        grants.length
          ? ask<GrantsSnapshot>("/v1/outpost/benefit-grants", { identities: grants }, FETCH_RETRY_DELAY)
          : [],
      ]);
      // Side by side, as a pulled page: one instance applies the snapshots of the fleet.
      await this.serial(async () => {
        await eachAtMost(snapshots, PULL_CONCURRENCY, async (snapshot) => {
          if (await this.receiveSnapshot(snapshot, false, resets, renew)) await renewed();
        });
        await eachAtMost(granted, PULL_CONCURRENCY, async (snapshot) => {
          if (await this.receiveGrants(snapshot, false, resets)) await renewed();
        });
      });
    } finally {
      await this.requireRedis()
        .pipeline()
        .del(...identities.map((identity) => this.fetchKey(identity)))
        .hincrby(this.pullKey, "fetched", 1)
        .exec()
        .catch(() => {});
    }
  }

  private async inFlight(): Promise<void> {
    await Promise.allSettled([this.pulling, this.applying, ...this.requesting.values()]);
    // The pull that just ended may have started one.
    await this.relaying;
  }

  // The events' ids, by the (customer, reducer, bucket) whose pending usage they settle. An event
  // another SDK queued in a form this one cannot parse settles nothing here: it stays pending
  // until the snapshot that counts it.
  private settlements(events: EventInput[]): Settlement[] {
    const groups = new Map<string, Settlement>();
    for (const event of events) {
      let parsed: ReturnType<typeof parseEvent>;
      try {
        this.validate(event);
        parsed = parseEvent(event);
      } catch {
        continue;
      }
      const bucketStart = getBucketStart(parsed.timestamp);
      for (const match of matchEvent(this.matchers, parsed)) {
        const identity = `${parsed.customer}:${match.reducer}`;
        const key = `${identity}:${bucketStart}`;
        let group = groups.get(key);
        if (!group) groups.set(key, (group = { identity, bucketStart, ids: [] }));
        group.ids.push(event.external_id!);
      }
    }
    return [...groups.values()];
  }

  // Starts the pull once due and no other instance pulled since. Waits for it, at most
  // SNAPSHOT_TIMEOUT, once Redis may be stale, unless the last pull failed.
  private async refresh(): Promise<void> {
    if (!this.pullDue()) return;
    await this.loadPull();
    if (!this.pullDue()) return;
    const stale = Date.now() - this.pulledAt >= 2 * this.pullInterval && !this.pullRetryAt;
    const pull = this.pull(stale);
    if (stale) await waitAtMost(pull, this.options.snapshotTimeout ?? SNAPSHOT_TIMEOUT);
  }

  private pullDue(): boolean {
    return Date.now() - this.pulledAt >= this.pullInterval && Date.now() >= this.pullRetryAt;
  }

  private async loadPull(): Promise<void> {
    const [pulledAt, nextPoll, retryAt, revision, resets] = await this.requireRedis()
      .hmget(this.pullKey, "pulled_at", "next_poll_in", "retry_at", "configuration", "reset")
      .catch((error: unknown) => {
        throw redisUnavailable(error);
      });
    // Another instance pulled a new configuration, maybe while this one started. Redis holds it;
    // once Redis lost it, the next read tries again.
    const configured = revision === null ? null : Number(revision);
    if (configured !== this.configurationRevision && (await this.configure("redis")))
      this.configurationRevision = configured;
    this.pulled(Number(pulledAt ?? 0));
    this.pullInterval = Number(nextPoll ?? PULL_INTERVAL);
    this.pullRetryAt = Number(retryAt ?? 0);
    this.resets = resets === null ? null : Number(resets);
  }

  // Another instance holds the pull: it has ended, pulled or failed, once its lock is gone.
  private async waitForPull(): Promise<void> {
    const redis = this.requireRedis();
    const deadline = Date.now() + TIMEOUT;
    while (Date.now() < deadline && (await redis.exists(this.pullLockKey)))
      await sleep(POLL_INTERVAL);
    await this.loadPull();
  }

  // `wait`: a read needs the pull's snapshots, and waits for another instance's pull to end.
  private pull(wait = true): Promise<void> {
    this.pulling ??= this.trace("outpost.pull", (span) => this.pullChanges(span, wait))
      .catch(async (error: unknown) => {
        // Polar or Redis failed: the next pull starts again from the same cursor, later.
        this.pullRetryAt = await this.backOff(this.pullKey);
        this.failUnlessTransient(error);
      })
      .finally(() => {
        this.pulling = undefined;
      });
    return this.pulling;
  }

  // One more failure on the key, for the whole fleet: when to try again, in milliseconds.
  private async backOff(
    key: string,
    { first = PULL_RETRY_DELAY, max = MAX_PULL_RETRY_DELAY, forget }: { first?: number; max?: number; forget?: number } = {},
  ): Promise<number> {
    return backOff(this.redis, key, { first, max, forget });
  }

  // One instance of the fleet pulls at a time: the others learn the result through Redis.
  private async pullChanges(span: Span, wait: boolean): Promise<void> {
    const redis = this.requireRedis();
    // A pull another instance failed still holds the fleet back.
    const retryAt = Number(await redis.hget(this.pullKey, "retry_at"));
    if (retryAt > Date.now()) {
      this.pullRetryAt = retryAt;
      return;
    }
    const lock = await takeLock(redis, this.pullLockKey, PULL_LOCK_TTL);
    if (!lock) {
      span.setAttribute("outpost.pull.locked", true);
      // Unless a read needs it, this instance does not wait for the other one's pull: it checks
      // the pull again once a pull check has passed.
      if (wait) await this.waitForPull();
      else this.pulledAt = Date.now() - this.pullInterval + PULL_CHECK_INTERVAL;
      return;
    }
    // The page's snapshots and their confirms would outlast the lock otherwise.
    const extend = () => extendLock(redis, this.pullLockKey, lock, PULL_LOCK_TTL);
    const renew = throttled(extend, PULL_LOCK_TTL);
    let pages = 0;
    let applied = 0;
    let released = false;
    try {
      for (;;) {
        const cursor = await redis.hget(this.pullKey, "cursor");
        const changes = await this.request<Changes>("GET", "/v1/outpost/changes", {
          query: cursor ? { cursor, limit: PULL_LIMIT } : { limit: PULL_LIMIT },
        }).catch((error: unknown) => {
          // Only a rate limit clears on its own: any other 4xx would repeat forever.
          if (error instanceof PolarClientError && !(error instanceof PolarRateLimitError))
            throw new RefusedError("Polar rejected the pull");
          throw error;
        });
        pages += 1;
        if (changes.configuration_changed) await this.configure("polar");
        // Past its lock, another instance may pull the same page: only one counts its reset
        // and its configuration change.
        if ((changes.reset || changes.configuration_changed) && !(await extend())) break;
        if (changes.reset) this.resets = await redis.hincrby(this.pullKey, "reset", 1);
        if (changes.configuration_changed)
          this.configurationRevision = await redis.hincrby(this.pullKey, "configuration", 1);
        const resets = this.resets;
        // Each customer's snapshots apply in order; customers apply side by side.
        const customers = new Map<string, Snapshot[]>();
        for (const snapshot of changes.changes) {
          const identity = `${snapshot.reducer_id}:${snapshot.customer_id}:${snapshot.external_customer_id}`;
          customers.set(identity, [...(customers.get(identity) ?? []), snapshot]);
        }
        await this.serial(async () => {
          await eachAtMost([...customers.values()], PULL_CONCURRENCY, async (snapshots) => {
            for (const snapshot of snapshots)
              // A confirm waits on Polar: the lock is extended before each one.
              if (await this.receiveSnapshot(snapshot, true, resets, extend)) {
                applied += 1;
                await renew();
              }
          });
          await eachAtMost(changes.grants ?? [], PULL_CONCURRENCY, async (snapshot) => {
            if (await this.receiveGrants(snapshot, true, resets)) applied += 1;
          });
        });
        const pulledAt = Date.now();
        const nextPoll = Math.round(changes.next_poll_in * 1000);
        const committed = await redis.outpostCommitPull(
          this.pullKey,
          this.pullLockKey,
          lock,
          changes.cursor,
          pulledAt,
          nextPoll,
          changes.has_more ? "" : "1",
        );
        if (committed) {
          this.pulled(pulledAt);
          this.pullInterval = nextPoll;
          this.pullRetryAt = 0;
        }
        released = !committed || !changes.has_more;
        if (released) break;
      }
    } finally {
      span.setAttributes({ "outpost.pull.pages": pages, "outpost.pull.applied": applied });
      if (!released) await releaseLock(redis, this.pullLockKey, lock);
    }
    // The instance that pulled measures the shared Redis for the fleet.
    void this.reportRedisSize();
    // In the background: a read that waits for the pull does not wait for telemetry.
    this.relaying ??= this.relayTelemetry()
      .catch(() => {})
      .finally(() => {
        this.relaying = undefined;
      });
  }

  // Snapshots and what they trigger run one at a time, in order.
  private serial<T>(work: () => Promise<T>): Promise<T> {
    const result = this.applying.then(work);
    this.applying = result.catch(() => {});
    return result;
  }

  // Replaces a customer's grants with Polar's, unless they were pulled for a customer nobody here
  // checks.
  private async receiveGrants(
    snapshot: GrantsSnapshot,
    pulled: boolean,
    resets: number | null,
  ): Promise<boolean> {
    if (snapshot.customer_id !== null && snapshot.external_customer_id !== null) return false;
    const customer = customerKey({
      customer_id: snapshot.customer_id ?? undefined,
      external_customer_id: snapshot.external_customer_id ?? undefined,
    });
    const key = `${this.prefix}:grants:${customer}`;
    const missingKey = this.missingKey(`${customer}:grants`);
    if (!snapshot.customer_exists) {
      if (pulled && !(await this.requireRedis().exists(key))) return false;
      await this.backOff(missingKey, { forget: 2 * MAX_PULL_RETRY_DELAY });
      await this.requireRedis().del(key);
      return false;
    }
    if (!Number.isSafeInteger(snapshot.version))
      throw new TypeError("Snapshot timestamps must be safe integer microseconds");
    // Each field holds the benefit it grants.
    const fields = new Map<string, string>();
    for (const benefit of snapshot.benefits) {
      const bases = [`id:${benefit.id}`];
      if (benefit.external_id !== null) bases.push(`external:${benefit.external_id}`);
      for (const base of bases) {
        fields.set(base, benefit.id);
        if (benefit.member_id === null && benefit.external_member_id === null) fields.set(`${base}:`, benefit.id);
        if (benefit.member_id !== null) fields.set(`${base}:m:${benefit.member_id}`, benefit.id);
        if (benefit.external_member_id !== null) fields.set(`${base}:x:${benefit.external_member_id}`, benefit.id);
      }
    }
    const applied = await this.requireRedis()
      .outpostApplyGrants(key, missingKey, pulled ? "1" : "", snapshot.version, resets ?? "", ...[...fields].flat())
      .catch((error: unknown) => {
        throw redisUnavailable(error);
      });
    return applied === 1;
  }

  // Applies a snapshot of Polar's, unless it was pulled for a customer nobody here reads.
  // `resets` is the reset count when the snapshot was asked for: one asked for before a reset may
  // have missed changes the pull skipped.
  private async receiveSnapshot(
    snapshot: Snapshot,
    pulled: boolean,
    resets: number | null,
    renew?: () => Promise<unknown>,
  ): Promise<boolean> {
    const reducer = this.reducers.find((item) => item.id === snapshot.reducer_id);
    if (!reducer) return false;
    if (snapshot.customer_id !== null && snapshot.external_customer_id !== null) return false;
    const customer = customerKey({
      customer_id: snapshot.customer_id ?? undefined,
      external_customer_id: snapshot.external_customer_id ?? undefined,
    });
    const identity = `${customer}:${reducer.id}`;
    const key = `${this.prefix}:state:${identity}`;
    if (!snapshot.customer_exists) {
      // A pulled snapshot of a customer nobody here reads or writes has no state in Redis.
      if (pulled && !(await this.requireRedis().exists(key))) return false;
      // The fleet asks again later, longer after each miss, and forgets the misses past the
      // longest wait.
      await this.backOff(this.missingKey(identity), { forget: 2 * MAX_PULL_RETRY_DELAY });
      return false;
    }
    if (!Number.isSafeInteger(snapshot.version) || !Number.isSafeInteger(snapshot.cold_until))
      throw new TypeError("Snapshot timestamps must be safe integer microseconds");
    for (const value of [
      snapshot.count,
      snapshot.sum,
      snapshot.min,
      snapshot.max,
      snapshot.last,
      snapshot.last_at,
    ])
      if (value != null && !Number.isFinite(value))
        throw new TypeError("Snapshot values must be finite");
    let current = snapshot;
    for (let attempt = 0; attempt < MAX_CONFIRM_ATTEMPTS; attempt++) {
      const sealed = await this.requireRedis()
        .outpostPrepareSnapshot(key, this.missingKey(identity), pulled ? "1" : "", current.cold_until)
        .catch((error: unknown) => {
          throw redisUnavailable(error);
        });
      if (sealed === null) return false;
      const [confirmation, answered, needsRetry] = await this.askConfirmation(
        identity,
        customer,
        current,
        sealed.map(Number),
        renew,
      );
      if (needsRetry && confirmation) {
        current = confirmation.snapshot;
        continue;
      }
      const target = confirmation?.snapshot ?? current;
      const applied = await this.applySnapshot(
        identity,
        customer,
        target,
        // Polar did not say which pending events the snapshot counts: no reset count matches, so
        // the state asks again at its next read.
        confirmation && !answered ? UNCONFIRMED : resets,
        confirmation,
        answered,
      );
      if (applied) return true;
      current = target;
    }
    if (await this.requireRedis().exists(key))
      await this.requireRedis().hset(key, "reset", String(UNCONFIRMED));
    return false;
  }

  // Asks Polar which of the pending events in the buckets the snapshot seals it counts. A
  // request that fails leaves its events pending until a later snapshot.
  private async askConfirmation(
    identity: string,
    customer: string,
    snapshot: Snapshot,
    // The buckets the snapshot seals that hold pending events.
    sealed: number[],
    renew?: () => Promise<unknown>,
  ): Promise<[Confirmation | undefined, boolean, boolean]> {
    const started = performance.now();
    if (!sealed.length) return [undefined, false, false];
    const sortedSealed = [...sealed].sort((a, b) => a - b);
    const confirmation: Confirmation = {
      snapshot,
      started,
      // Seconds since the oldest bucket asked ended.
      age: (Date.now() * 1_000 - sortedSealed[0] - BUCKET_SIZE) / 1_000_000,
      messages: 0,
      asked: 0,
      askedIds: new Map(),
      confirmed: new Map(),
    };
    const redis = this.requireRedis();
    const batches: ConfirmBucket[][] = [];
    let batch: ConfirmBucket[] = [];
    let batchSize = 0;
    for (const bucketStart of sortedSealed) {
      const ids = await redis.hkeys(`${this.prefix}:pending:${identity}:${bucketStart}`);
      confirmation.askedIds.set(bucketStart, ids);
      if (!ids.length) continue;
      let offset = 0;
      while (offset < ids.length) {
        let remaining = CONFIRM_BATCH - batchSize;
        if (remaining === 0) {
          batches.push(batch);
          batch = [];
          batchSize = 0;
          remaining = CONFIRM_BATCH;
        }
        const chunk = ids.slice(offset, offset + remaining);
        batch.push({ bucket_start: bucketStart, ids: chunk });
        batchSize += chunk.length;
        offset += chunk.length;
      }
    }
    if (batch.length) batches.push(batch);
    let firstVersion: number | undefined;
    let hadUnconfirmed = false;
    for (const requestBuckets of batches) {
      const askedByBucket = new Map(
        requestBuckets.map((item) => [item.bucket_start, item.ids.length]),
      );
      confirmation.messages += 1;
      for (const count of askedByBucket.values()) confirmation.asked += count;
      let answer: Confirmed;
      await renew?.();
      try {
        answer = await this.request<Confirmed>("POST", "/v1/outpost/confirm", {
          body: {
            reducer_id: snapshot.reducer_id,
            ...customerArguments(customer),
            buckets: requestBuckets,
          },
          timeout: this.options.confirmTimeout ?? CONFIRM_TIMEOUT,
        });
      } catch (error) {
        if (error instanceof RefusedError) throw error;
        return [confirmation, false, false];
      }
      const answerVersion = answer.snapshot.version;
      if (firstVersion !== undefined && hadUnconfirmed && answerVersion > firstVersion) {
        confirmation.snapshot = answer.snapshot;
        return [confirmation, true, true];
      }
      if (firstVersion === undefined) firstVersion = answerVersion;
      for (const answeredBucket of answer.buckets) {
        const confirmed = confirmation.confirmed.get(answeredBucket.bucket_start) ?? [];
        confirmed.push(...answeredBucket.ids);
        confirmation.confirmed.set(answeredBucket.bucket_start, confirmed);
        if (answeredBucket.ids.length < (askedByBucket.get(answeredBucket.bucket_start) ?? 0))
          hadUnconfirmed = true;
      }
      if (answerVersion >= confirmation.snapshot.version) confirmation.snapshot = answer.snapshot;
    }
    return [confirmation, true, false];
  }

  // Settles the confirmed events and applies the snapshot in one script: a read sees the
  // bucket either fully local or as Polar's total plus what is still pending. Returns false if
  // a concurrent pending write aborted the apply.
  private async applySnapshot(
    identity: string,
    customer: string,
    snapshot: Snapshot,
    resets: number | null,
    confirmation?: Confirmation,
    answered = false,
  ): Promise<boolean> {
    const confirmDuration = confirmation && (performance.now() - confirmation.started) / 1_000;
    const key = `${this.prefix}:state:${identity}`;
    const guarded = !confirmation || answered;
    const keys: string[] = [key];
    const snapshotArguments: (string | number)[] = [
      snapshot.cold_until,
      snapshot.version,
      snapshot.count,
      snapshot.sum,
      snapshot.min ?? "",
      snapshot.max ?? "",
      resets ?? "",
      snapshot.is_billed ? "1" : "",
    ];
    if (guarded) {
      if (snapshot.unique_hashes != null) {
        const hashes = uniqueValues(snapshot.unique_hashes);
        snapshotArguments.push("gu", hashes.length, ...hashes);
      } else if (snapshot.last != null && snapshot.last_at != null) {
        snapshotArguments.push("gl", lastEntry({ at: snapshot.last_at, value: snapshot.last }));
      } else {
        snapshotArguments.push("g");
      }
      for (const [bucketStart, ids] of confirmation?.askedIds ?? []) {
        keys.push(
          `${this.prefix}:pending:${identity}:${bucketStart}`,
          `${this.prefix}:settled:${identity}:${bucketStart}`,
        );
        const confirmedIds = confirmation?.confirmed.get(bucketStart) ?? [];
        snapshotArguments.push(
          bucketStart,
          ids.length,
          ...ids,
          confirmedIds.length,
          ...confirmedIds,
        );
      }
    } else if (snapshot.unique_hashes != null) {
      snapshotArguments.push("u", ...uniqueValues(snapshot.unique_hashes));
    } else if (snapshot.last != null && snapshot.last_at != null) {
      snapshotArguments.push(lastEntry({ at: snapshot.last_at, value: snapshot.last }));
    }
    const confirmedCount = [...(confirmation?.confirmed.values() ?? [])].reduce(
      (sum, ids) => sum + ids.length,
      0,
    );
    return this.trace(
      "outpost.snapshot.received",
      async (span) => {
        const redis = this.requireRedis();
        const replaced = await redis.outpostApplySnapshot(
          keys.length,
          ...keys,
          ...snapshotArguments,
        );
        if (replaced === null) return false;
        reportLocalValue(span, snapshot, replaced);
        if (confirmation && confirmation.messages > 0) {
          span.setAttributes({
            "outpost.pending.asked": confirmation.asked,
            "outpost.pending.confirmed": confirmedCount,
            "outpost.pending.answered": answered,
            "outpost.pending.messages": confirmation.messages,
            "outpost.pending.age": confirmation.age,
            "outpost.confirm.duration": confirmDuration,
          });
        }
        return true;
      },
      {
        "outpost.customer": customer,
        "outpost.reducer_id": snapshot.reducer_id,
        "outpost.reducer_kind": this.reducers.find((item) => item.id === snapshot.reducer_id)?.kind,
        "outpost.snapshot_version": snapshot.version,
      },
    );
  }

  private async pushTelemetry(): Promise<void> {
    const spans = this.telemetryBuffer.spans.splice(0);
    const metrics = this.telemetryBuffer.metrics.splice(0);
    if (!this.redis || (!spans.length && !metrics.length)) return;
    // A fleet that stops pulling keeps its newest exports only.
    const pushed = await this.redis
      .outpostPushTelemetry(
        this.telemetryKey("spans"),
        this.telemetryKey("metrics"),
        TELEMETRY_CAP,
        spans.length,
        ...[...spans, ...metrics].map((body) => Buffer.from(body)),
      )
      .then(
        () => true,
        () => false,
      );
    if (pushed) return;
    // Redis lost the write: the exports wait for the next flush, the newest at most.
    this.telemetryBuffer.spans = [...spans, ...this.telemetryBuffer.spans].slice(-TELEMETRY_CAP);
    this.telemetryBuffer.metrics = [...metrics, ...this.telemetryBuffer.metrics].slice(-TELEMETRY_CAP);
  }

  // The instance that pulled sends the fleet's telemetry: one relay of each kind per pull.
  private async relayTelemetry(): Promise<void> {
    const telemetry = this.telemetry;
    if (!this.tracerProvider || !telemetry) return;
    const redis = this.requireRedis();
    const lock = `${this.prefix}:telemetry:lock`;
    const token = await takeLock(redis, lock, RELAY_LOCK_TTL);
    if (!token) return;
    try {
      for (const [kind, path] of [
        ["spans", "/v1/outpost/telemetry"],
        ["metrics", "/v1/outpost/telemetry/metrics"],
      ] as const) {
        const key = this.telemetryKey(kind);
        const batch = `${key}:relaying`;
        // A batch Polar failed goes first; otherwise the list moves aside, and exports written
        // meanwhile start a new one.
        if (!(await redis.exists(batch))) await redis.rename(key, batch).catch(() => {});
        const exports = await redis.lrangeBuffer(batch, 0, -1);
        if (!exports.length) continue;
        const status = await telemetry.relay(this.options.client, path, Buffer.concat(exports));
        // One Polar refused would be refused again.
        if (status < 500 && status !== 429) await redis.del(batch);
      }
    } finally {
      await releaseLock(redis, lock, token);
    }
  }

  // Includes whatever else the merchant keeps in that Redis.
  private async reportRedisSize(): Promise<void> {
    const redis = this.redis;
    if (!this.redisMemory || !this.redisKeys || redis?.status !== "ready") return;
    try {
      const [memory, keys] = await Promise.all([redis.info("memory"), redis.dbsize()]);
      const used = /^used_memory:(\d+)/m.exec(memory);
      if (used) this.redisMemory?.record(Number(used[1]));
      this.redisKeys?.record(keys);
    } catch {
      // A Redis that refuses INFO or DBSIZE reports nothing.
    }
  }

  private startSpan(name: string, attributes: Attributes = {}): Span {
    const telemetry = this.telemetry;
    if (!this.tracer || !telemetry) return NO_SPAN;
    const span = this.tracer.startSpan(name, {
      root: true,
      attributes: this._connectionId
        ? { ...attributes, "outpost.connection_id": this._connectionId }
        : attributes,
    });
    if (isSampled(span.spanContext().traceId))
      span.setAttribute(telemetry.SAMPLE_RATE_ATTRIBUTE, SPAN_SAMPLE_RATE);
    return span;
  }

  private async trace<T>(
    name: string,
    run: (span: Span) => Promise<T>,
    attributes?: Attributes,
  ): Promise<T> {
    const span = this.startSpan(name, attributes);
    try {
      return await run(span);
    } catch (error) {
      this.telemetry?.recordError(span, error);
      throw error;
    } finally {
      span.end();
    }
  }

  private event(name: string, error?: Error): void {
    const span = this.startSpan(name);
    if (error) this.telemetry?.recordError(span, error);
    span.end();
  }
}

export type OutpostConfig = Omit<OutpostOptions, "client" | "confirmTimeout"> & {
  /** Redis URL or a caller-owned Redis client. */
  redis: string | Redis;
};

export const outpost =
  ({ redis, ...options }: OutpostConfig): OutpostFactory =>
  (client) =>
    new Outpost(redis, { ...options, client });
