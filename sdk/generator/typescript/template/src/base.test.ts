import { Buffer } from "node:buffer";
import { Webhook } from "standardwebhooks";
import { afterEach, describe, expect, test, vi } from "vitest";
import {
  ClientBase,
  PolarClientError,
  PolarNetworkError,
  PolarRateLimitError,
  resolveBaseUrl,
} from "./base";

import type { EventInput, EventMetadataInput } from "./metering/event";

import { createPolar } from "./{{ (ir.versions[-2] | default(ir.versions[0])).version }}/client";
import { Outpost, outpost } from "./outpost/client";
import { NotReadyError, UnavailableRedisError } from "./outpost/errors";
import stateWebhooks from "./outpost/state_webhooks.json";
import type { EventQueueStartOptions } from "./metering/queue/index";
import type { ActorInput } from "./metering/actor";
import { InvalidEventError, UnknownMeterError } from "./metering/errors";

{% if ir.versions | selectattr("version", "equalto", "2027-01") | list %}
import { createPolar as createJanuaryClient } from "./2027-01";

test("reads a meter by external ID", async () => {
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
    new Response(JSON.stringify({ items: [] })),
  );
  const polar = createJanuaryClient({ accessToken: "token" });
  try {
    const actor = polar.actor({ customer_id: "customer", member_id: "member" });
    await expect(actor.meter({ external_meter_id: "requests" })).resolves.toBeNull();
    expect(Object.fromEntries(new URL(String(fetch.mock.calls[0][0])).searchParams)).toEqual({
      customer_id: "customer", external_meter_id: "requests", limit: "1",
    });
    await expect(polar.meter({ external_customer_id: "alice", external_meter_id: "requests" })).resolves.toBeNull();
  } finally {
    await polar.close();
  }
});

const grant = (
  benefitId: string,
  externalBenefitId: string | null,
  member: { id: string; external_id: string } | null,
  manuallyRevokedAt: string | null = null,
  metadata: Record<string, string | number | boolean> = {},
) => ({
  benefit_id: benefitId,
  benefit: { id: benefitId, external_id: externalBenefitId, metadata },
  member_id: member?.id ?? null,
  member,
  manually_revoked_at: manuallyRevokedAt,
});
const grantsPage = (items: unknown[], maxPage = 1) =>
  new Response(JSON.stringify({ items, pagination: { total_count: items.length, max_page: maxPage } }));
const filteredGrantsPage = (grants: ReturnType<typeof grant>[], url: unknown) => {
  const params = new URL(String(url)).searchParams;
  return grantsPage(
    grants.filter(
      (item) =>
        (params.get("benefit_id") ?? item.benefit_id) === item.benefit_id &&
        (params.get("external_benefit_id") ?? item.benefit.external_id) === item.benefit.external_id,
    ),
  );
};
const grantsQuery = (fetch: { mock: { calls: unknown[][] } }, index = 0) =>
  Object.fromEntries(new URL(String(fetch.mock.calls[index][0])).searchParams);

test("checks a benefit with Polar's grants when Outpost is off", async () => {
  const grants = [
    grant("seat", null, { id: "member-bob", external_id: "bob" }),
    grant("team", "team-plan", null, null, { seats: 5 }),
    // Still granted until Polar's revoke job runs.
    grant("trial", null, null, "2026-12-07T00:00:00Z"),
  ];
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => filteredGrantsPage(grants, url));
  const polar = createJanuaryClient({ accessToken: "token" });
  try {
    const bob = polar.actor({ external_customer_id: "alice", external_member_id: "bob" });
    const carol = polar.actor({ external_customer_id: "alice", external_member_id: "carol" });
    await expect(bob.benefit({ benefit_id: "seat" })).resolves.toEqual({ id: "seat", external_id: null, metadata: {} });
    expect(new URL(String(fetch.mock.calls[0][0])).pathname).toBe("/v1/benefit-grants/");
    expect(grantsQuery(fetch)).toEqual({
      external_customer_id: "alice", benefit_id: "seat", is_granted: "true", limit: "100",
    });
    await expect(carol.benefit({ benefit_id: "seat" })).resolves.toBeNull();
    await expect(carol.benefit({ external_benefit_id: "team-plan" })).resolves.toEqual({
      id: "team", external_id: "team-plan", metadata: { seats: 5 },
    });
    expect(grantsQuery(fetch, 2)).toEqual({
      external_customer_id: "alice", external_benefit_id: "team-plan", is_granted: "true", limit: "100",
    });
    await expect(polar.benefit({ external_customer_id: "alice", benefit_id: "seat" })).resolves.not.toBeNull();
    await expect(polar.benefit({ external_customer_id: "alice", benefit_id: "trial" })).resolves.toBeNull();
  } finally {
    await polar.close();
  }
});

