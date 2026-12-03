import { afterEach, describe, expect, expectTypeOf, test, vi } from "vitest";

import { createPolar } from "../{{ ir.versions[-1].version }}/client";
{% if ir.versions[0].version < "2027-01" %}
import { createPolar as createLegacyPolar } from "../{{ ir.versions[0].version }}/client";
{% endif %}
import type { ConfigLike, RuntimeResources, StandardSchemaLike } from "../resources";
import type { Actor } from "./actor";
import {
  EventValidationError,
  IngestRejectedError,
  UnknownBenefitError,
  UnknownMeterError,
} from "./errors";
import type { TrackedEvent } from "./event";

interface TestResources {
  products: "pro" | "free";
  meters: "tool_call";
  customFields: "company";
  benefits: { custom_servers: { max: number } };
  events: {
    tool_call: { tool: string; tokens?: number };
    signup: undefined;
    ping: { note?: string };
  };
}

const toolCallSchema: StandardSchemaLike = {
  "~standard": {
    validate: (value) => {
      const metadata = value as { tool?: unknown; tokens?: unknown };
      if (typeof metadata.tool !== "string") {
        return { issues: [{ message: "Expected a string", path: [{ key: "tool" }] }] };
      }
      return { value: { tool: metadata.tool.trim(), tokens: Number(metadata.tokens ?? 0) } };
    },
  },
};

const runtime: RuntimeResources = {
  products: ["pro", "free"],
  meters: ["tool_call"],
  benefits: ["custom_servers"],
  events: { tool_call: toolCallSchema, signup: null, ping: null },
};

const createConfig = (): ConfigLike<TestResources> => ({ "~runtime": vi.fn(() => runtime) });

const customer = { external_customer_id: "alice" };

type Route = (url: URL, init: RequestInit) => Response | undefined;

const mockApi = (...routes: Route[]) =>
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = new URL(String(input));
    for (const route of routes) {
      const response = route(url, init ?? {});
      if (response) return response;
    }
    throw new Error(`Unexpected request to ${url.pathname}`);
  });

const ingestRoute: Route = (url) =>
  url.pathname === "/v1/events/ingest" ? Response.json({ inserted: 1, duplicates: 0 }) : undefined;

const requestBody = (init: RequestInit | undefined) => JSON.parse(String(init?.body));

const ingestedEvents = (fetch: ReturnType<typeof mockApi>) =>
  fetch.mock.calls
    .filter(([url]) => new URL(String(url)).pathname === "/v1/events/ingest")
    .flatMap(([, init]) => requestBody(init).events);

afterEach(() => {
  vi.restoreAllMocks();
});

describe("track", () => {
  test("sends the metadata the event's schema returns", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await polar.actor(customer).track({ name: "tool_call", metadata: { tool: " search " } });
    await polar.close();

    expect(ingestedEvents(fetch)).toEqual([
      expect.objectContaining({
        name: "tool_call",
        external_customer_id: "alice",
        metadata: { tool: "search", tokens: 0 },
      }),
    ]);
  });

  test("refuses metadata the event's schema refuses, before queuing it", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    const tracking = polar
      .actor(customer)
      .track({ name: "tool_call", metadata: { tool: 1 } as unknown as { tool: string } });

    await expect(tracking).rejects.toBeInstanceOf(EventValidationError);
    await expect(tracking).rejects.toThrow(
      'Invalid metadata for event "tool_call"\nExpected a string\n  at ["tool"]',
    );
    await polar.close();
    expect(fetch).not.toHaveBeenCalled();
  });

  test("refuses an event the config doesn't declare", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    const tracking = polar.track({
      ...customer,
      name: "unknown" as "signup",
    });

    await expect(tracking).rejects.toThrow(new EventValidationError("unknown"));
    await expect(tracking).rejects.toThrow('Unknown event "unknown"');
    await polar.close();
    expect(fetch).not.toHaveBeenCalled();
  });

  test("passes metadata through for an event without a schema", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await polar.track({ ...customer, name: "ping", metadata: { note: "hi" } });
    await polar.track({ ...customer, name: "signup" });
    await polar.close();

    expect(ingestedEvents(fetch)).toEqual([
      expect.objectContaining({ name: "ping", metadata: { note: "hi" } }),
      expect.not.objectContaining({ metadata: expect.anything() }),
    ]);
  });

  test("reads the config's runtime resources once, on first use", async () => {
    mockApi(ingestRoute);
    const config = createConfig();
    const polar = createPolar({ accessToken: "token", config });
    expect(config["~runtime"]).not.toHaveBeenCalled();

    await polar.track({ ...customer, name: "signup" });
    await polar.track({ ...customer, name: "signup" });
    await polar.close();
    expect(config["~runtime"]).toHaveBeenCalledOnce();
  });

  test("accepts any event without a config", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token" });
    await polar.track({ ...customer, name: "anything", metadata: { tokens: 1 } });
    await polar.close();

    expect(ingestedEvents(fetch)).toEqual([
      expect.objectContaining({ name: "anything", metadata: { tokens: 1 } }),
    ]);
  });
});

