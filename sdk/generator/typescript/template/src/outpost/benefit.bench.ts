import { afterAll, beforeAll, bench, describe } from "vitest";

import { BENEFITS, GRANTS, REDUCER } from "./benchmark";
import { Outpost } from "./client";
import { startPolarServer, startRedisServer, type PolarServer, type RedisServer } from "./testing";

const benefit = { benefit_id: "pro", external_customer_id: "alice" };

let redisServer: RedisServer;
let polar: PolarServer;
let outpost: Outpost;

beforeAll(async () => {
  redisServer = await startRedisServer();
  polar = await startPolarServer([REDUCER], undefined, GRANTS, BENEFITS);
  outpost = await new Outpost(redisServer.socket, { client: polar.client }).start();
  if (!(await outpost.benefit(benefit))?.metadata.fees_percent)
    throw new Error("The warm check benchmark needs a configured, granted benefit");
});

afterAll(async () => {
  await outpost?.close();
  await polar?.stop();
  await redisServer?.stop();
});

describe("benefit", () => {
  bench("a warm benefit", async () => {
    await outpost.benefit(benefit);
  });
});