test("looks through every page of the customer's grants", async () => {
  const fetch = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(grantsPage([grant("pro", null, null, "2026-12-07T00:00:00Z")], 2))
    .mockResolvedValueOnce(grantsPage([grant("pro", null, null)], 2));
  const polar = createJanuaryClient({ accessToken: "token" });
  try {
    await expect(polar.benefit({ customer_id: "customer", benefit_id: "pro" })).resolves.toEqual({
      id: "pro", external_id: null, metadata: {},
    });
    expect(grantsQuery(fetch, 1)).toEqual({
      customer_id: "customer", benefit_id: "pro", is_granted: "true", limit: "100", page: "2",
    });
  } finally {
    await polar.close();
  }
});

test("checks a benefit from Outpost, and with Polar's grants while Outpost is not ready", async () => {
  const seat = { id: "seat", external_id: null, metadata: { tier: "gold" } };
  vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  const check = vi.spyOn(Outpost.prototype, "benefit")
    .mockResolvedValueOnce(seat)
    .mockRejectedValueOnce(new NotReadyError("pending snapshot"));
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async () => grantsPage([]));
  const polar = createJanuaryClient({
    accessToken: "token",
    eventQueue: null,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  try {
    const actor = polar.actor({ external_customer_id: "alice", external_member_id: "bob" });
    await expect(actor.benefit({ benefit_id: "seat" })).resolves.toEqual(seat);
    expect(check).toHaveBeenCalledWith({ external_customer_id: "alice", external_member_id: "bob", benefit_id: "seat" });
    expect(fetch).not.toHaveBeenCalled();
    await expect(actor.benefit({ benefit_id: "seat" })).resolves.toBeNull();
    expect(fetch).toHaveBeenCalledOnce();
  } finally {
    await polar.close();
  }
});

describe("a validated webhook event", () => {
  const body = JSON.stringify(stateWebhooks.event);
  const signedHeaders = (signed = body) => {
    const timestamp = new Date();
    const secret = Buffer.from("secret", "utf8").toString("base64");
    return {
      "Webhook-Id": "webhook-1",
      "Webhook-Timestamp": String(Math.floor(timestamp.getTime() / 1000)),
      "Webhook-Signature": new Webhook(secret).sign("webhook-1", timestamp, signed),
    };
  };

  test("goes through Outpost, and is dropped while Redis is out of reach", async () => {
    vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
      return this;
    });
    vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
    const apply = vi.spyOn(Outpost.prototype, "apply")
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new UnavailableRedisError());
    const polar = createJanuaryClient({
      accessToken: "token",
      eventQueue: null,
      outpost: outpost({ redis: "redis://localhost" }),
    });
    try {
      const event = await polar.validateEvent(body, signedHeaders(), "secret");
      expect(apply).toHaveBeenCalledWith(event);
      await expect(polar.validateEvent(body, signedHeaders(), "secret")).resolves.toEqual(event);
    } finally {
      await polar.close();
    }
  });

  test("goes nowhere when Outpost is off", async () => {
    const apply = vi.spyOn(Outpost.prototype, "apply");
    const polar = createJanuaryClient({ accessToken: "token", eventQueue: null });
    try {
      const event = await polar.validateEvent(body, signedHeaders(), "secret");
      expect(event.type).toBe("customer.state_changed");
      expect(apply).not.toHaveBeenCalled();
    } finally {
      await polar.close();
    }
  });

  test("leaves Outpost stopped for any other event", async () => {
    const start = vi.spyOn(Outpost.prototype, "start");
    const other = JSON.stringify({ ...stateWebhooks.event, type: "customer.updated" });
    const polar = createJanuaryClient({
      accessToken: "token",
      eventQueue: null,
      outpost: outpost({ redis: "redis://localhost" }),
    });
    try {
      const event = await polar.validateEvent(other, signedHeaders(other), "secret");
      expect(event.type).toBe("customer.updated");
      expect(start).not.toHaveBeenCalled();
    } finally {
      await polar.close();
    }
  });
});

{% if ir.versions | selectattr("version", "equalto", "2026-10") | list %}
import { createPolar as createOctoberClient } from "./2026-10";

test.skip("type-checks meter selectors by API version", () => {
  const october = createOctoberClient({ accessToken: "token" });
  const january = createJanuaryClient({ accessToken: "token" });
  // @ts-expect-error October only accepts meter_id.
  october.meter({ customer_id: "customer", external_meter_id: "requests" });
  // @ts-expect-error October actors only accept meter_id.
  october.actor({ customer_id: "customer" }).meter({ external_meter_id: "requests" });
  // @ts-expect-error A meter identifier is required.
  january.meter({ customer_id: "customer" });
  // @ts-expect-error Only one customer identifier can be supplied.
  january.meter({ customer_id: "customer", external_customer_id: "alice", meter_id: "meter" });
  const actor = january.actor({ customer_id: "customer" });
  // @ts-expect-error Only one meter identifier can be supplied.
  actor.meter({ meter_id: "meter", external_meter_id: "requests" });
  // @ts-expect-error Benefit checks need API 2027-01.
  october.actor({ customer_id: "customer" }).benefit({ benefit_id: "benefit" });
  // @ts-expect-error Benefit checks need API 2027-01.
  october.benefit({ customer_id: "customer", benefit_id: "benefit" });
  // @ts-expect-error Only one benefit identifier can be supplied.
  actor.benefit({ benefit_id: "benefit", external_benefit_id: "pro" });
  // @ts-expect-error A member must match the customer's identifier kind.
  january.benefit({ customer_id: "customer", external_member_id: "bob", benefit_id: "benefit" });
});
{% endif %}
{% endif %}