describe("ingest", () => {
  test("sends every event in one acknowledged request", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig(), eventQueue: null });
    await polar
      .actor({ ...customer, external_member_id: "bob" })
      .ingest([
        { name: "tool_call", metadata: { tool: "search" } },
        { name: "signup", timestamp: "2026-01-01T00:00:00Z", external_id: "signup-1" },
      ]);

    expect(fetch).toHaveBeenCalledOnce();
    const identity = { external_customer_id: "alice", external_member_id: "bob" };
    expect(ingestedEvents(fetch)).toEqual([
      {
        ...identity,
        name: "tool_call",
        metadata: { tool: "search", tokens: 0 },
        timestamp: expect.any(String),
        external_id: expect.any(String),
      },
      {
        ...identity,
        name: "signup",
        timestamp: "2026-01-01T00:00:00Z",
        external_id: "signup-1",
      },
    ]);
    await polar.close();
  });

  test("sends nothing when any event is invalid", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await expect(
      polar.actor(customer).ingest([
        { name: "signup" },
        { name: "tool_call", metadata: {} as { tool: string } },
      ]),
    ).rejects.toBeInstanceOf(EventValidationError);
    await polar.close();
    expect(fetch).not.toHaveBeenCalled();
  });

  test("rejects when Polar refuses the batch", async () => {
    mockApi(() => Response.json({ detail: "Invalid" }, { status: 400 }));
    const polar = createPolar({ accessToken: "token" });
    await expect(polar.actor(customer).ingest([{ name: "usage" }])).rejects.toBeInstanceOf(
      IngestRejectedError,
    );
    await polar.close();
  });
});

describe("access", () => {
  test("looks up a granted benefit by key for the actor's member", async () => {
    const fetch = mockApi((url) =>
      url.pathname === "/v1/benefit-grants/"
        ? Response.json({ items: [{ benefit: { metadata: { max: 3 } } }] })
        : undefined,
    );
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    const access = await polar
      .actor({ ...customer, external_member_id: "bob" })
      .access("custom_servers");

    expect(access).toEqual({ granted: true, metadata: { max: 3 } });
    const url = new URL(String(fetch.mock.calls[0]?.[0]));
    expect(Object.fromEntries(url.searchParams)).toEqual({
      external_customer_id: "alice",
      external_member_id: "bob",
      external_benefit_id: "custom_servers",
      is_granted: "true",
      limit: "1",
    });
    await polar.close();
  });

  test("reports a benefit without a grant", async () => {
    mockApi(() => Response.json({ items: [] }));
    const polar = createPolar({ accessToken: "token" });
    await expect(polar.actor(customer).access("anything")).resolves.toEqual({ granted: false });
    await polar.close();
  });

  test("refuses a benefit the config doesn't declare", async () => {
    const fetch = mockApi();
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await expect(
      polar.actor(customer).access("unknown" as "custom_servers"),
    ).rejects.toBeInstanceOf(UnknownBenefitError);
    expect(fetch).not.toHaveBeenCalled();
    await polar.close();
  });
});

