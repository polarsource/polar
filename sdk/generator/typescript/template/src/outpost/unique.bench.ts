import { Redis } from "ioredis";
import { once } from "node:events";
import { afterAll, beforeAll, bench, describe } from "vitest";

import { COLD_UNTIL, UNIQUE_REDUCER, UNIQUE_VALUE_COUNTS, uniqueSnapshot } from "./benchmark";
import { Outpost } from "./client";
import { uniqueValues } from "./reducer";
import { APPLY_SNAPSHOT_SCRIPT } from "./scripts";
import { startPolarServer, startRedisServer, type PolarServer, type RedisServer } from "./testing";

const OPTIONS = { warmupTime: 500, time: 2_000 };

const customerOf = (count: number) => `alice-${count}`;
const meterOf = (count: number) => ({
  meter_id: UNIQUE_REDUCER.id,
  external_customer_id: customerOf(count),
});
const snapshotKeyOf = (count: number) => `outpost:v1:state:external:bob:visitors-${count}`;

let redisServer: RedisServer;
let redis: Redis;
let applySnapshotSha: string;
const polars: PolarServer[] = [];
const outposts = new Map<number, Outpost>();
// What APPLY_SNAPSHOT takes after the key for each count: the totals, then Polar's values.
const snapshotArguments = new Map<number, (string | number)[]>();
let sequence = 0;

beforeAll(async () => {
  redisServer = await startRedisServer();
  redis = new Redis(redisServer.socket);
  await once(redis, "ready");
  applySnapshotSha = (await redis.script("LOAD", APPLY_SNAPSHOT_SCRIPT)) as string;
  for (const count of UNIQUE_VALUE_COUNTS) {
    const snapshot = uniqueSnapshot(count);
    // The test Polar answers every customer with one snapshot: each count has its own.
    const polar = await startPolarServer([UNIQUE_REDUCER], snapshot);
    polars.push(polar);
    const outpost = await new Outpost(redisServer.socket, { client: polar.client }).start();
    outposts.set(count, outpost);
    await outpost.actor({ external_customer_id: customerOf(count) });
    if ((await outpost.meter(meterOf(count)))?.consumed_units !== count)
      throw new Error(`The unique read benchmark needs ${count} values`);
    const args = [COLD_UNTIL, snapshot.version, count, 0, "", "", "", ""];
    snapshotArguments.set(count, [...args, "u", ...uniqueValues(snapshot.unique_hashes)]);
    await redis.evalsha(
      applySnapshotSha,
      1,
      snapshotKeyOf(count),
      ...snapshotArguments.get(count)!,
    );
  }
});

afterAll(async () => {
  for (const outpost of outposts.values()) await outpost.close();
  for (const polar of polars) await polar.stop();
  redis?.disconnect();
  await redisServer?.stop();
});

describe("meter", () => {
  for (const count of UNIQUE_VALUE_COUNTS) {
    const meter = meterOf(count);
    bench(
      `read a warm unique meter over ${count} values`,
      async () => {
        await outposts.get(count)!.meter(meter);
      },
      OPTIONS,
    );
  }
});

describe("APPLY_SNAPSHOT", () => {
  for (const count of UNIQUE_VALUE_COUNTS) {
    // The same snapshot again, as every instance gets each of Polar's: the script compares every
    // value and writes only the version.
    bench(
      `apply a snapshot of ${count} unique values`,
      async () => {
        await redis.evalsha(
          applySnapshotSha,
          1,
          snapshotKeyOf(count),
          ...snapshotArguments.get(count)!,
        );
      },
      OPTIONS,
    );
  }
});

describe("Outpost.track", () => {
  for (const count of UNIQUE_VALUE_COUNTS) {
    const event = {
      name: "visit",
      external_customer_id: customerOf(count),
      timestamp: new Date(COLD_UNTIL / 1000).toISOString(),
    };
    bench(
      `ingest one event into a unique meter of ${count} values`,
      async () => {
        // Every call brings a new visitor and its own external_id, as production events do.
        sequence += 1;
        await outposts.get(count)!.track({
          ...event,
          external_id: `event-${sequence}`,
          metadata: { visitor: `new-${sequence}` },
        });
      },
      OPTIONS,
    );
  }
});