const servers = {
  production: "https://api.polar.sh",
  sandbox: "https://sandbox-api.polar.sh",
};

describe("resolveBaseUrl", () => {
  test.each([
    ["production", undefined, "https://api.polar.sh"],
    ["sandbox", undefined, "https://sandbox-api.polar.sh"],
    ["invalid", "http://localhost:8000", "http://localhost:8000"],
  ])(
    "resolves %s with override %s",
    (environment, baseUrl, expected) => {
      expect(resolveBaseUrl(servers, environment, baseUrl)).toBe(expected);
    },
  );

  test("rejects invalid environments", () => {
    expect(() => resolveBaseUrl(servers, "invalid")).toThrow(
      'Invalid environment "invalid"',
    );
  });
});

const client = new ClientBase({
  baseUrl: "https://api.polar.sh",
  version: "2026-04",
  accessToken: "polar_at_u_xxx",
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("sendRequest", () => {
  test("uses the client timeout in seconds", async () => {
    const timeoutSignal = new AbortController().signal;
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(timeoutSignal);
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "{{ (ir.versions[-2] | default({})).version }}",
      accessToken: "polar_at_u_xxx",
      timeout: 10,
    });

    await client.sendRequest(["https://api.polar.sh/v1/items/", {}]);

    expect(timeout).toHaveBeenCalledWith(10_000);
    expect(fetch).toHaveBeenCalledWith("https://api.polar.sh/v1/items/", {
      signal: timeoutSignal,
    });
  });

  test("uses a per-request timeout override", async () => {
    const timeoutSignal = new AbortController().signal;
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(timeoutSignal);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "{{ (ir.versions[-2] | default({})).version }}",
      accessToken: "polar_at_u_xxx",
      timeout: 10,
    });

    await client.sendRequest(
      ["https://api.polar.sh/v1/items/", {}],
      { timeout: 30 },
    );

    expect(timeout).toHaveBeenCalledWith(30_000);
  });

  test("combines a request signal with the timeout signal", async () => {
    const requestSignal = new AbortController().signal;
    const timeoutSignal = new AbortController().signal;
    const combinedSignal = new AbortController().signal;
    vi.spyOn(AbortSignal, "timeout").mockReturnValue(timeoutSignal);
    const any = vi.spyOn(AbortSignal, "any").mockReturnValue(combinedSignal);
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "{{ (ir.versions[-2] | default({})).version }}",
      accessToken: "polar_at_u_xxx",
      timeout: 10,
    });

    await client.sendRequest([
      "https://api.polar.sh/v1/items/",
      { signal: requestSignal },
    ]);

    expect(any).toHaveBeenCalledWith([requestSignal, timeoutSignal]);
    expect(fetch).toHaveBeenCalledWith("https://api.polar.sh/v1/items/", {
      signal: combinedSignal,
    });
  });

  test.each([-1, Number.NaN, Number.POSITIVE_INFINITY, 2_147_483.648])(
    "rejects an invalid timeout of %s seconds",
    async (timeout) => {
      const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());

      await expect(
        client.sendRequest(
          ["https://api.polar.sh/v1/items/", {}],
          { timeout },
        ),
      ).rejects.toThrow(RangeError);
      expect(fetch).not.toHaveBeenCalled();
    },
  );

  test("uses a per-request access token override", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "2026-04",
      accessToken: "polar_at_u_xxx",
    });
    const headers = new Headers({
      Authorization: "Bearer polar_at_u_xxx",
    });

    await client.sendRequest(
      ["https://api.polar.sh/v1/items/", { headers }],
      { accessToken: "polar_at_u_override" },
    );

    const requestHeaders = fetch.mock.calls[0][1]?.headers as Headers;
    expect(requestHeaders.get("Authorization")).toBe("Bearer polar_at_u_override");
  });

  test("does not create a timeout signal when no timeout is configured", async () => {
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "{{ (ir.versions[-2] | default({})).version }}",
      accessToken: "polar_at_u_xxx",
      timeout: undefined,
    });

    const timeout = vi.spyOn(AbortSignal, "timeout");
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response());

    await client.sendRequest(["https://api.polar.sh/v1/items/", {}]);

    expect(timeout).not.toHaveBeenCalled();
    expect(fetch).toHaveBeenCalledWith("https://api.polar.sh/v1/items/", {});
  });
});

