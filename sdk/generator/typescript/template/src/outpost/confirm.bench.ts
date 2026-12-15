import { Redis } from "ioredis";
import { once } from "node:events";
import { afterAll, beforeAll, bench, describe } from "vitest";

import {
  COLD_UNTIL,
  PENDING_COUNTS,
  encodePending,
  encodeState,
  pendingEntries,
  pendingIds,
} from "./benchmark";
import { CONFIRM_SCRIPT } from "./scripts";
import { startRedisServer, type RedisServer } from "./testing";

const OPTIONS = { warmupTime: 500, time: 2_000 };

const identityOf = (label: string) => `external:alice:tokens-${label}`;
const stateKeyOf = (label: string) => `outpost:v1:state:${identityOf(label)}`;
const pendingKeyOf = (label: string) => `outpost:v1:pending:${identityOf(label)}:${COLD_UNTIL}`;

let redisServer: RedisServer;
let redis: Redis;
let confirmSha: string;

beforeAll(async () => {
  redisServer = await startRedisServer();
  redis = new Redis(redisServer.socket);
  await once(redis, "ready");
  confirmSha = (await redis.script("LOAD", CONFIRM_SCRIPT)) as string;
});

afterAll(async () => {
  redis.disconnect();
  await redisServer.stop();
});

describe("CONFIRM", () => {
  // A flush that Polar acknowledged settles its events in ack mode.
  const cases = PENDING_COUNTS.flatMap((pending) => [
    ["", "confirm", pending] as const,
    ["ack", "confirm ack", pending] as const,
  ]);
  for (const [mode, name, pending] of cases) {
    const stateKey = stateKeyOf(`${mode}${pending}`);
    const pendingKey = pendingKeyOf(`${mode}${pending}`);
    // An ack also records its ids as settled.
    const settledKey = `outpost:v1:settled:${identityOf(`${mode}${pending}`)}:${COLD_UNTIL}`;
    const keys = mode ? [stateKey, pendingKey, settledKey] : [stateKey, pendingKey];
    const ids = pendingIds(pending);
    const fields = [...encodeState(1), ...encodePending(COLD_UNTIL, pending)];
    const entries = pendingEntries(ids);
    // Each call confirms every pending event. The transaction seeds the state and the pending
    // events first, at a cost the script's changes don't move.
    bench(
      `${name} ${pending} pending events`,
      async () => {
        const results = await redis
          .multi()
          .hset(stateKey, ...fields)
          .hset(pendingKey, ...entries)
          .evalsha(
            confirmSha,
            keys.length,
            ...keys,
            mode,
            COLD_UNTIL,
            ids.length,
            ...ids,
          )
          .exec();
        for (const [error] of results ?? []) if (error) throw error;
      },
      OPTIONS,
    );
  }
});