describe("balance", () => {
  test("reads the customer meter by key", async () => {
    const fetch = mockApi((url) =>
      url.pathname === "/v1/customer-meters/"
        ? Response.json({ items: [{ balance: 42 }] })
        : undefined,
    );
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await expect(polar.actor(customer).balance("tool_call")).resolves.toEqual({ balance: 42 });

    const url = new URL(String(fetch.mock.calls[0]?.[0]));
    expect(Object.fromEntries(url.searchParams)).toEqual({
      external_customer_id: "alice",
      external_meter_id: "tool_call",
      limit: "2",
    });
    await polar.close();
  });

  test("is 0 for a deployed meter the customer has no usage or credits on", async () => {
    const fetch = mockApi(
      (url) => (url.pathname === "/v1/customer-meters/" ? Response.json({ items: [] }) : undefined),
      (url) =>
        url.pathname === "/v1/meters/external/tool_call"
          ? Response.json({ id: "meter-id", archived_at: null })
          : undefined,
    );
    const polar = createPolar({ accessToken: "token" });
    const actor = polar.actor(customer);
    await expect(actor.balance("tool_call")).resolves.toEqual({ balance: 0 });
    await expect(actor.balance("tool_call")).resolves.toEqual({ balance: 0 });
    expect(fetch).toHaveBeenCalledTimes(3);
    await polar.close();
  });

  test.each([
    ["missing", Response.json({ error: "ResourceNotFound" }, { status: 404 })],
    ["archived", Response.json({ id: "meter-id", archived_at: "2026-10-01T00:00:00Z" })],
  ])("refuses a %s meter", async (_, meterResponse) => {
    mockApi(
      (url) => (url.pathname === "/v1/customer-meters/" ? Response.json({ items: [] }) : undefined),
      () => meterResponse,
    );
    const polar = createPolar({ accessToken: "token" });
    await expect(polar.actor(customer).balance("tool_call")).rejects.toBeInstanceOf(
      UnknownMeterError,
    );
    await polar.close();
  });

  test("refuses a meter key that matches several meters", async () => {
    mockApi(() => Response.json({ items: [{ balance: 1 }, { balance: 2 }] }));
    const polar = createPolar({ accessToken: "token" });
    await expect(polar.actor(customer).balance("tool_call")).rejects.toThrow("several");
    await polar.close();
  });

  test("refuses a meter the config doesn't declare", async () => {
    const fetch = mockApi();
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await expect(
      polar.actor(customer).balance("unknown" as "tool_call"),
    ).rejects.toBeInstanceOf(UnknownMeterError);
    expect(fetch).not.toHaveBeenCalled();
    await polar.close();
  });
});

describe("grant", () => {
  const creditRoute: Route = (url) =>
    url.pathname === "/v1/customer-meters/credits"
      ? Response.json({ id: "event-id" }, { status: 201 })
      : undefined;

  test("credits by external IDs", async () => {
    const fetch = mockApi(creditRoute);
    const polar = createPolar({ accessToken: "token", config: createConfig() });
    await polar.actor(customer).grant("tool_call", 10, { rollover: true, idempotencyKey: "key" });

    const [url, init] = fetch.mock.calls[0]!;
    expect(new URL(String(url)).pathname).toBe("/v1/customer-meters/credits");
    expect(init?.method).toBe("POST");
    expect(requestBody(init)).toEqual({
      external_customer_id: "alice",
      external_meter_id: "tool_call",
      units: 10,
      rollover: true,
      external_id: "key",
    });
    await polar.close();
  });

  test("credits by Polar IDs for an actor with a Polar customer ID", async () => {
    const fetch = mockApi(creditRoute, (url) =>
      url.pathname === "/v1/meters/external/tool_call"
        ? Response.json({ id: "meter-id", archived_at: null })
        : undefined,
    );
    const polar = createPolar({ accessToken: "token" });
    await polar.actor({ customer_id: "customer-id", member_id: "member" }).grant("tool_call", 1);

    expect(requestBody(fetch.mock.calls[1]?.[1])).toEqual({
      customer_id: "customer-id",
      meter_id: "meter-id",
      units: 1,
      rollover: false,
    });
    await polar.close();
  });

  test.each([0, 1.5, 1_000_000_001])("refuses %s units", async (units) => {
    const fetch = mockApi();
    const polar = createPolar({ accessToken: "token" });
    await expect(polar.actor(customer).grant("tool_call", units)).rejects.toThrow(
      "Units must be a whole number",
    );
    expect(fetch).not.toHaveBeenCalled();
    await polar.close();
  });
});
{% if ir.versions[0].version < "2027-01" %}