describe("buildRequest", () => {
  describe("path params", () => {
    test.each([
      [{ id: "value" }, "https://api.polar.sh/v1/items/value"],
      [{ id: 123 }, "https://api.polar.sh/v1/items/123"],
      [
        { id: "value with spaces" },
        "https://api.polar.sh/v1/items/value%20with%20spaces",
      ],
    ])(
      "builds URL with path params: %p",
      (pathParams: Record<string, string | number>, expected: string) => {
        const [url] = client.buildRequest("GET", "/v1/items/{id}", pathParams);
        expect(url).toBe(expected);
      },
    );
  });

  test("query params", () => {
    const [url] = client.buildRequest("GET", "/v1/items/", undefined, {
      string_param: "value",
      bool_param: true,
      int_param: 42,
      list_param: ["a", "b", "c"],
      dict_param: { key: "value" },
    });
    expect(url).toBe(
      "https://api.polar.sh/v1/items/?string_param=value&bool_param=true&int_param=42&list_param=a&list_param=b&list_param=c&dict_param%5Bkey%5D=value",
    );
  });

  test("deep object array query params", () => {
    const [url] = client.buildRequest("GET", "/v1/items/", undefined, {
      metadata: { reference_id: ["ABC", "DEF"] },
    });
    expect(url).toBe(
      "https://api.polar.sh/v1/items/?metadata%5Breference_id%5D=ABC&metadata%5Breference_id%5D=DEF",
    );
  });

  test("null and undefined values are ignored", () => {
    const [url] = client.buildRequest(
      "GET",
      "/v1/items/{id}",
      { id: "test" },
      { null_param: null, undefined_param: undefined, valid_param: "value" },
    );
    expect(url).toBe("https://api.polar.sh/v1/items/test?valid_param=value");
  });
});

describe("organization", () => {
  const organizationHeader = (client: ClientBase) => {
    const [, requestInit] = client.buildRequest("GET", "/v1/items/");
    return (requestInit.headers as Headers).get("Polar-Organization");
  };

  test("omits the header by default", () => {
    expect(organizationHeader(client)).toBeNull();
  });

  test("sends the configured organization", () => {
    const client = new ClientBase({
      baseUrl: "https://api.polar.sh",
      version: "2026-04",
      accessToken: "polar_at_u_xxx",
      organizationId: "org_1",
    });

    expect(organizationHeader(client)).toBe("org_1");
  });
});

test("sends the SDK user agent", () => {
  const [, requestInit] = client.buildRequest("GET", "/v1/items/");

  expect((requestInit.headers as Headers).get("User-Agent")).toBe(
    "polar-sdk-typescript/{{ version }}",
  );
});

describe("parseResponse", () => {
  test.each([
    ["without Content-Type", {}],
    ["with Content-Type", { "Content-Type": "application/json" }],
  ])("returns undefined for a 202 with an empty body %s", async (_, headers) => {
    const response = new Response(null, { status: 202, headers });

    await expect(client.parseResponse(response, "json")).resolves.toBeUndefined();
  });

  test.each([
    ["json", 200],
    ["text", 200],
    ["json", 422],
  ] as const)(
    "raises a network error when a %s body of a %s fails to arrive",
    async (responseType, status) => {
      const body = new ReadableStream({
        start(controller) {
          controller.error(
            new DOMException("The operation was aborted due to timeout", "TimeoutError"),
          );
        },
      });
      const response = new Response(body, { status });
      const errors = { 422: class extends PolarClientError {} };

      await expect(client.parseResponse(response, responseType, errors)).rejects.toThrow(
        PolarNetworkError,
      );
    },
  );

  class NotFoundError extends PolarClientError {}

  test.each([
    ["an HTML body", "<html>Not Found</html>"],
    ["an empty body", null],
  ])("raises a PolarClientError for a declared error with %s", async (_, body) => {
    const response = new Response(body, { status: 404 });

    const error = await client
      .parseResponse(response, "json", { 404: NotFoundError })
      .catch((error: unknown) => error);

    expect(error).toBeInstanceOf(PolarClientError);
    expect(error).not.toBeInstanceOf(NotFoundError);
  });

  test("raises the declared error for a JSON body", async () => {
    const response = new Response('{"error":"NotFound","detail":"Gone"}', { status: 404 });

    await expect(
      client.parseResponse(response, "json", { 404: NotFoundError }),
    ).rejects.toThrow(NotFoundError);
  });

  test.each([
    ["without Retry-After", {}, null],
    ["with Retry-After", { "Retry-After": "3" }, 3],
  ])("raises a rate limit error for a 429 %s", async (_, headers, retryAfter) => {
    const response = new Response(null, { status: 429, headers });

    const error = await client
      .parseResponse(response, "json", { 429: NotFoundError })
      .catch((error: unknown) => error);

    expect(error).toBeInstanceOf(PolarRateLimitError);
    expect((error as PolarRateLimitError).retryAfter).toBe(retryAfter);
  });
});

