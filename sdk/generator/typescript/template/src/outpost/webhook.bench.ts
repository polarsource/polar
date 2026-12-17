import { afterAll, beforeAll, bench, describe } from "vitest";

import { CREDIT_REDUCER, REDUCER, SNAPSHOT } from "./benchmark";
import { Outpost } from "./client";
import stateWebhooks from "./state_webhooks.json";
import { startPolarServer, startRedisServer, type PolarServer, type RedisServer } from "./testing";

const meter = { meter_id: "meter", external_customer_id: "alice" };
const credits = { ...stateWebhooks.meter, credited_units: SNAPSHOT.sum };
const event = {
  ...stateWebhooks.event,
  data: { ...stateWebhooks.event.data, active_meters: [credits] },
};
// Each webhook is newer than the last: an older one stops at the version check.
let version = SNAPSHOT.version;

// The webhook at the next version, in microseconds since the epoch.
const nextWebhook = () => {
  version += 1;
  const microseconds = String(version % 1000).padStart(3, "0");
  event.timestamp = new Date(Math.floor(version / 1000))
    .toISOString()
    .replace("Z", `${microseconds}Z`);
  return event;
};

let redisServer: RedisServer;
let polar: PolarServer;
let outpost: Outpost;

beforeAll(async () => {
  redisServer = await startRedisServer();
  polar = await startPolarServer([REDUCER, CREDIT_REDUCER], SNAPSHOT);
  outpost = await new Outpost(redisServer.socket, { client: polar.client }).start();
  await outpost.actor({ external_customer_id: meter.external_customer_id });
  await outpost.meter(meter);
  // Polar's credit snapshots carry only the sum, as the webhook does.
  await outpost.apply(nextWebhook());
  if ((await outpost.meter(meter))?.credited_units !== SNAPSHOT.sum)
    throw new Error("The webhook benchmarks need a ready meter");
});

afterAll(async () => {
  await outpost?.close();
  await polar?.stop();
  await redisServer?.stop();
});

describe("apply", () => {
  bench("a state webhook with the same credits", async () => {
    await outpost.apply(nextWebhook());
  });

  bench("a state webhook with a new credit", async () => {
    credits.credited_units += 1;
    await outpost.apply(nextWebhook());
  });
});
