import { describe, expect, expectTypeOf, it } from "vitest";
import { createPolar, type ExternalId } from "./{{ ir.versions[-1].version }}";
import {
  InvalidEventMetadataError,
  type EventInput,
  type EventQueue,
  type EventSchema,
} from "./metering";

// The shape `defineConfig` from `@polar-sh/config` carries under `~catalogReferences`.
const config = {} as {
  readonly "~catalogReferences"?: {
    readonly events: {
      readonly tool_call: { readonly metadata: { tool: string } };
      readonly ping: { readonly metadata: Record<never, never> };
    };
    readonly products: {
      readonly pro: true;
      readonly legacy: true;
      readonly topup: true;
    };
    readonly benefits: { readonly api: true };
    readonly meters: { readonly calls: true };
    readonly customFields: {
      readonly company: { readonly type: "text" };
      readonly terms: { readonly type: "checkbox" };
    };
  };
};

type Body<Method extends (...args: never[]) => unknown> = NonNullable<Parameters<Method>[0]>;

describe("a client with a config", () => {
  const polar = createPolar({ accessToken: "token", config });

  it("takes and filters by any product the config declares", () => {
    type Checkout = Extract<Body<typeof polar.checkouts.create>, { external_products: unknown }>;
    type Order = Extract<Body<typeof polar.orders.create>, { external_product_id: unknown }>;
    type Product = "pro" | "legacy" | "topup";
    expectTypeOf<Checkout["external_products"][number]>().toEqualTypeOf<Product>();
    expectTypeOf<keyof NonNullable<Checkout["prices"]>>().toEqualTypeOf<Product>();
    expectTypeOf<Order["external_product_id"]>().toEqualTypeOf<Product>();
    expectTypeOf<
      NonNullable<Body<typeof polar.subscriptions.list>["external_product_id"]>
    >().toEqualTypeOf<Product | Product[]>();
  });

  it("tracks only declared events, with their metadata", () => {
    type Tracked = Parameters<ReturnType<typeof polar.actor>["track"]>[0];
    expectTypeOf<{ name: "tool_call"; metadata: { tool: "search" } }>().toExtend<Tracked>();
    expectTypeOf<{ name: "tool_call" }>().not.toExtend<Tracked>();
    expectTypeOf<{ name: "signup" }>().not.toExtend<Tracked>();
    expectTypeOf<{ name: "ping" }>().toExtend<Tracked>();
    expectTypeOf<{ name: "ping"; metadata: { tool: "search" } }>().not.toExtend<Tracked>();
    const undeclaredMetadata = (actor: ReturnType<typeof polar.actor>) =>
      // @ts-expect-error not in the event's schema
      actor.track({ name: "tool_call", metadata: { tool: "search", extra: 1 } });
    expectTypeOf(undeclaredMetadata).toBeFunction();
    expectTypeOf<{
      name: "tool_call";
      metadata: { tool: "search" };
      external_customer_id: "alice";
    }>().toExtend<Parameters<typeof polar.track>[0]>();
  });

  it("reads only declared meters", () => {
    type ActorMeter = Parameters<ReturnType<typeof polar.actor>["meter"]>[0];
    type Meter = Parameters<typeof polar.meter>[0];
    expectTypeOf<
      Extract<ActorMeter, { external_meter_id: unknown }>["external_meter_id"]
    >().toEqualTypeOf<"calls">();
    expectTypeOf<
      Extract<Meter, { external_meter_id: unknown }>["external_meter_id"]
    >().toEqualTypeOf<"calls">();
  });

  it("types custom field answers by the field's type", () => {
    type Answers = NonNullable<Body<typeof polar.checkouts.create>["custom_field_data"]>;
    expectTypeOf<Answers>().toEqualTypeOf<{
      company?: string | null;
      terms?: boolean | null;
    }>();
  });
});

describe("ExternalId", () => {
  it("is a key the config declares in the section", () => {
    expectTypeOf<ExternalId<typeof config, "products">>().toEqualTypeOf<"pro" | "legacy" | "topup">();
    expectTypeOf<ExternalId<typeof config, "benefits">>().toEqualTypeOf<"api">();
    expectTypeOf<ExternalId<typeof config, "meters">>().toEqualTypeOf<"calls">();
  });

  it("is any string without a config", () => {
    expectTypeOf<ExternalId<undefined, "products">>().toEqualTypeOf<string>();
  });
});