const event = { name: "usage", external_customer_id: "alice" };

test("creates a memory queue using the configured HTTP client", async () => {
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response('{"inserted":1,"duplicates":0}'));
  const polar = createPolar({
    accessToken: "token",
    organizationId: "org",
    baseUrl: "https://custom.test",
  });
  try {
    await polar.actor({ external_customer_id: "alice" }).track({ name: "usage" });
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
  const [url, request] = fetch.mock.calls[0];
  expect(url).toBe("https://custom.test/v1/events/ingest");
  const headers = new Headers(request!.headers);
  expect(headers.get("Authorization")).toBe("Bearer token");
  expect(headers.get("Polar-Organization")).toBe("org");
  expect(headers.get("Polar-Version")).toBe(
    "{{ (ir.versions[-2] | default(ir.versions[0])).version }}",
  );
  expect(JSON.parse(request!.body as string)).toEqual({
    events: [{ ...event, timestamp: expect.any(String), external_id: expect.any(String) }],
  });
});

test("enqueues before reducing and shares delivery hooks with Outpost", async () => {
  vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  const closeOutpost = vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  const reduce = vi.spyOn(Outpost.prototype, "track").mockResolvedValue(undefined);
  const ack = vi.spyOn(Outpost.prototype, "onAck").mockResolvedValue(undefined);
  const reject = vi.spyOn(Outpost.prototype, "onRejected").mockResolvedValue(undefined);
  const transport = {
    start: vi.fn<(options: EventQueueStartOptions) => Promise<void>>().mockResolvedValue(undefined),
    enqueue: vi.fn<(event: EventInput) => Promise<void>>().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    flush: vi.fn().mockResolvedValue(undefined),
  };
  const onAck = vi.fn().mockRejectedValue(new Error("private event details"));
  const onRejected = vi.fn();
  const polar = createPolar({
    accessToken: "token",
    eventQueue: transport,
    outpost: outpost({ redis: "redis://localhost" }),
    onEventAck: onAck,
    onEventRejected: onRejected,
  });
  try {
    const unavailable = new Error("private event details");
    transport.enqueue.mockRejectedValueOnce(unavailable);
    await expect(polar.track(event)).rejects.toBe(unavailable);
    expect(reduce).not.toHaveBeenCalled();

    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    reduce.mockRejectedValueOnce(unavailable);
    await polar.track(event);
    expect(warn).toHaveBeenCalledExactlyOnceWith("Outpost failed to reduce an enqueued event", "Error");
    const queued = transport.enqueue.mock.calls[1][0];
    expect(reduce).toHaveBeenCalledWith(queued);
    expect(transport.enqueue.mock.invocationCallOrder[1]).toBeLessThan(
      reduce.mock.invocationCallOrder[0],
    );
    const [hooks] = transport.start.mock.calls[0];
    await hooks?.onAck?.([queued]);
    await hooks?.onRejected?.([queued], "permanent_error");
    expect(ack).toHaveBeenCalledWith([queued]);
    expect(reject).toHaveBeenCalledWith([queued], "permanent_error");
    expect(onAck).toHaveBeenCalledWith([queued]);
    expect(onRejected).toHaveBeenCalledWith([queued], "permanent_error");
    expect(ack.mock.invocationCallOrder[0]).toBeLessThan(onAck.mock.invocationCallOrder[0]);
    expect(reject.mock.invocationCallOrder[0]).toBeLessThan(onRejected.mock.invocationCallOrder[0]);
    expect(warn).toHaveBeenLastCalledWith("Event acknowledgement hook failed", "Error");
  } finally {
    await polar.close();
  }
  expect(transport.close.mock.invocationCallOrder[0]).toBeLessThan(
    closeOutpost.mock.invocationCallOrder[0],
  );
});

test.each([
  new NotReadyError("pending snapshot"),
  new UnknownMeterError("unknown meter"),
])("reads from Outpost and falls back to the API on %s", async (error) => {
  vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  const local = { meter_id: "meter", consumed_units: 2, credited_units: 3, balance: 1 };
  vi.spyOn(Outpost.prototype, "meter")
    .mockResolvedValueOnce(local)
    .mockRejectedValueOnce(error);
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ items: [{ ...local, balance: 0 }] })),
  );
  const polar = createPolar({
    accessToken: "token",
    eventQueue: null,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  try {
    const actor = polar.actor({ external_customer_id: "alice" });
    expect(Outpost.prototype.start).not.toHaveBeenCalled();
    await expect(actor.meter({ meter_id: "meter" })).resolves.toEqual(local);
    await expect(actor.track({ name: "usage" })).rejects.toThrow("Configure an eventQueue");
    expect(fetch).not.toHaveBeenCalled();
    await expect(polar.meter({ meter_id: "meter", external_customer_id: "alice" })).resolves.toEqual({ ...local, balance: 0 });
  } finally {
    await polar.close();
  }
});