test("API versions before 2027-01 can't look up meters or benefits by key", async () => {
  const fetch = mockApi();
  const polar = createLegacyPolar({ accessToken: "token" });
  const actor = polar.actor(customer) as Actor;
  await expect(actor.access("benefit")).rejects.toThrow("2027-01");
  await expect(actor.balance("meter")).rejects.toThrow("2027-01");
  await expect(actor.grant("meter", 1)).rejects.toThrow("2027-01");
  expect(fetch).not.toHaveBeenCalled();
  await polar.close();
  // @ts-expect-error The actor type omits key lookups on older versions.
  void polar.actor(customer).access;
});
{% endif %}

describe("types", () => {
  test("a config narrows names, metadata, and keys", async () => {
    mockApi(ingestRoute, () => Response.json({ items: [] }));
    const polar = createPolar({ accessToken: "token", config: createConfig(), eventQueue: null });
    const actor = polar.actor(customer);

    expectTypeOf<TrackedEvent<TestResources>["name"]>().toEqualTypeOf<
      "tool_call" | "signup" | "ping"
    >();
    // @ts-expect-error Unknown event name.
    await actor.ingest([{ name: "tool_cal", metadata: { tool: "search" } }]).catch(() => {});
    // @ts-expect-error tool_call requires its metadata.
    await actor.ingest([{ name: "tool_call" }]).catch(() => {});
    // @ts-expect-error Wrong metadata type.
    await actor.ingest([{ name: "tool_call", metadata: { tool: 1 } }]).catch(() => {});
    // @ts-expect-error signup takes no metadata.
    await actor.ingest([{ name: "signup", metadata: { tool: "x" } }]).catch(() => {});
    await actor.ingest([{ name: "signup" }, { name: "ping" }]);
    // @ts-expect-error Unknown benefit.
    await actor.access("custom_server").catch(() => {});
    // @ts-expect-error Unknown meter.
    await actor.balance("tool_cal").catch(() => {});

    const access = await actor.access("custom_servers");
    if (access.granted) expectTypeOf(access.metadata).toEqualTypeOf<{ max: number }>();

    // @ts-expect-error Unknown product.
    await polar.checkouts.create({ external_products: ["por"] }).catch(() => {});
    await polar.close();
  });

  test("an explicit config type narrows the client without validating at runtime", async () => {
    const fetch = mockApi(ingestRoute);
    const polar = createPolar<ConfigLike<TestResources>>({ accessToken: "token" });
    // @ts-expect-error Unknown event name.
    await polar.track({ ...customer, name: "unknown" });
    await polar.close();
    expect(ingestedEvents(fetch)).toEqual([expect.objectContaining({ name: "unknown" })]);
  });

  test("no config leaves every name and key open", () => {
    const actor = createPolar({ accessToken: "token", eventQueue: null }).actor(customer);
    expectTypeOf(actor.track).parameter(0).toHaveProperty("name").toEqualTypeOf<string>();
    expectTypeOf(actor.balance).parameter(0).toEqualTypeOf<string>();
    expectTypeOf(actor.access).parameter(0).toEqualTypeOf<string>();
  });
});