describe("a client whose config has no custom fields", () => {
  const polar = createPolar({
    accessToken: "token",
    config: {} as {
      readonly "~catalogReferences"?: {
        readonly events: Record<never, never>;
        readonly products: {
          readonly pro: true;
        };
        readonly benefits: Record<never, never>;
        readonly meters: Record<never, never>;
        readonly customFields: Record<never, never>;
      };
    },
  });

  it("takes no custom field answers", () => {
    const checkout = () =>
      polar.checkouts.create({
        external_products: ["pro"],
        // @ts-expect-error the config declares no custom fields
        custom_field_data: 34,
      });
    const unknownField = () =>
      polar.checkouts.create({
        external_products: ["pro"],
        // @ts-expect-error the config declares no custom fields
        custom_field_data: { terms: true },
      });
    expectTypeOf(checkout).toBeFunction();
    expectTypeOf(unknownField).toBeFunction();
  });
});

describe("a client without a config", () => {
  const polar = createPolar({ accessToken: "token" });

  it("tracks any event", () => {
    type Tracked = Parameters<ReturnType<typeof polar.actor>["track"]>[0];
    expectTypeOf<{ name: "signup" }>().toExtend<Tracked>();
  });

  it("reads any meter", () => {
    type ActorMeter = Parameters<ReturnType<typeof polar.actor>["meter"]>[0];
    expectTypeOf<
      Extract<ActorMeter, { external_meter_id: unknown }>["external_meter_id"]
    >().toEqualTypeOf<string>();
  });

  it("accepts any external ID", () => {
    type Checkout = Extract<Body<typeof polar.checkouts.create>, { external_products: unknown }>;
    expectTypeOf<Checkout["external_products"]>().toEqualTypeOf<string[]>();
    expectTypeOf<
      NonNullable<Body<typeof polar.checkouts.create>["custom_field_data"]>
    >().toEqualTypeOf<Record<string, string | number | boolean | null>>();
  });
});

describe("a client whose config declares event schemas", () => {
  // Like `z.object({ duration: z.string() }).transform(...)`: the meter sums `duration_ms`.
  const request: EventSchema = {
    "~standard": {
      validate: (value) => {
        const { duration } = value as { duration?: unknown };
        return typeof duration === "string"
          ? { value: { duration_ms: Number(duration) } }
          : { issues: [{ message: "Expected a string", path: [{ key: "duration" }] }] };
      },
    },
  };
  const enqueued: EventInput[] = [];
  const eventQueue: EventQueue = {
    start: async () => undefined,
    close: async () => undefined,
    enqueue: async (event) => {
      enqueued.push(event);
    },
    flush: async () => undefined,
  };
  const polar = createPolar({
    accessToken: "token",
    eventQueue,
    config: { "~events": { request } },
  });

  it("sends the schema's output as the metadata", async () => {
    await polar.actor({ external_customer_id: "alice" }).track({
      name: "request",
      metadata: { duration: "420" },
    });
    await polar.track({ name: "request", metadata: { duration: "7" }, customer_id: "c1" });
    expect(enqueued.map((event) => event.metadata)).toEqual([
      { duration_ms: 420 },
      { duration_ms: 7 },
    ]);
  });

  it("rejects metadata the schema refuses, without sending it", async () => {
    enqueued.length = 0;
    const tracking = polar.track({
      name: "request",
      metadata: { duration: 420 },
      customer_id: "c1",
    });
    await expect(tracking).rejects.toBeInstanceOf(InvalidEventMetadataError);
    await expect(tracking).rejects.toThrow(
      'Invalid metadata for event "request": duration: Expected a string',
    );
    expect(enqueued).toEqual([]);
  });

  it("sends events the config has no schema for unchanged", async () => {
    enqueued.length = 0;
    await polar.track({ name: "signup", metadata: { plan: "pro" }, customer_id: "c1" });
    expect(enqueued.map((event) => event.metadata)).toEqual([{ plan: "pro" }]);
  });
});