const request = {
  "~standard": {
    validate: async (value: unknown) => {
      const { duration } = value as { duration?: unknown };
      return typeof duration === "string"
        ? { value: { duration_ms: Number(duration) } }
        : { issues: [{ message: "Expected a string", path: ["duration"] }] };
    },
  },
};

test("tracks a declared event with the metadata its schema outputs", async () => {
  const queue = {
    start: vi.fn().mockResolvedValue(undefined),
    enqueue: vi.fn<(event: EventInput) => Promise<void>>().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    flush: vi.fn().mockResolvedValue(undefined),
  };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    config: { "~eventSchemas": { request } },
  });
  try {
    await polar.track({ ...event, name: "request", metadata: { duration: "420" } });
    await polar.actor({ external_customer_id: "alice" }).track({ name: "request", metadata: { duration: "7" } });
    await polar.track({ ...event, metadata: { duration: "420" } });
    expect(queue.enqueue.mock.calls.map(([queued]) => queued.metadata)).toEqual([
      { duration_ms: 420 },
      { duration_ms: 7 },
      { duration: "420" },
    ]);

    const invalid = polar.track({ ...event, name: "request", metadata: { duration: 420 } });
    await expect(invalid).rejects.toBeInstanceOf(InvalidEventError);
    await expect(invalid).rejects.toMatchObject({
      issues: [{ message: "Expected a string", path: ["duration"] }],
    });
    expect(queue.enqueue).toHaveBeenCalledTimes(3);
  } finally {
    await polar.close();
  }
});

test("sends events as they were when tracked or ingested", async () => {
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async () => new Response('{"inserted":1,"duplicates":0}'));
  const queue = {
    start: vi.fn().mockResolvedValue(undefined),
    enqueue: vi.fn<(event: EventInput) => Promise<void>>().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    flush: vi.fn().mockResolvedValue(undefined),
  };
  const readLater = {
    "~standard": {
      validate: async (value: unknown) => {
        await Promise.resolve();
        return { value: structuredClone(value) };
      },
    },
  };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    config: { "~eventSchemas": { usage: readLater } },
  });
  try {
    const usage = { ...event, metadata: { _cost: { amount: 3, currency: "usd" } } };
    const tracking = polar.track(usage);
    const ingesting = polar.events.ingest({ events: [usage] });
    usage.external_customer_id = "bob";
    usage.metadata._cost.amount = 99;
    await Promise.all([tracking, ingesting]);
    const sent = { external_customer_id: "alice", metadata: { _cost: { amount: 3, currency: "usd" } } };
    expect(queue.enqueue.mock.calls[0][0]).toMatchObject(sent);
    expect(JSON.parse(fetch.mock.calls[0][1]!.body as string).events[0]).toMatchObject(sent);

    const metadata = { tokens: 3 };
    const ingestingWithoutSchema = createPolar({ accessToken: "token" }).events.ingest({
      events: [{ ...event, metadata }],
    });
    metadata.tokens = 99;
    await ingestingWithoutSchema;
    expect(JSON.parse(fetch.mock.calls[1][1]!.body as string).events[0].metadata).toEqual({
      tokens: 3,
    });
  } finally {
    await polar.close();
  }
});

test("passes values other than plain data to the event's schema as they are", async () => {
  class Duration {
    constructor(readonly ms: number) {}
  }
  const duration = {
    "~standard": {
      validate: (value: unknown) => {
        const { since, until } = value as Record<string, unknown>;
        return since instanceof Duration && typeof until === "function"
          ? { value: { duration_ms: until() - since.ms } }
          : { issues: [{ message: "Expected a duration" }] };
      },
    },
  };
  const queue = {
    start: vi.fn().mockResolvedValue(undefined),
    enqueue: vi.fn<(event: EventInput) => Promise<void>>().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    flush: vi.fn().mockResolvedValue(undefined),
  };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    config: { "~eventSchemas": { usage: duration } },
  });
  try {
    const metadata = { since: new Duration(80), until: () => 500 };
    await polar.track({ ...event, metadata: metadata as unknown as EventMetadataInput });
    expect(queue.enqueue.mock.calls[0][0].metadata).toEqual({ duration_ms: 420 });
  } finally {
    await polar.close();
  }
});

test("ingests declared events with the metadata their schemas output", async () => {
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response('{"inserted":2,"duplicates":0}'));
  const polar = createPolar({ accessToken: "token", config: { "~eventSchemas": { request } } });

  await polar.events.ingest({
    events: [
      { ...event, name: "request", metadata: { duration: "420" } },
      { ...event, metadata: { duration: "420" } },
    ],
  });
  const body = JSON.parse(fetch.mock.calls[0][1]!.body as string);
  expect(body.events.map(({ metadata }: EventInput) => metadata)).toEqual([
    { duration_ms: 420 },
    { duration: "420" },
  ]);

  const invalid = polar.events.ingest({
    events: [
      { ...event, name: "request", metadata: { duration: "7" } },
      { ...event, name: "request", metadata: { duration: 7 } },
    ],
  });
  await expect(invalid).rejects.toBeInstanceOf(InvalidEventError);
  expect(fetch).toHaveBeenCalledTimes(1);
});

test.each([
  {},
  { customer_id: "customer", external_customer_id: "customer" },
  { member_id: "member" },
  { external_member_id: "member" },
  { customer_id: "customer", external_member_id: "member" },
  { external_customer_id: "customer", member_id: "member" },
])("rejects an invalid actor before starting the queue: %j", async (input) => {
  const queue = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn(), flush: vi.fn() };
  const polar = createPolar({ accessToken: "token", eventQueue: queue });
  try {
    expect(() => polar.actor(input as unknown as ActorInput)).toThrow(TypeError);
    await expect(polar.track({ name: "usage", ...input } as EventInput)).rejects.toBeInstanceOf(
      TypeError,
    );
    expect(queue.start).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
});

test("propagates meter API errors without opening the delivery queue", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("Forbidden", { status: 403 }));
  const queue = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn(), flush: vi.fn() };
  const polar = createPolar({ accessToken: "token", eventQueue: queue });
  try {
    await expect(polar.meter({ meter_id: "meter", customer_id: "customer" })).rejects.toThrow("403");
    expect(queue.start).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
});

test.each([
  {},
  { customer_id: "customer", external_customer_id: "alice" },
])("rejects a meter read without exactly one customer: %j", async (customer) => {
  const fetch = vi.spyOn(globalThis, "fetch");
  const polar = createPolar({ accessToken: "token" });
  try {
    await expect(
      polar.meter({ meter_id: "meter", ...customer } as unknown as Parameters<typeof polar.meter>[0]),
    ).rejects.toBeInstanceOf(TypeError);
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
});

test("closing an unused helper does not start resources", async () => {
  const strategy = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn() };
  const polar = createPolar({ accessToken: "token", eventQueue: { ...strategy, flush: vi.fn() } });
  await polar.close();
  await expect(polar.flush()).rejects.toThrow("closed");
  expect(strategy.start).not.toHaveBeenCalled();
  expect(strategy.close).not.toHaveBeenCalled();
});

test("close bounds its wait for an active custom flush and still closes resources", async () => {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const strategy = {
    start: vi.fn().mockResolvedValue(undefined),
    enqueue: vi.fn().mockResolvedValue(undefined),
    flush: vi.fn(() => gate),
    close: vi.fn().mockResolvedValue(undefined),
  };
  const polar = createPolar({ accessToken: "token", eventQueue: strategy });
  const flushing = polar.flush();
  try {
    await vi.waitFor(() => expect(strategy.flush).toHaveBeenCalledOnce());
    await expect(polar.close({ timeoutMs: 10 })).rejects.toThrow("timed out");
    expect(strategy.close).toHaveBeenCalledOnce();
    await expect(polar.track(event)).rejects.toThrow("closed");
  } finally {
    release();
    await flushing;
  }
});

test("warms the actor's customer without starting the delivery queue", async () => {
  vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  const warmup = vi.spyOn(Outpost.prototype, "actor").mockRejectedValue(
    new NotReadyError("no snapshot yet"),
  );
  const queue = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn(), flush: vi.fn() };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  try {
    const actor = polar.actor({ customer_id: "alice", member_id: "member" });
    expect(warmup).not.toHaveBeenCalled();
    await actor.warmup();
    expect(warmup).toHaveBeenCalledExactlyOnceWith({ customer_id: "alice" });
    expect(queue.start).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
});

test("reads Polar's API during an Outpost startup failure and retries on the next operation", async () => {
  const failure = new UnavailableRedisError();
  const startOutpost = vi.spyOn(Outpost.prototype, "start")
    .mockRejectedValueOnce(failure)
    .mockImplementation(async function (this: Outpost) {
      return this;
    });
  vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  const local = { meter_id: "meter", consumed_units: 2, credited_units: 3, balance: 1 };
  vi.spyOn(Outpost.prototype, "meter").mockResolvedValue(local);
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response('{"items":[]}'));
  const queue = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn(), flush: vi.fn() };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  try {
    const actor = polar.actor({ external_customer_id: "alice" });
    await Promise.all([
      expect(actor.meter({ meter_id: "meter" })).resolves.toBeNull(),
      expect(actor.warmup()).resolves.toBeUndefined(),
      expect(polar.track(event)).rejects.toBe(failure),
      expect(polar.flush()).rejects.toBe(failure),
    ]);
    expect(startOutpost).toHaveBeenCalledOnce();
    expect(queue.start).not.toHaveBeenCalled();
    expect(fetch).toHaveBeenCalledOnce();

    await expect(actor.meter({ meter_id: "meter" })).resolves.toEqual(local);
    await polar.flush();
    expect(startOutpost).toHaveBeenCalledTimes(2);
    expect(queue.start).toHaveBeenCalledOnce();
    expect(queue.flush).toHaveBeenCalledOnce();
  } finally {
    await polar.close();
  }
});

test("closes Outpost on a queue startup failure and retries both on the next read", async () => {
  const startOutpost = vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  const closeOutpost = vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  vi.spyOn(Outpost.prototype, "meter").mockResolvedValue(null);
  vi.spyOn(Outpost.prototype, "actor").mockResolvedValue(undefined);
  const failure = new Error("queue startup failed");
  const queue = {
    start: vi.fn().mockRejectedValueOnce(failure).mockResolvedValue(undefined),
    enqueue: vi.fn(),
    flush: vi.fn(),
    close: vi.fn(),
  };
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  const fetch = vi.spyOn(globalThis, "fetch");
  try {
    await expect(polar.track(event)).rejects.toBe(failure);
    expect(closeOutpost).toHaveBeenCalledOnce();
    expect(queue.enqueue).not.toHaveBeenCalled();
    await Promise.all([
      expect(polar.meter({ meter_id: "meter", external_customer_id: "alice" })).resolves.toBeNull(),
      polar.actor(event).warmup(),
    ]);
    expect(queue.start).toHaveBeenCalledTimes(2);
    expect(startOutpost).toHaveBeenCalledTimes(2);
    expect(closeOutpost.mock.invocationCallOrder[0]).toBeLessThan(
      startOutpost.mock.invocationCallOrder[1],
    );
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    await polar.close();
  }
  expect(closeOutpost).toHaveBeenCalledTimes(2);
});

test("reads Polar's API while the queue cannot reach Redis, and locally once it can", async () => {
  vi.spyOn(Outpost.prototype, "start").mockImplementation(async function (this: Outpost) {
    return this;
  });
  vi.spyOn(Outpost.prototype, "close").mockResolvedValue(undefined);
  vi.spyOn(Outpost.prototype, "actor").mockResolvedValue(undefined);
  const local = { meter_id: "meter", consumed_units: 2, credited_units: 3, balance: 1 };
  vi.spyOn(Outpost.prototype, "meter").mockResolvedValue(local);
  const refused = Object.assign(new Error("connect ECONNREFUSED 127.0.0.1:6379"), {
    code: "ECONNREFUSED",
  });
  const queue = {
    start: vi.fn().mockRejectedValueOnce(refused).mockRejectedValueOnce(refused).mockResolvedValue(undefined),
    enqueue: vi.fn(),
    flush: vi.fn(),
    close: vi.fn(),
  };
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response('{"items":[]}'));
  const polar = createPolar({
    accessToken: "token",
    eventQueue: queue,
    outpost: outpost({ redis: "redis://localhost" }),
  });
  try {
    await expect(polar.track(event)).rejects.toBe(refused);
    // Redis is still down: the read goes to Polar, the warmup does nothing.
    await Promise.all([
      expect(polar.meter({ meter_id: "meter", external_customer_id: "alice" })).resolves.toBeNull(),
      expect(polar.actor(event).warmup()).resolves.toBeUndefined(),
    ]);
    expect(fetch).toHaveBeenCalledOnce();
    await expect(polar.meter({ meter_id: "meter", external_customer_id: "alice" })).resolves.toEqual(local);
    expect(queue.start).toHaveBeenCalledTimes(3);
    expect(fetch).toHaveBeenCalledOnce();
  } finally {
    await polar.close();
  }
});

test("startup that outlives a close deadline cleans up when it eventually completes", async () => {
  vi.spyOn(Date, "now").mockReturnValue(0);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const strategy = {
    start: vi.fn(() => gate),
    enqueue: vi.fn().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
  };
  const polar = createPolar({ accessToken: "token", eventQueue: { ...strategy, flush: vi.fn() } });
  const tracking = polar.track(event).catch((error) => error);
  try {
    await expect(polar.close({ timeoutMs: 10 })).rejects.toThrow("timed out");
  } finally {
    release();
    expect(await tracking).toMatchObject({ message: expect.stringContaining("timed out") });
  }
  expect(strategy.close).toHaveBeenCalledOnce();
  expect(strategy.enqueue).not.toHaveBeenCalled();
});

test.each([-1, NaN, Infinity, 2_147_483_648])(
  "rejects invalid delivery deadlines before startup: %s",
  async (timeoutMs) => {
    const queue = { start: vi.fn(), enqueue: vi.fn(), close: vi.fn(), flush: vi.fn() };
    const polar = createPolar({ accessToken: "token", eventQueue: queue });
    await expect(polar.flush({ timeoutMs })).rejects.toBeInstanceOf(RangeError);
    await expect(polar.close({ timeoutMs })).rejects.toBeInstanceOf(RangeError);
    expect(queue.start).not.toHaveBeenCalled();
    await polar.close();
  },
);
